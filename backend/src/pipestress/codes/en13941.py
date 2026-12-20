"""EN 13941 district heating (KMR) von Mises equivalent stress checker."""

from __future__ import annotations

import math

from pipestress.catalog import CatalogStore
from pipestress.meshing import FEMesh
from pipestress.model import PipingProject, ResultSet

from .common import (
    assemble_report,
    classify_load_cases,
    cyclic_reduction_factor_en13480,
    evaluate_buckling_checks,
    evaluate_support_checks,
    extract_operating_conditions,
    extract_surge_and_cycle_info,
    hoop_stress_pa,
    pressure_axial_stress_pa,
    status_from_util,
    sum_element_forces_by_id,
)
from .models import CodeCheckReport, ElementCheckResult


def _von_mises_pipe(
    sigma_h: float,
    sigma_ax_mean: float,
    sigma_bend: float,
    tau_torsion: float,
) -> float:
    s_pos = sigma_ax_mean + sigma_bend
    s_neg = sigma_ax_mean - sigma_bend
    vm_pos = math.sqrt(s_pos**2 - s_pos * sigma_h + sigma_h**2 + 3.0 * tau_torsion**2)
    vm_neg = math.sqrt(s_neg**2 - s_neg * sigma_h + sigma_h**2 + 3.0 * tau_torsion**2)
    return max(vm_pos, vm_neg)


class EN13941Checker:
    """Primary and operating von Mises stress checks per EN 13941."""

    code_name = "EN13941"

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
        gravity_ids, thermal_ids, _ = classify_load_cases(project)
        sust_forces = sum_element_forces_by_id(results, gravity_ids)
        th_forces = sum_element_forces_by_id(results, thermal_ids)

        element_checks: list[ElementCheckResult] = []
        notes: list[str] = [
            f"EN 13941 von Mises check at T_op={t_op:.1f} °C, P={p_max / 1e5:.2f} bar.",
            f"Operating limit uses shakedown range 2.0 * f_cyc * f_h (f_cyc={f_cyc:.2f}).",
        ]
        if p_surge_max > 0.0:
            notes.append(f"Druckstoß berücksichtigt: Δp_surge = {p_surge_max / 1e5:.2f} bar.")
        if n_cycles > 0:
            notes.append(f"An-/Abfahrzyklen: N = {n_cycles} (f_cyc = {f_cyc:.2f}).")
        if grad_t1_k > 0.0:
            notes.append(f"Thermoschock-Wandgradient ΔT1 = {grad_t1_k:.1f} K gemeldet.")

        for elem in mesh.elements:
            sec = catalog.get_section(elem.section_id)
            mat = catalog.get_material(elem.material_id)
            f_h = mat.f_allow_at(t_op)
            sif = elem.sif
            sigma_h = hoop_stress_pa(sec, p_max)
            sigma_lp = pressure_axial_stress_pa(sec, p_max)
            n_i = mesh.nodes[elem.node_i].id
            n_j = mesh.nodes[elem.node_j].id

            _, mb_sust, t_sust, n_sust_signed = sust_forces.get(elem.id, (0.0, 0.0, 0.0, 0.0))
            sigma_ax_prim = sigma_lp + (n_sust_signed / sec.area_m2)
            sigma_b_prim = sif * mb_sust / sec.W_m3
            tau_prim = t_sust / (2.0 * sec.W_m3)
            vm_prim = _von_mises_pipe(sigma_h, sigma_ax_prim, sigma_b_prim, tau_prim)
            u_prim = vm_prim / f_h

            element_checks.append(
                ElementCheckResult(
                    element_id=elem.id,
                    segment_id=elem.segment_id,
                    node_i=n_i,
                    node_j=n_j,
                    check_name="primary",
                    formula_ref="EN 13941 (von Mises G+P)",
                    stress_pa=vm_prim,
                    allowable_pa=f_h,
                    utilization=u_prim,
                    status=status_from_util(u_prim),
                    sif=sif,
                )
            )

            if thermal_ids:
                _, mb_th, t_th, n_th_signed = th_forces.get(elem.id, (0.0, 0.0, 0.0, 0.0))
                sigma_ax_op = sigma_ax_prim + (n_th_signed / sec.area_m2)
                sigma_b_op = sif * (mb_sust + mb_th) / sec.W_m3
                tau_op = (t_sust + t_th) / (2.0 * sec.W_m3)
                vm_op = _von_mises_pipe(sigma_h, sigma_ax_op, sigma_b_op, tau_op)
                allow_op = 2.0 * f_cyc * f_h
                u_op = vm_op / allow_op

                element_checks.append(
                    ElementCheckResult(
                        element_id=elem.id,
                        segment_id=elem.segment_id,
                        node_i=n_i,
                        node_j=n_j,
                        check_name="operating",
                        formula_ref="EN 13941 (von Mises G+P+T)",
                        stress_pa=vm_op,
                        allowable_pa=allow_op,
                        utilization=u_op,
                        status=status_from_util(u_op),
                        sif=sif,
                    )
                )

        buckling_checks, buck_notes = evaluate_buckling_checks(project, mesh, results, catalog)
        element_checks.extend(buckling_checks)
        notes.extend(buck_notes)
        support_checks = evaluate_support_checks(project, results)
        return assemble_report(self.code_name, project.id, element_checks, support_checks, notes)
