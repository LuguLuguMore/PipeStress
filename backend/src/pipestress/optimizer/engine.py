"""Two-stage support, span, nozzle-load, and girder-profile optimizer engine."""

from __future__ import annotations

import math
import random
import time
from typing import Literal

from pipestress.catalog import CatalogStore
from pipestress.codes import evaluate_code_check
from pipestress.meshing import generate_mesh
from pipestress.model import PipingProject
from pipestress.solvers import CodeAsterSolver, LinearBeamSolver

from .heuristics import (
    SPRING_STIFFNESS_CHOICES,
    CandidateSlot,
    build_heuristic_seed_supports,
    compute_span_metrics,
    compute_steel_mass_kg,
    compute_support_cost,
    detect_locked_support_ids,
    detect_nozzle_support_ids,
    generate_candidate_slots,
    get_profile_downsize_candidates,
    make_parametric_support,
)
from .models import (
    CandidateMetrics,
    OptimizationConfig,
    OptimizationIterationPoint,
    OptimizationReport,
    OptimizationVariant,
    SpanInfo,
)

_SCREEN_MAX_LEN = 0.75
_SCREEN_BEND_SUB = 6
_EXACT_MAX_LEN = 0.5
_EXACT_BEND_SUB = 8
_UNSTABLE_DISP_M = 2.0


def _project_signature(project: PipingProject) -> tuple:
    sups = tuple(
        sorted(
            (
                s.support_type,
                s.node_id or "",
                s.segment_id or "",
                round(s.s or 0.0, 2),
                round(s.restraints.uz.stiffness or 0.0, -2),
            )
            for s in project.supports
        )
    )
    secs = tuple((seg.id, seg.section_id) for seg in project.segments)
    return (sups, secs)


def _profile_diff(base: PipingProject, candidate: PipingProject) -> dict[str, str]:
    base_map = {seg.id: seg.section_id for seg in base.segments}
    return {
        seg.id: f"{base_map[seg.id]} → {seg.section_id}"
        for seg in candidate.segments
        if seg.section_id != base_map.get(seg.id)
    }


def _objective_score(
    *,
    config: OptimizationConfig,
    support_cost: float,
    steel_mass_kg: float,
    base_mass_kg: float,
    max_util: float,
    span_violations: int,
    nozzle_force_kn: float,
    nozzle_moment_knm: float,
    nozzle_util: float,
    base_nozzle_force_kn: float,
    base_nozzle_moment_knm: float,
) -> float:
    """Lower is better. Hard penalties enforce code compliance and free-span limits."""
    score = 0.0

    # Hard feasibility penalties
    if max_util > 1.0:
        score += 1000.0 + 400.0 * (max_util - 1.0)
    if nozzle_util > 1.0:
        score += 900.0 + 350.0 * (nozzle_util - 1.0)
    if span_violations > 0:
        score += 220.0 * span_violations

    # Soft utilization margin above user target
    if max_util > config.target_utilization:
        score += 25.0 * (max_util - config.target_utilization)

    mass_ratio = steel_mass_kg / max(base_mass_kg, 1.0)
    noz_f_ratio = nozzle_force_kn / max(base_nozzle_force_kn, 1.0)
    noz_m_ratio = nozzle_moment_knm / max(base_nozzle_moment_knm, 1.0)
    noz_term = 0.5 * (noz_f_ratio + noz_m_ratio)

    if config.goal == "min_supports":
        score += 8.0 * support_cost + 2.0 * mass_ratio + 1.0 * noz_term + 0.5 * max_util
    elif config.goal == "min_nozzle_loads":
        score += 14.0 * noz_term + 4.0 * nozzle_util + 1.2 * support_cost + 1.0 * mass_ratio
    elif config.goal == "min_weight":
        score += 16.0 * mass_ratio + 1.5 * support_cost + 1.0 * noz_term + 0.8 * max_util
    else:  # balanced
        score += 3.5 * support_cost + 6.0 * mass_ratio + 4.5 * noz_term + 1.2 * max_util

    return round(score, 4)


class SupportOptimizer:
    """Two-stage optimizer: heuristic seed + profile downsizing + SA + greedy pruning."""

    def __init__(
        self,
        linear_solver: LinearBeamSolver | None = None,
        aster_solver: CodeAsterSolver | None = None,
    ) -> None:
        self._linear = linear_solver or LinearBeamSolver()
        self._aster = aster_solver or CodeAsterSolver()

    def _evaluate(
        self,
        project: PipingProject,
        catalog: CatalogStore,
        config: OptimizationConfig,
        locked_ids: set[str],
        nozzle_ids: set[str],
        base_mass_kg: float,
        base_noz_f_kn: float,
        base_noz_m_knm: float,
        *,
        exact: bool = False,
        use_code_aster: bool = False,
    ) -> tuple[CandidateMetrics, list[SpanInfo]] | None:
        max_len = _EXACT_MAX_LEN if exact else _SCREEN_MAX_LEN
        bend_sub = _EXACT_BEND_SUB if exact else _SCREEN_BEND_SUB
        try:
            mesh = generate_mesh(
                project,
                catalog,
                max_element_length=max_len,
                bend_subdivisions=bend_sub,
            )
            solver = self._aster if use_code_aster else self._linear
            results = solver.solve(project, mesh, catalog)
            if not results.load_case_results:
                return None
            max_disp_m = max(lc.max_displacement_m for lc in results.load_case_results.values())
            if not math.isfinite(max_disp_m) or max_disp_m > _UNSTABLE_DISP_M:
                return None
            code_report = evaluate_code_check(project, mesh, results, catalog)
        except Exception:
            return None

        span_table, max_span, allow_span, span_viol = compute_span_metrics(project, catalog, config)
        steel_mass = compute_steel_mass_kg(project, catalog)
        support_cost = compute_support_cost(project.supports, locked_ids)
        mutable_count = sum(1 for s in project.supports if s.id not in locked_ids)

        noz_f_kn = 0.0
        noz_m_knm = 0.0
        noz_util = 0.0
        if nozzle_ids:
            for sc in code_report.support_checks:
                if sc.support_id not in nozzle_ids:
                    continue
                f_kn = math.sqrt(sc.fx_n**2 + sc.fy_n**2 + sc.fz_n**2) / 1e3
                m_knm = math.sqrt(sc.mx_nm**2 + sc.my_nm**2 + sc.mz_nm**2) / 1e3
                noz_f_kn = max(noz_f_kn, f_kn)
                noz_m_knm = max(noz_m_knm, m_knm)
                noz_util = max(noz_util, sc.utilization)

        eff_base_f = base_noz_f_kn if base_noz_f_kn > 0.0 else max(noz_f_kn, 1.0)
        eff_base_m = base_noz_m_knm if base_noz_m_knm > 0.0 else max(noz_m_knm, 1.0)
        score = _objective_score(
            config=config,
            support_cost=support_cost,
            steel_mass_kg=steel_mass,
            base_mass_kg=base_mass_kg,
            max_util=code_report.max_utilization,
            span_violations=span_viol,
            nozzle_force_kn=noz_f_kn,
            nozzle_moment_knm=noz_m_knm,
            nozzle_util=noz_util,
            base_nozzle_force_kn=eff_base_f,
            base_nozzle_moment_knm=eff_base_m,
        )

        verified_by: Literal["linear", "code_aster"] = "code_aster" if use_code_aster else "linear"
        metrics = CandidateMetrics(
            total_supports=len(project.supports),
            mutable_supports=mutable_count,
            support_cost=support_cost,
            steel_mass_kg=steel_mass,
            max_utilization=round(code_report.max_utilization, 4),
            overall_status=code_report.overall_status,
            max_span_m=max_span,
            allowable_span_m=allow_span,
            span_violations=span_viol,
            nozzle_max_force_kn=round(noz_f_kn, 3),
            nozzle_max_moment_knm=round(noz_m_knm, 3),
            nozzle_utilization=round(noz_util, 4),
            max_displacement_mm=round(max_disp_m * 1e3, 3),
            objective_score=score,
            verified_by=verified_by,
        )
        return metrics, span_table

    def _mutate(
        self,
        project: PipingProject,
        locked_ids: set[str],
        slots: list[CandidateSlot],
        config: OptimizationConfig,
        rng: random.Random,
        counter: list[int],
    ) -> PipingProject | None:
        mutable = [s for s in project.supports if s.id not in locked_ids]
        locked = [s for s in project.supports if s.id in locked_ids]
        allowed = list(config.allowed_support_types) or ["Sliding"]

        moves: list[str] = []
        if mutable:
            moves.extend(["remove", "mutate_type"])
            if any(s.segment_id is not None for s in mutable):
                moves.append("shift")
        if slots:
            moves.append("add")
        if not moves:
            return None

        move = rng.choice(moves)
        new_mutable = [s.model_copy(deep=True) for s in mutable]

        if move == "remove":
            idx = rng.randrange(len(new_mutable))
            new_mutable.pop(idx)
        elif move == "add":
            occupied = [
                (s.segment_id, s.s)
                for s in new_mutable
                if s.segment_id is not None and s.s is not None
            ]
            free_slots = [
                sl
                for sl in slots
                if not any(
                    seg_id == sl.segment_id and abs(sv - sl.s) < 0.08 for seg_id, sv in occupied
                )
            ]
            if not free_slots:
                return None
            slot = rng.choice(free_slots)
            if (
                config.goal == "min_nozzle_loads"
                and "SpringHanger" in allowed
                and rng.random() < 0.65
            ):
                s_type = "SpringHanger"
            else:
                s_type = rng.choice(allowed)
            stiff = rng.choice(SPRING_STIFFNESS_CHOICES)
            counter[0] += 1
            new_mutable.append(
                make_parametric_support(f"OPT_{counter[0]}", slot, s_type, stiffness=stiff)
            )
        elif move == "mutate_type":
            idx = rng.randrange(len(new_mutable))
            cur = new_mutable[idx]
            if cur.segment_id is None or cur.s is None:
                return None
            matching = [
                sl for sl in slots if sl.segment_id == cur.segment_id and abs(sl.s - cur.s) < 0.25
            ]
            if matching:
                slot = min(matching, key=lambda sl: abs(sl.s - (cur.s or 0.0)))
            else:
                slot = CandidateSlot(
                    segment_id=cur.segment_id,
                    s=cur.s,
                    length_m=1.0,
                    axial_axis="x",
                    near_riser_or_nozzle=False,
                )
            new_type = rng.choice(allowed)
            stiff = rng.choice(SPRING_STIFFNESS_CHOICES)
            new_mutable[idx] = make_parametric_support(cur.id, slot, new_type, stiffness=stiff)
        elif move == "shift":
            param_idx = [i for i, s in enumerate(new_mutable) if s.segment_id is not None]
            idx = rng.choice(param_idx)
            cur = new_mutable[idx]
            seg_slots = [sl for sl in slots if sl.segment_id == cur.segment_id]
            if not seg_slots:
                return None
            slot = rng.choice(seg_slots)
            stiff = cur.restraints.uz.stiffness or 30_000.0
            new_mutable[idx] = make_parametric_support(
                cur.id, slot, cur.support_type, stiffness=stiff
            )

        return project.model_copy(update={"supports": [*locked, *new_mutable]})

    def optimize(
        self,
        project: PipingProject,
        catalog: CatalogStore,
        config: OptimizationConfig | None = None,
    ) -> OptimizationReport:
        t0 = time.perf_counter()
        cfg = config or OptimizationConfig()
        rng = random.Random(cfg.seed)
        locked_ids = detect_locked_support_ids(project, cfg)
        nozzle_ids = detect_nozzle_support_ids(project)
        notes: list[str] = []

        if locked_ids:
            notes.append(f"Gesperrte Lager (unveränderlich): {', '.join(sorted(locked_ids))}.")
        if nozzle_ids:
            notes.append(f"Überwachte Stutzenlager: {', '.join(sorted(nozzle_ids))}.")

        base_mass = compute_steel_mass_kg(project, catalog)
        base_eval = self._evaluate(
            project,
            catalog,
            cfg,
            locked_ids,
            nozzle_ids,
            base_mass,
            0.0,
            0.0,
            exact=True,
        )
        if base_eval is None:
            raise ValueError("Baseline project could not be solved (unstable or invalid model).")

        base_metrics, base_span_table = base_eval
        base_noz_f = base_metrics.nozzle_max_force_kn
        base_noz_m = base_metrics.nozzle_max_moment_knm
        # Re-score baseline against its own normalized nozzle baseline
        base_metrics = base_metrics.model_copy(
            update={
                "objective_score": _objective_score(
                    config=cfg,
                    support_cost=base_metrics.support_cost,
                    steel_mass_kg=base_metrics.steel_mass_kg,
                    base_mass_kg=base_mass,
                    max_util=base_metrics.max_utilization,
                    span_violations=base_metrics.span_violations,
                    nozzle_force_kn=base_noz_f,
                    nozzle_moment_knm=base_noz_m,
                    nozzle_util=base_metrics.nozzle_utilization,
                    base_nozzle_force_kn=max(base_noz_f, 1.0),
                    base_nozzle_moment_knm=max(base_noz_m, 1.0),
                )
            }
        )

        pool: dict[tuple, tuple[PipingProject, CandidateMetrics]] = {
            _project_signature(project): (project.model_copy(deep=True), base_metrics)
        }
        evaluations = 1
        history: list[OptimizationIterationPoint] = [
            OptimizationIterationPoint(
                iteration=0,
                best_score=base_metrics.objective_score,
                current_score=base_metrics.objective_score,
                max_util=base_metrics.max_utilization,
                n_supports=base_metrics.total_supports,
            )
        ]

        current_proj = project.model_copy(deep=True)
        current_metrics = base_metrics
        best_proj = current_proj
        best_metrics = current_metrics

        slots = generate_candidate_slots(project, catalog, cfg)

        # Stage 1: Engineering heuristic seed
        seed_supports = build_heuristic_seed_supports(project, catalog, cfg, slots)
        seed_proj = project.model_copy(update={"supports": seed_supports})
        seed_sig = _project_signature(seed_proj)
        if seed_sig not in pool:
            res = self._evaluate(
                seed_proj,
                catalog,
                cfg,
                locked_ids,
                nozzle_ids,
                base_mass,
                base_noz_f,
                base_noz_m,
                exact=False,
            )
            evaluations += 1
            if res is not None:
                sm, _ = res
                pool[seed_sig] = (seed_proj, sm)
                if sm.objective_score < best_metrics.objective_score:
                    best_proj, best_metrics = seed_proj, sm
                    current_proj, current_metrics = seed_proj, sm
                    notes.append("Stufe 1 (Heuristik) hat eine verbesserte Startlösung gefunden.")

        # Stage 2a: Structural steel profile downsizing (i_beam / box)
        if cfg.optimize_profiles:
            sec_groups: dict[str, list[int]] = {}
            for idx, seg in enumerate(best_proj.segments):
                cands = get_profile_downsize_candidates(seg.section_id, catalog)
                if len(cands) > 1:
                    sec_groups.setdefault(seg.section_id, []).append(idx)

            for sec_id, seg_indices in sec_groups.items():
                candidates = get_profile_downsize_candidates(sec_id, catalog)
                for cand_sec in candidates:
                    if cand_sec == sec_id:
                        continue
                    new_segs = [s.model_copy(deep=True) for s in best_proj.segments]
                    for idx in seg_indices:
                        new_segs[idx].section_id = cand_sec
                    cand_proj = best_proj.model_copy(update={"segments": new_segs})
                    sig = _project_signature(cand_proj)
                    if sig in pool:
                        continue
                    res = self._evaluate(
                        cand_proj,
                        catalog,
                        cfg,
                        locked_ids,
                        nozzle_ids,
                        base_mass,
                        base_noz_f,
                        base_noz_m,
                        exact=False,
                    )
                    evaluations += 1
                    if res is None:
                        continue
                    cm, _ = res
                    pool[sig] = (cand_proj, cm)
                    if (
                        cm.overall_status == "PASS"
                        and cm.objective_score < best_metrics.objective_score
                    ):
                        best_proj, best_metrics = cand_proj, cm
                        current_proj, current_metrics = cand_proj, cm
                        notes.append(f"Profilreduktion gefunden: {sec_id} → {cand_sec}.")
                        break

        # Stage 2b: Simulated Annealing over support topology/type/position
        counter = [len(project.supports) + 10]
        if slots or any(s.id not in locked_ids for s in current_proj.supports):
            t_start = 8.0
            t_end = 0.25
            for it in range(1, cfg.max_iterations + 1):
                frac = it / max(cfg.max_iterations, 1)
                temp = t_start * ((t_end / t_start) ** frac)
                cand_proj = self._mutate(current_proj, locked_ids, slots, cfg, rng, counter)
                if cand_proj is None:
                    continue
                sig = _project_signature(cand_proj)
                if sig in pool:
                    cm = pool[sig][1]
                else:
                    res = self._evaluate(
                        cand_proj,
                        catalog,
                        cfg,
                        locked_ids,
                        nozzle_ids,
                        base_mass,
                        base_noz_f,
                        base_noz_m,
                        exact=False,
                    )
                    evaluations += 1
                    if res is None:
                        continue
                    cm = res[0]
                    pool[sig] = (cand_proj, cm)

                delta = cm.objective_score - current_metrics.objective_score
                if delta <= 0.0 or rng.random() < math.exp(-min(delta / max(temp, 1e-6), 40.0)):
                    current_proj, current_metrics = cand_proj, cm

                if cm.objective_score < best_metrics.objective_score:
                    best_proj, best_metrics = cand_proj, cm

                history.append(
                    OptimizationIterationPoint(
                        iteration=it,
                        best_score=best_metrics.objective_score,
                        current_score=current_metrics.objective_score,
                        max_util=best_metrics.max_utilization,
                        n_supports=best_metrics.total_supports,
                    )
                )

            # Final greedy pruning pass on remaining mutable supports
            pruned = True
            while pruned:
                pruned = False
                mutable_ids = [s.id for s in best_proj.supports if s.id not in locked_ids]
                for rem_id in mutable_ids:
                    cand_proj = best_proj.model_copy(
                        update={"supports": [s for s in best_proj.supports if s.id != rem_id]}
                    )
                    sig = _project_signature(cand_proj)
                    if sig in pool:
                        cm = pool[sig][1]
                    else:
                        res = self._evaluate(
                            cand_proj,
                            catalog,
                            cfg,
                            locked_ids,
                            nozzle_ids,
                            base_mass,
                            base_noz_f,
                            base_noz_m,
                            exact=False,
                        )
                        evaluations += 1
                        if res is None:
                            continue
                        cm = res[0]
                        pool[sig] = (cand_proj, cm)
                    if (
                        cm.overall_status == "PASS"
                        and cm.span_violations == 0
                        and cm.objective_score < best_metrics.objective_score
                    ):
                        best_proj, best_metrics = cand_proj, cm
                        pruned = True
                        break

        # Stage 3: Select diverse top-K unique candidates and re-evaluate on exact standard mesh
        ranked_raw = sorted(pool.values(), key=lambda pair: pair[1].objective_score)
        selected: list[tuple[PipingProject, CandidateMetrics]] = []
        seen_sigs: set[tuple] = set()

        def _try_add(pair: tuple[PipingProject, CandidateMetrics]) -> None:
            sig = _project_signature(pair[0])
            if sig in seen_sigs or len(selected) >= cfg.top_k:
                return
            seen_sigs.add(sig)
            selected.append(pair)

        if ranked_raw:
            _try_add(ranked_raw[0])
        feasible_raw = [
            p for p in ranked_raw if p[1].overall_status == "PASS" and p[1].span_violations == 0
        ]
        if feasible_raw:
            _try_add(min(feasible_raw, key=lambda p: (p[1].total_supports, p[1].objective_score)))
            _try_add(min(feasible_raw, key=lambda p: (p[1].steel_mass_kg, p[1].objective_score)))
            if nozzle_ids:
                _try_add(
                    min(
                        feasible_raw,
                        key=lambda p: (
                            p[1].nozzle_max_force_kn + p[1].nozzle_max_moment_knm,
                            p[1].objective_score,
                        ),
                    )
                )
        for pair in ranked_raw:
            _try_add(pair)

        variants: list[OptimizationVariant] = []
        best_span_table = base_span_table
        for idx, (v_proj, _) in enumerate(selected):
            use_aster = cfg.verify_with_code_aster and idx == 0
            exact_res = self._evaluate(
                v_proj,
                catalog,
                cfg,
                locked_ids,
                nozzle_ids,
                base_mass,
                base_noz_f,
                base_noz_m,
                exact=True,
                use_code_aster=use_aster,
            )
            if exact_res is None and use_aster:
                notes.append("code_aster-Verifikation fehlgeschlagen; LinearBeamSolver verwendet.")
                exact_res = self._evaluate(
                    v_proj,
                    catalog,
                    cfg,
                    locked_ids,
                    nozzle_ids,
                    base_mass,
                    base_noz_f,
                    base_noz_m,
                    exact=True,
                    use_code_aster=False,
                )
            if exact_res is None:
                continue
            vm, v_spans = exact_res
            if idx == 0:
                best_span_table = v_spans
            p_diff = _profile_diff(project, v_proj)
            if idx == 0:
                label = "Bestes Gesamtergebnis"
            elif vm.steel_mass_kg < base_metrics.steel_mass_kg - 0.5:
                label = "Leichtester Träger"
            elif nozzle_ids and vm.nozzle_max_force_kn < base_metrics.nozzle_max_force_kn - 0.05:
                label = "Minimale Stutzenlast"
            elif vm.total_supports < base_metrics.total_supports:
                label = "Minimale Halterungen"
            else:
                label = f"Alternative {idx + 1}"

            parts = [
                f"{vm.total_supports} Lager",
                f"η = {vm.max_utilization * 100:.1f} % ({vm.overall_status})",
            ]
            if vm.max_span_m > 0.0:
                parts.append(f"max. L = {vm.max_span_m:.2f} m")
            if nozzle_ids:
                parts.append(f"Stutzen {vm.nozzle_max_force_kn:.2f} kN")
            if p_diff:
                parts.append(f"Masse {vm.steel_mass_kg:.0f} kg")
            variants.append(
                OptimizationVariant(
                    rank=idx + 1,
                    label=label,
                    summary=" · ".join(parts),
                    metrics=vm,
                    project=v_proj,
                    profile_changes=p_diff,
                )
            )

        if not variants:
            variants.append(
                OptimizationVariant(
                    rank=1,
                    label="Ausgangsmodell (Baseline)",
                    summary=(
                        f"{base_metrics.total_supports} Lager · "
                        f"η = {base_metrics.max_utilization * 100:.1f} %"
                    ),
                    metrics=base_metrics,
                    project=project,
                )
            )

        best_final = variants[0].metrics
        elapsed = round(time.perf_counter() - t0, 3)
        return OptimizationReport(
            baseline=base_metrics,
            best=best_final,
            variants=variants,
            span_table=best_span_table,
            history=history,
            evaluations=evaluations,
            elapsed_s=elapsed,
            notes=notes,
        )
