"""EN 12201 / DVS 2210-1 checker for cold district heating / anergie PE100 SDR 11/17 pipes."""

from __future__ import annotations

import math

from pipestress.catalog import CatalogStore
from pipestress.meshing import FEMesh
from pipestress.model import PipingProject, ResultSet

from .common import (
    assemble_report,
    classify_load_cases,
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


class EN12201PE100Checker:
    """Stress checks for buried/above-ground PE100 SDR 11 & SDR 17 anergie pipelines."""

    code_name = "EN12201_PE100"

    def evaluate(
        self,
        project: PipingProject,
        mesh: FEMesh,
        results: ResultSet,
        catalog: CatalogStore,
    ) -> CodeCheckReport:
        t_op, p_max = extract_operating_conditions(project)
        p_surge_max, n_cycles, _ = extract_surge_and_cycle_info(project, catalog)
        gravity_ids, thermal_ids, _ = classify_load_cases(project)
        all_op_ids = gravity_ids + thermal_ids
        op_forces = sum_element_forces_by_id(results, all_op_ids)

        sdr_detected: set[str] = set()
        mat_detected: set[str] = set()
        element_checks: list[ElementCheckResult] = []

        for elem in mesh.elements:
            sec = catalog.get_section(elem.section_id)
            mat = catalog.get_material(elem.material_id)
            f_allow = mat.f_allow_at(t_op)
            sdr_val = sec.outer_diameter_m / sec.wall_thickness_m
            sdr_detected.add(f"SDR {round(sdr_val)}")
            mat_detected.add(mat.id)

            sigma_h = hoop_stress_pa(sec, p_max)
            sigma_lp = pressure_axial_stress_pa(sec, p_max)
            n_i = mesh.nodes[elem.node_i].id
            n_j = mesh.nodes[elem.node_j].id

            u_hoop = sigma_h / f_allow
            element_checks.append(
                ElementCheckResult(
                    element_id=elem.id,
                    segment_id=elem.segment_id,
                    node_i=n_i,
                    node_j=n_j,
                    check_name="hoop_pressure",
                    formula_ref="EN 12201 (Barlow hoop stress)",
                    stress_pa=sigma_h,
                    allowable_pa=f_allow,
                    utilization=u_hoop,
                    status=status_from_util(u_hoop),
                    sif=1.0,
                )
            )

            if p_surge_max > 0.0:
                sigma_h_surge = hoop_stress_pa(sec, p_max + p_surge_max)
                allow_surge = 1.2 * f_allow
                u_surge = sigma_h_surge / allow_surge
                element_checks.append(
                    ElementCheckResult(
                        element_id=elem.id,
                        segment_id=elem.segment_id,
                        node_i=n_i,
                        node_j=n_j,
                        check_name="hoop_surge",
                        formula_ref="EN 12201 / DVGW W 303 (Druckstoß)",
                        stress_pa=sigma_h_surge,
                        allowable_pa=allow_surge,
                        utilization=u_surge,
                        status=status_from_util(u_surge),
                        sif=1.0,
                    )
                )

            _, mb_op, t_op_m, n_op_signed = op_forces.get(elem.id, (0.0, 0.0, 0.0, 0.0))
            sigma_ax_mean = sigma_lp + (n_op_signed / sec.area_m2)
            sigma_bend = elem.sif * mb_op / sec.W_m3
            tau = t_op_m / (2.0 * sec.W_m3)
            vm_pos = math.sqrt(
                (sigma_ax_mean + sigma_bend) ** 2
                - (sigma_ax_mean + sigma_bend) * sigma_h
                + sigma_h**2
                + 3.0 * tau**2
            )
            vm_neg = math.sqrt(
                (sigma_ax_mean - sigma_bend) ** 2
                - (sigma_ax_mean - sigma_bend) * sigma_h
                + sigma_h**2
                + 3.0 * tau**2
            )
            vm_op = max(vm_pos, vm_neg)
            u_op = vm_op / f_allow

            element_checks.append(
                ElementCheckResult(
                    element_id=elem.id,
                    segment_id=elem.segment_id,
                    node_i=n_i,
                    node_j=n_j,
                    check_name="operating_pe100",
                    formula_ref="DVS 2210-1 (von Mises G+P+T)",
                    stress_pa=vm_op,
                    allowable_pa=f_allow,
                    utilization=u_op,
                    status=status_from_util(u_op),
                    sif=elem.sif,
                )
            )

        notes: list[str] = [
            f"EN 12201 / DVS 2210-1 check at T_op={t_op:.1f} °C, P={p_max / 1e5:.2f} bar.",
            f"Detected pipe class: {', '.join(sorted(sdr_detected))}.",
        ]
        if "PE100_LONGTERM" in mat_detected:
            notes.append("Material uses 50-year creep modulus (PE100_LONGTERM).")
        elif "PE100" in mat_detected:
            notes.append("Material uses short-term elastic modulus (PE100).")
        if p_surge_max > 0.0:
            notes.append(
                f"Druckstoß berücksichtigt: Δp_surge = {p_surge_max / 1e5:.2f} bar "
                f"(P_ges = {(p_max + p_surge_max) / 1e5:.2f} bar, Zulässig 1.2 · f_allow)."
            )
        if n_cycles > 0:
            notes.append(f"Lastwechsel An-/Abfahren: N = {n_cycles}.")

        buckling_checks, buck_notes = evaluate_buckling_checks(project, mesh, results, catalog)
        element_checks.extend(buckling_checks)
        notes.extend(buck_notes)
        support_checks = evaluate_support_checks(project, results)
        return assemble_report(self.code_name, project.id, element_checks, support_checks, notes)
