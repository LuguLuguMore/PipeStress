"""Shared helpers, protocol, and stress formulas for piping code checkers (SI units)."""

from __future__ import annotations

import math
from typing import Protocol

from pipestress.catalog import CatalogStore, PipeSection
from pipestress.meshing import FEMesh
from pipestress.model import (
    ElementInternalForces,
    GravityLoadCase,
    PipingProject,
    PointLoadCase,
    PressureLoadCase,
    ResultSet,
    SeismicSpectrumLoadCase,
    SeismicStaticLoadCase,
    SnowLoadCase,
    StartupShutdownLoadCase,
    ThermalLoadCase,
    WaterHammerLoadCase,
    WindLoadCase,
)

from .models import CheckStatus, CodeCheckReport, ElementCheckResult, SupportCheckResult


class CodeChecker(Protocol):
    """Unified interface for all design code verification modules."""

    code_name: str

    def evaluate(
        self,
        project: PipingProject,
        mesh: FEMesh,
        results: ResultSet,
        catalog: CatalogStore,
    ) -> CodeCheckReport: ...


def hoop_stress_pa(sec: PipeSection, p_pa: float) -> float:
    """Thin/mean-diameter Barlow hoop stress p * (D_o - t) / (2 * t)."""
    if p_pa <= 0.0:
        return 0.0
    return p_pa * (sec.outer_diameter_m - sec.wall_thickness_m) / (2.0 * sec.wall_thickness_m)


def pressure_axial_stress_pa(sec: PipeSection, p_pa: float) -> float:
    """Closed-end axial pressure stress p * d_i^2 / (d_o^2 - d_i^2)."""
    if p_pa <= 0.0:
        return 0.0
    d_o = sec.outer_diameter_m
    d_i = sec.inner_diameter_m
    return p_pa * (d_i * d_i) / (d_o * d_o - d_i * d_i)


def max_element_end_forces(ef: ElementInternalForces) -> tuple[float, float, float]:
    """Return (max_abs_N, max_resultant_Mb, max_abs_T) across element ends i and j."""
    n_max = max(abs(ef.end_i.N), abs(ef.end_j.N))
    mb_i = math.hypot(ef.end_i.My, ef.end_i.Mz)
    mb_j = math.hypot(ef.end_j.My, ef.end_j.Mz)
    mb_max = max(mb_i, mb_j)
    t_max = max(abs(ef.end_i.T), abs(ef.end_j.T))
    return n_max, mb_max, t_max


def max_signed_axial_force(ef: ElementInternalForces) -> float:
    """Return the axial force value (signed) with larger absolute magnitude."""
    return ef.end_i.N if abs(ef.end_i.N) >= abs(ef.end_j.N) else ef.end_j.N


def cyclic_reduction_factor_en13480(n_cycles: int) -> float:
    """EN 13480-3 Table 12.1.3-1 cyclic stress range reduction factor f."""
    if n_cycles <= 7_000:
        return 1.0
    if n_cycles <= 14_000:
        return 0.9
    if n_cycles <= 22_000:
        return 0.8
    if n_cycles <= 45_000:
        return 0.7
    if n_cycles <= 100_000:
        return 0.6
    return 0.5


def thermal_shock_stress_pa(
    e_pa: float,
    alpha: float,
    poisson: float,
    delta_t1_k: float,
) -> float:
    """Linear through-wall thermal gradient peak stress E * alpha * |dT1| / (2 * (1 - nu))."""
    if delta_t1_k == 0.0:
        return 0.0
    return e_pa * alpha * abs(delta_t1_k) / (2.0 * (1.0 - poisson))


def extract_operating_conditions(project: PipingProject) -> tuple[float, float]:
    """Return (max_operating_temp_c, max_internal_pressure_pa) across project load cases."""
    t_op = project.ref_temperature_c
    thermal_temps: list[float] = []
    pressures: list[float] = []
    for lc in project.load_cases:
        if isinstance(lc, ThermalLoadCase):
            thermal_temps.append(lc.operating_temperature_c)
        elif isinstance(lc, StartupShutdownLoadCase):
            thermal_temps.append(lc.t_max_c)
            pressures.append(lc.p_max_pa)
        elif isinstance(lc, PressureLoadCase):
            pressures.append(lc.internal_pressure_pa)

    if thermal_temps:
        t_op = max(thermal_temps)
    p_max = max(pressures) if pressures else 0.0
    return t_op, p_max


def extract_surge_and_cycle_info(
    project: PipingProject,
    catalog: CatalogStore,
) -> tuple[float, int, float]:
    """Return (max_surge_pressure_pa, max_cycles, max_radial_gradient_k)."""
    default_rho = 1000.0
    seg_densities = [
        catalog.get_fluid(seg.fluid_id).density_at(project.ref_temperature_c)
        for seg in project.segments
        if seg.fluid_id is not None
    ]
    max_rho = max(seg_densities) if seg_densities else default_rho

    max_surge_pa = 0.0
    max_cycles = 0
    max_grad_k = 0.0
    for lc in project.load_cases:
        if isinstance(lc, WaterHammerLoadCase):
            dp = (
                float(lc.surge_pressure_pa)
                if lc.surge_pressure_pa is not None
                else float(max_rho * lc.wave_speed_mps * lc.delta_velocity_mps)
            )
            max_surge_pa = max(max_surge_pa, dp)
        elif isinstance(lc, StartupShutdownLoadCase):
            max_cycles = max(max_cycles, lc.n_cycles)
            max_grad_k = max(max_grad_k, abs(lc.radial_temp_gradient_k))
    return max_surge_pa, max_cycles, max_grad_k


def classify_load_cases(
    project: PipingProject,
) -> tuple[list[str], list[str], list[str]]:
    """Return (gravity_ids, thermal_ids, occasional_ids)."""
    gravity_ids: list[str] = []
    thermal_ids: list[str] = []
    occasional_ids: list[str] = []
    for lc in project.load_cases:
        if isinstance(lc, GravityLoadCase):
            gravity_ids.append(lc.id)
        elif isinstance(lc, (ThermalLoadCase, StartupShutdownLoadCase)):
            thermal_ids.append(lc.id)
        elif isinstance(
            lc,
            (
                SeismicStaticLoadCase,
                SeismicSpectrumLoadCase,
                PointLoadCase,
                WaterHammerLoadCase,
                WindLoadCase,
                SnowLoadCase,
            ),
        ):
            occasional_ids.append(lc.id)
    return gravity_ids, thermal_ids, occasional_ids


def sum_element_forces_by_id(
    results: ResultSet,
    load_case_ids: list[str],
) -> dict[str, tuple[float, float, float, float]]:
    """Accumulate (abs_N_sum, Mb_sum, T_sum, signed_N_sum) per element_id over load cases."""
    acc: dict[str, list[float]] = {}
    for lc_id in load_case_ids:
        lc_res = results.load_case_results.get(lc_id)
        if lc_res is None:
            continue
        for ef in lc_res.element_forces:
            n_abs, mb, t_abs = max_element_end_forces(ef)
            n_signed = max_signed_axial_force(ef)
            entry = acc.setdefault(ef.element_id, [0.0, 0.0, 0.0, 0.0])
            entry[0] += n_abs
            entry[1] += mb
            entry[2] += t_abs
            entry[3] += n_signed
    return {k: (v[0], v[1], v[2], v[3]) for k, v in acc.items()}


def status_from_util(utilization: float) -> CheckStatus:
    return "FAIL" if utilization > 1.0 + 1e-9 else "PASS"


def evaluate_support_checks(
    project: PipingProject,
    results: ResultSet,
) -> list[SupportCheckResult]:
    """Build governing reaction envelope checks across all computed load cases."""
    sup_map = {s.id: s for s in project.supports}
    all_result_maps = list(results.load_case_results.values()) + list(
        results.combination_results.values()
    )

    checks: list[SupportCheckResult] = []
    for sup_id, sup in sup_map.items():
        best_util = -1.0
        best_mag = -1.0
        best_lc_id = ""
        best_vec = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
        best_node_id = sup.node_id or ""

        for lc_res in all_result_maps:
            reac = lc_res.support_reactions.get(sup_id)
            if reac is None:
                continue
            f_mag = math.sqrt(reac.fx**2 + reac.fy**2 + reac.fz**2)
            has_limits = (
                sup.allowable_force_n is not None or sup.allowable_moment_nm is not None
            )
            if has_limits:
                u_parts: list[float] = []
                if sup.allowable_force_n is not None:
                    ax, ay, az = sup.allowable_force_n
                    if ax > 0.0:
                        u_parts.append(abs(reac.fx) / ax)
                    if ay > 0.0:
                        u_parts.append(abs(reac.fy) / ay)
                    if az > 0.0:
                        u_parts.append(abs(reac.fz) / az)
                if sup.allowable_moment_nm is not None:
                    amx, amy, amz = sup.allowable_moment_nm
                    if amx > 0.0:
                        u_parts.append(abs(reac.mx) / amx)
                    if amy > 0.0:
                        u_parts.append(abs(reac.my) / amy)
                    if amz > 0.0:
                        u_parts.append(abs(reac.mz) / amz)
                util = max(u_parts) if u_parts else 0.0
                is_worse = util > best_util or (abs(util - best_util) < 1e-12 and f_mag > best_mag)
            else:
                util = 0.0
                is_worse = f_mag > best_mag

            if is_worse:
                best_util = util
                best_mag = f_mag
                best_lc_id = lc_res.load_case_id
                best_node_id = reac.node_id
                best_vec = (reac.fx, reac.fy, reac.fz, reac.mx, reac.my, reac.mz)

        if best_lc_id == "":
            continue

        util_final = max(0.0, best_util)
        has_any_limit = (
            sup.allowable_force_n is not None or sup.allowable_moment_nm is not None
        )
        status: CheckStatus = status_from_util(util_final) if has_any_limit else "PASS"
        checks.append(
            SupportCheckResult(
                support_id=sup_id,
                node_id=best_node_id,
                load_case_id=best_lc_id,
                fx_n=best_vec[0],
                fy_n=best_vec[1],
                fz_n=best_vec[2],
                mx_nm=best_vec[3],
                my_nm=best_vec[4],
                mz_nm=best_vec[5],
                allowable_force_n=sup.allowable_force_n,
                allowable_moment_nm=sup.allowable_moment_nm,
                utilization=util_final,
                status=status,
            )
        )
    return checks


def assemble_report(
    design_code: str,
    project_id: str,
    element_checks: list[ElementCheckResult],
    support_checks: list[SupportCheckResult],
    notes: list[str] | None = None,
) -> CodeCheckReport:
    """Aggregate element and support checks into a CodeCheckReport."""
    element_max: dict[str, float] = {}
    summary: dict[str, float] = {}
    max_util = 0.0
    gov_elem: str | None = None
    gov_check: str | None = None
    has_fail = False

    for ec in element_checks:
        element_max[ec.element_id] = max(element_max.get(ec.element_id, 0.0), ec.utilization)
        summary[ec.check_name] = max(summary.get(ec.check_name, 0.0), ec.utilization)
        if ec.utilization >= max_util:
            max_util = ec.utilization
            gov_elem = ec.element_id
            gov_check = ec.check_name
        if ec.status == "FAIL":
            has_fail = True

    for sc in support_checks:
        if sc.allowable_force_n is not None or sc.allowable_moment_nm is not None:
            summary["support_reactions"] = max(
                summary.get("support_reactions", 0.0), sc.utilization
            )
            if sc.utilization > max_util:
                max_util = sc.utilization
                gov_elem = sc.support_id
                gov_check = "support_reactions"
        if sc.status == "FAIL":
            has_fail = True

    overall: CheckStatus = "FAIL" if has_fail else "PASS"
    return CodeCheckReport(
        design_code=design_code,
        project_id=project_id,
        overall_status=overall,
        max_utilization=max_util,
        governing_element_id=gov_elem,
        governing_check=gov_check,
        element_checks=element_checks,
        element_max_utilization=element_max,
        support_checks=support_checks,
        summary_by_category=summary,
        notes=notes or [],
    )
