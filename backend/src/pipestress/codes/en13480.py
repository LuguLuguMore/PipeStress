"""EN 13480-3 metallic industrial piping stress verification checker."""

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
    max_element_end_forces,
    pressure_axial_stress_pa,
    status_from_util,
    sum_element_forces_by_id,
    thermal_shock_stress_pa,
)
from .models import CodeCheckReport, ElementCheckResult


class EN13480Checker:
    """Stress checks per EN 13480-3 §12.3 (sustained, occasional, expansion, combined)."""

    code_name = "EN13480-3"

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

        element_checks: list[ElementCheckResult] = []
        notes: list[str] = [
            f"EN 13480-3 evaluation at T_op={t_op:.1f} °C, P={p_max / 1e5:.2f} bar."
        ]
        if p_surge_max > 0.0:
            notes.append(
                f"Druckstoß berücksichtigt: Δp_surge = {p_surge_max / 1e5:.2f} bar "
                f"(P_ges = {(p_max + p_surge_max) / 1e5:.2f} bar)."
            )
        if n_cycles > 0:
            notes.append(
                f"An-/Abfahrzyklen: N = {n_cycles} → f_cyc = {f_cyc:.2f} "
                "(EN 13480-3 Tab. 12.1.3-1)."
            )
        if grad_t1_k > 0.0:
            notes.append(f"Thermoschock-Wandgradient ΔT1 = {grad_t1_k:.1f} K berücksichtigt.")

        for elem in mesh.elements:
            if elem.is_compensator:
                notes.append(
                    f"Axialkompensator '{elem.segment_id}': Druckstoß-/Pressure-Thrust "
                    "auf angrenzende Rohre und Festpunkte nachgewiesen."
                )
                continue
            sec = catalog.get_section(elem.section_id)
            mat = catalog.get_material(elem.material_id)
            f_c = mat.f_allow_at(project.ref_temperature_c)
            f_h = mat.f_allow_at(t_op)
            f_a = f_cyc * (1.25 * f_c + 0.25 * f_h)
            sif = elem.sif
            b_factor = max(1.0, 0.75 * sif)
            sigma_lp = pressure_axial_stress_pa(sec, p_max)
            sigma_lp_surge = pressure_axial_stress_pa(sec, p_surge_max)
            sigma_shock = thermal_shock_stress_pa(
                mat.E_at(t_op), mat.alpha_at(t_op), mat.poisson, grad_t1_k
            )

            n_sust, mb_sust, _ = sust_forces.get(elem.id, (0.0, 0.0, 0.0, 0.0))[:3]
            sigma_1 = sigma_lp + (n_sust / sec.area_m2) + (b_factor * mb_sust / sec.W_m3)
            u_1 = sigma_1 / f_h
            n_i = mesh.nodes[elem.node_i].id
            n_j = mesh.nodes[elem.node_j].id

            element_checks.append(
                ElementCheckResult(
                    element_id=elem.id,
                    segment_id=elem.segment_id,
                    node_i=n_i,
                    node_j=n_j,
                    check_name="sustained",
                    formula_ref="EN 13480-3 Eq. 12.3.2-1",
                    stress_pa=sigma_1,
                    allowable_pa=f_h,
                    utilization=u_1,
                    status=status_from_util(u_1),
                    sif=sif,
                )
            )

            # Occasional checks (sustained + each occasional load case + surge pressure)
            max_sigma_2 = sigma_1 + sigma_lp_surge
            has_occ = p_surge_max > 0.0
            for lc_id in occasional_ids:
                lc_res = results.load_case_results.get(lc_id)
                if lc_res is None:
                    continue
                ef = lc_res.element_forces[elem.index]
                n_occ, mb_occ, _ = max_element_end_forces(ef)
                s2 = (
                    sigma_1
                    + sigma_lp_surge
                    + (n_occ / sec.area_m2)
                    + (b_factor * mb_occ / sec.W_m3)
                )
                max_sigma_2 = max(max_sigma_2, s2)
                has_occ = True

            if has_occ:
                allow_occ = 1.2 * f_h
                u_2 = max_sigma_2 / allow_occ
                element_checks.append(
                    ElementCheckResult(
                        element_id=elem.id,
                        segment_id=elem.segment_id,
                        node_i=n_i,
                        node_j=n_j,
                        check_name="occasional",
                        formula_ref="EN 13480-3 Eq. 12.3.3-1",
                        stress_pa=max_sigma_2,
                        allowable_pa=allow_occ,
                        utilization=u_2,
                        status=status_from_util(u_2),
                        sif=sif,
                    )
                )

            # Expansion checks (thermal range with SIF)
            max_sigma_3 = 0.0
            has_th = False
            for lc_id in thermal_ids:
                lc_res = results.load_case_results.get(lc_id)
                if lc_res is None:
                    continue
                ef = lc_res.element_forces[elem.index]
                _, mb_th, t_th = max_element_end_forces(ef)
                s3 = math.hypot(sif * mb_th, t_th) / sec.W_m3
                max_sigma_3 = max(max_sigma_3, s3)
                has_th = True

            if has_th:
                max_sigma_3 += sigma_shock
                u_3 = max_sigma_3 / f_a
                element_checks.append(
                    ElementCheckResult(
                        element_id=elem.id,
                        segment_id=elem.segment_id,
                        node_i=n_i,
                        node_j=n_j,
                        check_name="expansion",
                        formula_ref="EN 13480-3 Eq. 12.3.4-1",
                        stress_pa=max_sigma_3,
                        allowable_pa=f_a,
                        utilization=u_3,
                        status=status_from_util(u_3),
                        sif=sif,
                    )
                )

                # Combined sustained + expansion (Eq. 12.3.5-1)
                sigma_4 = sigma_1 + max_sigma_3
                allow_4 = f_h + f_a
                u_4 = sigma_4 / allow_4
                element_checks.append(
                    ElementCheckResult(
                        element_id=elem.id,
                        segment_id=elem.segment_id,
                        node_i=n_i,
                        node_j=n_j,
                        check_name="combined",
                        formula_ref="EN 13480-3 Eq. 12.3.5-1",
                        stress_pa=sigma_4,
                        allowable_pa=allow_4,
                        utilization=u_4,
                        status=status_from_util(u_4),
                        sif=sif,
                    )
                )

        buckling_checks, buck_notes = evaluate_buckling_checks(project, mesh, results, catalog)
        element_checks.extend(buckling_checks)
        notes.extend(buck_notes)
        support_checks = evaluate_support_checks(project, results)
        return assemble_report(self.code_name, project.id, element_checks, support_checks, notes)
