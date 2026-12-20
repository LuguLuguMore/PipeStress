"""EN 1998-1 §4.3.5 / SIA 261 seismic equivalent force helper and TGA piping checker."""

from __future__ import annotations

import math

from pipestress.catalog import CatalogStore
from pipestress.meshing import FEMesh
from pipestress.model import (
    PipingProject,
    PointLoadCase,
    ResultSet,
    SnowLoadCase,
    StraightPipeSegment,
)

from .common import (
    assemble_report,
    classify_load_cases,
    cyclic_reduction_factor_en13480,
    evaluate_buckling_checks,
    evaluate_support_checks,
    extract_operating_conditions,
    extract_surge_and_cycle_info,
    max_element_end_forces,
    pressure_axial_stress_pa,
    status_from_util,
    sum_element_forces_by_id,
    thermal_shock_stress_pa,
)
from .models import CodeCheckReport, ElementCheckResult

G_STD = 9.80665


def compute_ec8_seismic_accel_g(
    a_g_mps2: float,
    soil_factor_s: float = 1.0,
    importance_gamma_a: float = 1.0,
    behavior_q_a: float = 2.0,
    z_over_h: float = 1.0,
    t_a_over_t_1: float = 0.0,
) -> float:
    """Compute equivalent horizontal seismic coefficient S_a / q_a [g] per EN 1998-1 §4.3.5.2.

    S_a = alpha * S * [3 * (1 + z/H) / (1 + (1 - T_a/T_1)^2) - 0.5]
    where alpha = a_g / g.
    """
    alpha = a_g_mps2 / G_STD
    s_a = alpha * soil_factor_s * (3.0 * (1.0 + z_over_h) / (1.0 + (1.0 - t_a_over_t_1) ** 2) - 0.5)
    return s_a * importance_gamma_a / behavior_q_a


class EC8TGAChecker:
    """HVAC/TGA piping stress + gravity sag deflection checker with EC8 seismic checks."""

    code_name = "EC8_TGA"

    def evaluate(
        self,
        project: PipingProject,
        mesh: FEMesh,
        results: ResultSet,
        catalog: CatalogStore,
    ) -> CodeCheckReport:
        t_op, p_max = extract_operating_conditions(project)
        p_surge_max, n_cycles, grad_t1_k = extract_surge_and_cycle_info(project, catalog)
        f_cyc = cyclic_reduction_factor_en13480(n_cycles) if n_cycles > 0 else 1.0
        gravity_ids, thermal_ids, occasional_ids = classify_load_cases(project)
        sust_forces = sum_element_forces_by_id(results, gravity_ids)

        node_coords = {n.id: n.coords for n in project.nodes}
        span_lengths: dict[str, float] = {}
        ibeam_z_coords: dict[float, list[tuple[float, float]]] = {}
        for seg in project.segments:
            if isinstance(seg, StraightPipeSegment):
                p1 = node_coords[seg.start_node_id]
                p2 = node_coords[seg.end_node_id]
                dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
                span_len = math.sqrt(dx * dx + dy * dy + dz * dz)
                horiz_len = math.hypot(dx, dy)
                if span_len >= 0.5 and horiz_len >= 0.5 * span_len:
                    span_lengths[seg.id] = span_len
                    if catalog.get_section(seg.section_id).profile_shape == "i_beam":
                        z_key = round(0.5 * (p1[2] + p2[2]), 3)
                        ibeam_z_coords.setdefault(z_key, []).extend(
                            [(p1[0], p1[1]), (p2[0], p2[1])]
                        )

        # For subdivided continuous crane girders, use total horizontal span L (EN 1993-6)
        ibeam_total_span: dict[float, float] = {}
        for z_key, pts in ibeam_z_coords.items():
            xs = [pt[0] for pt in pts]
            ys = [pt[1] for pt in pts]
            ibeam_total_span[z_key] = math.hypot(max(xs) - min(xs), max(ys) - min(ys))

        element_checks: list[ElementCheckResult] = []
        notes: list[str] = [
            f"EC8 / SIA 261 TGA evaluation at T_op={t_op:.1f} °C, P={p_max / 1e5:.2f} bar.",
            "Gravity sag deflection limit: L_span / 250 on straight pipe spans.",
        ]
        if p_surge_max > 0.0:
            notes.append(f"Druckstoß berücksichtigt: Δp_surge = {p_surge_max / 1e5:.2f} bar.")
        if n_cycles > 0:
            notes.append(f"An-/Abfahrzyklen: N = {n_cycles} → f_cyc = {f_cyc:.2f}.")
        if grad_t1_k > 0.0:
            notes.append(f"Thermoschock-Wandgradient ΔT1 = {grad_t1_k:.1f} K berücksichtigt.")

        for elem in mesh.elements:
            if elem.is_compensator:
                continue
            sec = catalog.get_section(elem.section_id)
            mat = catalog.get_material(elem.material_id)
            f_c = mat.f_allow_at(project.ref_temperature_c)
            f_h = mat.f_allow_at(t_op)
            f_a = f_cyc * (1.25 * f_c + 0.25 * f_h)
            sif = elem.sif
            b_factor = max(1.0, 0.75 * sif)
            is_struct = sec.profile_shape != "pipe"
            is_ibeam = sec.profile_shape == "i_beam"
            sigma_lp = 0.0 if is_struct else pressure_axial_stress_pa(sec, p_max)
            sigma_lp_surge = 0.0 if is_struct else pressure_axial_stress_pa(sec, p_surge_max)
            sigma_shock = thermal_shock_stress_pa(
                mat.E_at(t_op), mat.alpha_at(t_op), mat.poisson, grad_t1_k
            )
            n_i = mesh.nodes[elem.node_i].id
            n_j = mesh.nodes[elem.node_j].id

            n_sust, mb_sust, _ = sust_forces.get(elem.id, (0.0, 0.0, 0.0, 0.0))[:3]
            if is_ibeam:
                mb_sust_stress = 0.0
                for g_id in gravity_ids:
                    g_res = results.load_case_results.get(g_id)
                    if g_res is None:
                        continue
                    ef_g = g_res.element_forces[elem.index]
                    s_i = abs(ef_g.end_i.My) / sec.Wy_m3 + abs(ef_g.end_i.Mz) / sec.Wz_m3
                    s_j = abs(ef_g.end_j.My) / sec.Wy_m3 + abs(ef_g.end_j.Mz) / sec.Wz_m3
                    mb_sust_stress += max(s_i, s_j)
                sigma_1 = sigma_lp + (n_sust / sec.area_m2) + mb_sust_stress
            else:
                sigma_1 = sigma_lp + (n_sust / sec.area_m2) + (b_factor * mb_sust / sec.W_m3)
            u_1 = sigma_1 / f_h
            element_checks.append(
                ElementCheckResult(
                    element_id=elem.id,
                    segment_id=elem.segment_id,
                    node_i=n_i,
                    node_j=n_j,
                    check_name="sustained",
                    formula_ref="TGA / EN 13480-3 Eq. 12.3.2-1",
                    stress_pa=sigma_1,
                    allowable_pa=f_h,
                    utilization=u_1,
                    status=status_from_util(u_1),
                    sif=sif,
                )
            )

            # Seismic / occasional check
            max_s2 = sigma_1 + sigma_lp_surge
            has_occ = p_surge_max > 0.0
            for lc_id in occasional_ids:
                lc_res = results.load_case_results.get(lc_id)
                if lc_res is None:
                    continue
                ef = lc_res.element_forces[elem.index]
                n_occ, mb_occ, _ = max_element_end_forces(ef)
                if is_ibeam:
                    s_i = abs(ef.end_i.My) / sec.Wy_m3 + abs(ef.end_i.Mz) / sec.Wz_m3
                    s_j = abs(ef.end_j.My) / sec.Wy_m3 + abs(ef.end_j.Mz) / sec.Wz_m3
                    mb_occ_stress = max(s_i, s_j)
                else:
                    mb_occ_stress = b_factor * mb_occ / sec.W_m3
                s2 = sigma_1 + sigma_lp_surge + (n_occ / sec.area_m2) + mb_occ_stress
                max_s2 = max(max_s2, s2)
                has_occ = True
            if has_occ:
                allow_occ = 1.2 * f_h
                u_2 = max_s2 / allow_occ
                element_checks.append(
                    ElementCheckResult(
                        element_id=elem.id,
                        segment_id=elem.segment_id,
                        node_i=n_i,
                        node_j=n_j,
                        check_name="seismic_occasional",
                        formula_ref="EN 1998-1 §4.3.5 / SIA 261",
                        stress_pa=max_s2,
                        allowable_pa=allow_occ,
                        utilization=u_2,
                        status=status_from_util(u_2),
                        sif=sif,
                    )
                )

            # Expansion check
            max_s3 = 0.0
            has_th = False
            for lc_id in thermal_ids:
                lc_res = results.load_case_results.get(lc_id)
                if lc_res is None:
                    continue
                ef = lc_res.element_forces[elem.index]
                _, mb_th, t_th = max_element_end_forces(ef)
                s3 = math.hypot(sif * mb_th, t_th) / sec.W_m3
                max_s3 = max(max_s3, s3)
                has_th = True
            if has_th:
                max_s3 += sigma_shock
                u_3 = max_s3 / f_a
                element_checks.append(
                    ElementCheckResult(
                        element_id=elem.id,
                        segment_id=elem.segment_id,
                        node_i=n_i,
                        node_j=n_j,
                        check_name="expansion",
                        formula_ref="EN 13480-3 Eq. 12.3.4-1",
                        stress_pa=max_s3,
                        allowable_pa=f_a,
                        utilization=u_3,
                        status=status_from_util(u_3),
                        sif=sif,
                    )
                )

            # Deflection check on horizontal spans (crane i_beam: L/500, pipes: L/250)
            span_len = span_lengths.get(elem.segment_id)
            if span_len is not None and span_len > 1e-6 and gravity_ids:
                check_lc_ids = list(gravity_ids)
                if is_ibeam:
                    check_lc_ids.extend(
                        lc.id
                        for lc in project.load_cases
                        if isinstance(lc, (PointLoadCase, SnowLoadCase))
                    )
                max_uz = 0.0
                for d_id in check_lc_ids:
                    d_res = results.load_case_results.get(d_id)
                    if d_res is None:
                        continue
                    uz_i = abs(d_res.displacements[n_i].uz)
                    uz_j = abs(d_res.displacements[n_j].uz)
                    max_uz = max(max_uz, uz_i, uz_j)
                if is_ibeam:
                    z_mid = 0.5 * (
                        mesh.nodes[elem.node_i].coords[2] + mesh.nodes[elem.node_j].coords[2]
                    )
                    z_key = round(z_mid, 3)
                    span_len = max(span_len, ibeam_total_span.get(z_key, span_len))
                ratio_lim = 500.0 if is_ibeam else 250.0
                allow_uz = span_len / ratio_lim
                u_def = max_uz / allow_uz
                formula_def = (
                    "EN 1993-6 crane deflection (|uz| <= L/500)"
                    if is_ibeam
                    else "TGA sag limit (|uz| <= L/250)"
                )
                element_checks.append(
                    ElementCheckResult(
                        element_id=elem.id,
                        segment_id=elem.segment_id,
                        node_i=n_i,
                        node_j=n_j,
                        check_name="deflection",
                        formula_ref=formula_def,
                        stress_pa=max_uz,
                        allowable_pa=allow_uz,
                        utilization=u_def,
                        status=status_from_util(u_def),
                        sif=1.0,
                    )
                )

        buckling_checks, buck_notes = evaluate_buckling_checks(project, mesh, results, catalog)
        element_checks.extend(buckling_checks)
        notes.extend(buck_notes)
        support_checks = evaluate_support_checks(project, results)
        return assemble_report(self.code_name, project.id, element_checks, support_checks, notes)
