"""code_aster job generator, CSV result parser, and Docker worker HTTP client.

Supports:
- Linear-static analysis (MECA_STATIQUE)
- Modal analysis + EC8 Type-1 response spectrum (CALC_MODES + COMB_SISM_MODAL)
- Nonlinear-static analysis (STAT_NON_LINE) for unilateral lift-off, Coulomb friction
  (DIS_CONTACT / DIS_CHOC), and buried soil springs (DIS_ECRO_CINE)
"""

from __future__ import annotations

import csv
import json
import math
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import numpy as np

from pipestress.catalog import CatalogStore
from pipestress.codes.ec8_spectrum import ec8_spectrum_freq_curve
from pipestress.meshing import FEMesh
from pipestress.model import (
    ElementEndForces,
    ElementInternalForces,
    GravityLoadCase,
    LoadCaseResult,
    ModeInfo,
    NodalDisplacement,
    PipingProject,
    PointLoadCase,
    PressureLoadCase,
    ResultSet,
    SeismicSpectrumLoadCase,
    SeismicStaticLoadCase,
    SnowLoadCase,
    StartupShutdownLoadCase,
    SupportReaction,
    ThermalLoadCase,
    WaterHammerLoadCase,
    WindLoadCase,
)

from .linear_beam import _combine_results
from .transient_loads import (
    compensator_equivalent_section,
    compute_compensator_pressure_thrust,
    compute_snow_element_load,
    compute_water_hammer_nodal_forces,
    compute_wind_element_load,
    startup_shutdown_temperatures,
)

G_STD = 9.80665


def _safe_name(raw: str) -> str:
    """Convert arbitrary ID into a valid short code_aster group/concept name."""
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", raw)
    return cleaned[:20] if cleaned else "GRP"


def _support_is_nonlinear(restraints_tuple: tuple[Any, ...], friction_mu: float) -> bool:
    return (
        any(sp.kind in ("unilateral", "gap") for sp in restraints_tuple)
        or friction_mu > 0.0
    )


def _has_nonlinear_features(project: PipingProject, enable_soil_springs: bool) -> bool:
    for sup in project.supports:
        if _support_is_nonlinear(sup.restraints.as_tuple(), sup.friction_mu):
            return True
    return bool(
        enable_soil_springs and any(s.soil_profile_id is not None for s in project.segments)
    )


@dataclass
class _ContactSupportInfo:
    group_name: str
    support_id: str
    node_index: int
    rigi_nor: float
    rigi_tan: float
    friction_mu: float
    dist_1: float
    # Local +X orientation for DIS_CHOC contact normal (pointing into the support obstacle)
    vect_x: tuple[float, float, float]
    vect_y: tuple[float, float, float]


@dataclass
class _SoilSpringInfo:
    group_name: str
    node_index: int
    k_el: float
    f_yield: float
    k_cin: float


@dataclass
class CodeAsterJobFiles:
    """Paths to generated code_aster job artifacts."""

    job_id: str
    job_dir: Path
    mesh_json_path: Path
    comm_path: Path
    export_path: Path


class CodeAsterGenerator:
    """Generates mesh.json, model.comm, and model.export for the Docker aster-worker."""

    def generate_job(
        self,
        project: PipingProject,
        mesh: FEMesh,
        catalog: CatalogStore,
        job_dir: Path,
        *,
        job_id: str | None = None,
        enable_soil_springs: bool = True,
    ) -> CodeAsterJobFiles:
        job_id = job_id or f"job_{uuid.uuid4().hex[:12]}"
        job_dir.mkdir(parents=True, exist_ok=True)

        # Group beam elements by (section_id, material_id, flex_k, stiff_mult, rho_eff, comp_idx)
        prop_groups: dict[tuple[str, str, float, float, float, int], list[int]] = {}
        for elem in mesh.elements:
            sec = catalog.get_section(elem.section_id)
            m_lin_eff = elem.mass_per_length_kg_m + (
                elem.extra_point_mass_kg / elem.length if elem.length > 1e-12 else 0.0
            )
            rho_eff = m_lin_eff / sec.area_m2
            comp_key = elem.index if elem.is_compensator else -1
            key = (
                elem.section_id,
                elem.material_id,
                round(elem.flexibility_factor, 6),
                round(elem.stiffness_multiplier, 6),
                round(rho_eff, 2),
                comp_key,
            )
            prop_groups.setdefault(key, []).append(elem.index)

        cell_groups: dict[str, list[int]] = {}
        prop_group_info: list[tuple[str, str, str, float, float, float, int]] = []
        beam_group_names: list[str] = []
        for g_idx, (
            (sec_id, mat_id, flex_k, stiff_mult, rho_eff, comp_key),
            indices,
        ) in enumerate(prop_groups.items()):
            g_name = f"EGRP_{g_idx}"
            cell_groups[g_name] = indices
            beam_group_names.append(g_name)
            prop_group_info.append((g_name, sec_id, mat_id, flex_k, stiff_mult, rho_eff, comp_key))

        # 0D POI1 elements for linear springs, nonlinear contact/friction, and buried soil springs
        poi1_elements: list[dict[str, Any]] = []
        spring_groups: list[tuple[str, list[float]]] = []
        contact_infos: list[_ContactSupportInfo] = []
        soil_infos: list[_SoilSpringInfo] = []
        fixed_node_indices: set[int] = set()

        for s_idx, sup in enumerate(mesh.supports):
            specs = sup.restraints.as_tuple()
            if any(sp.kind == "rigid" for sp in specs):
                fixed_node_indices.add(sup.node_index)

            stiffs = [
                float(sp.stiffness) if sp.kind == "spring" and sp.stiffness is not None else 0.0
                for sp in specs
            ]
            if any(k > 0.0 for k in stiffs):
                g_name = f"P_SUP_{s_idx}"
                poi_idx = len(poi1_elements)
                poi1_elements.append({"node_index": sup.node_index, "group_name": g_name})
                cell_groups[g_name] = [poi_idx]
                spring_groups.append((g_name, stiffs))

            if _support_is_nonlinear(specs, sup.friction_mu):
                # Determine contact normal axis from first unilateral/gap DOF (default -Z obstacle)
                normal_axis = (0.0, 0.0, 1.0)
                perp_axis = (1.0, 0.0, 0.0)
                dist_1 = 0.0
                for d_i, sp in enumerate(specs[:3]):
                    if sp.kind in ("unilateral", "gap"):
                        vec = [0.0, 0.0, 0.0]
                        # For unilateral '-' (prevents u < 0, allows lift-off u > 0):
                        # DIS_CHOC contact activates when local u_x <= 0 with DIST_1=0
                        # when local +X aligns with global +axis.
                        sign = 1.0 if sp.direction == "-" or sp.direction is None else -1.0
                        vec[d_i] = sign
                        normal_axis = (vec[0], vec[1], vec[2])
                        perp_axis = (0.0, 1.0, 0.0) if d_i != 1 else (1.0, 0.0, 0.0)
                        dist_1 = float(sp.gap) if sp.gap is not None else 0.0
                        break
                g_name = f"P_CNT_{s_idx}"
                poi_idx = len(poi1_elements)
                poi1_elements.append({"node_index": sup.node_index, "group_name": g_name})
                cell_groups[g_name] = [poi_idx]
                rigi_nor = 1.0e8
                rigi_tan = 1.0e7 if sup.friction_mu > 0.0 else 0.0
                contact_infos.append(
                    _ContactSupportInfo(
                        group_name=g_name,
                        support_id=sup.support_id,
                        node_index=sup.node_index,
                        rigi_nor=rigi_nor,
                        rigi_tan=rigi_tan,
                        friction_mu=sup.friction_mu,
                        dist_1=dist_1,
                        vect_x=normal_axis,
                        vect_y=perp_axis,
                    )
                )

        # Buried soil springs (DIS_ECRO_CINE) on segments referencing a soil_profile_id
        if enable_soil_springs:
            seg_soil = {
                s.id: s.soil_profile_id for s in project.segments if s.soil_profile_id is not None
            }
            if seg_soil:
                trib_data: dict[int, tuple[float, str, str]] = {}
                for elem in mesh.elements:
                    soil_id = seg_soil.get(elem.segment_id)
                    if soil_id is None:
                        continue
                    for ni in (elem.node_i, elem.node_j):
                        if ni in fixed_node_indices:
                            continue
                        prev_l = trib_data[ni][0] if ni in trib_data else 0.0
                        trib_data[ni] = (prev_l + 0.5 * elem.length, soil_id, elem.section_id)
                for idx_s, (n_idx, (l_trib, soil_id, sec_id)) in enumerate(
                    sorted(trib_data.items())
                ):
                    soil = catalog.get_soil_profile(soil_id)
                    sec = catalog.get_section(sec_id)
                    d_eff = sec.casing_outer_diameter_m or sec.outer_diameter_m
                    k_el = max(soil.subgrade_modulus_pa_m * d_eff * l_trib, 1.0e3)
                    cover_depth_m = 1.0
                    f_yield = max(
                        soil.friction_mu
                        * soil.unit_weight_n_m3
                        * cover_depth_m
                        * math.pi
                        * d_eff
                        * l_trib,
                        100.0,
                    )
                    g_name = f"P_SOIL_{idx_s}"
                    poi_idx = len(poi1_elements)
                    poi1_elements.append({"node_index": n_idx, "group_name": g_name})
                    cell_groups[g_name] = [poi_idx]
                    soil_infos.append(
                        _SoilSpringInfo(
                            group_name=g_name,
                            node_index=n_idx,
                            k_el=k_el,
                            f_yield=f_yield,
                            k_cin=1.0e-3 * k_el,
                        )
                    )

        # Node groups for supports and point loads
        node_groups: dict[str, list[int]] = {}
        support_node_groups: dict[str, str] = {}
        for s_idx, sup in enumerate(mesh.supports):
            gn = f"N_SUP_{s_idx}"
            node_groups[gn] = [sup.node_index]
            support_node_groups[sup.support_id] = gn

        point_load_groups: dict[str, str] = {}
        water_hammer_groups: dict[str, list[tuple[str, tuple[float, float, float]]]] = {}
        pressure_thrust_groups: dict[str, list[tuple[str, tuple[float, float, float]]]] = {}
        dist_load_groups: dict[str, list[tuple[str, tuple[float, float, float]]]] = {}
        for lc in project.load_cases:
            if isinstance(lc, PointLoadCase):
                for p_idx, p_load in enumerate(lc.loads):
                    key = f"{lc.id}_{p_idx}"
                    gn = f"N_PL_{_safe_name(key)}"
                    node_groups[gn] = [mesh.source_node_to_mesh_index[p_load.node_id]]
                    point_load_groups[key] = gn
            elif isinstance(lc, WaterHammerLoadCase):
                wh_forces = compute_water_hammer_nodal_forces(project, mesh, catalog, lc)
                entries: list[tuple[str, tuple[float, float, float]]] = []
                for k_idx, (n_idx, f_vec) in enumerate(sorted(wh_forces.items())):
                    gn = f"N_WH_{_safe_name(lc.id)}_{k_idx}"
                    node_groups[gn] = [n_idx]
                    entries.append((gn, (float(f_vec[0]), float(f_vec[1]), float(f_vec[2]))))
                water_hammer_groups[lc.id] = entries
            elif isinstance(lc, PressureLoadCase):
                pt_forces = compute_compensator_pressure_thrust(mesh, lc.internal_pressure_pa)
                if pt_forces:
                    entries = []
                    for k_idx, (n_idx, f_vec) in enumerate(sorted(pt_forces.items())):
                        gn = f"N_PT_{_safe_name(lc.id)}_{k_idx}"
                        node_groups[gn] = [n_idx]
                        entries.append((gn, (float(f_vec[0]), float(f_vec[1]), float(f_vec[2]))))
                    pressure_thrust_groups[lc.id] = entries
            elif isinstance(lc, (WindLoadCase, SnowLoadCase)):
                vec_buckets: dict[tuple[float, float, float], list[int]] = {}
                for elem in mesh.elements:
                    sec = catalog.get_section(elem.section_id)
                    q_vec = (
                        compute_wind_element_load(mesh, elem, sec, lc)
                        if isinstance(lc, WindLoadCase)
                        else compute_snow_element_load(mesh, elem, lc)
                    )
                    if float(np.linalg.norm(q_vec)) < 1e-6:
                        continue
                    v_key = (
                        round(float(q_vec[0]), 4),
                        round(float(q_vec[1]), 4),
                        round(float(q_vec[2]), 4),
                    )
                    vec_buckets.setdefault(v_key, []).append(elem.index)
                dl_entries: list[tuple[str, tuple[float, float, float]]] = []
                for k_idx, (v_key, el_indices) in enumerate(vec_buckets.items()):
                    gn = f"DL_{_safe_name(lc.id)}_{k_idx}"
                    cell_groups[gn] = el_indices
                    dl_entries.append((gn, v_key))
                dist_load_groups[lc.id] = dl_entries

        mesh_payload = {
            "nodes": [{"index": n.index, "coords": list(n.coords)} for n in mesh.nodes],
            "elements": [
                {"index": e.index, "node_i": e.node_i, "node_j": e.node_j} for e in mesh.elements
            ],
            "poi1_elements": poi1_elements,
            "node_groups": node_groups,
            "cell_groups": cell_groups,
        }

        mesh_json_path = job_dir / "mesh.json"
        mesh_json_path.write_text(json.dumps(mesh_payload, indent=2), encoding="utf-8")

        comm_text, export_files = self._render_comm(
            project,
            mesh,
            catalog,
            beam_group_names,
            prop_group_info,
            spring_groups,
            contact_infos,
            soil_infos,
            support_node_groups,
            point_load_groups,
            water_hammer_groups,
            pressure_thrust_groups,
            dist_load_groups,
        )
        comm_path = job_dir / "model.comm"
        comm_path.write_text(comm_text, encoding="utf-8")

        export_text = self._render_export(export_files)
        export_path = job_dir / "model.export"
        export_path.write_text(export_text, encoding="utf-8")

        return CodeAsterJobFiles(
            job_id=job_id,
            job_dir=job_dir,
            mesh_json_path=mesh_json_path,
            comm_path=comm_path,
            export_path=export_path,
        )

    def _render_comm(
        self,
        project: PipingProject,
        mesh: FEMesh,
        catalog: CatalogStore,
        beam_group_names: list[str],
        prop_group_info: list[tuple[str, str, str, float, float, float, int]],
        spring_groups: list[tuple[str, list[float]]],
        contact_infos: list[_ContactSupportInfo],
        soil_infos: list[_SoilSpringInfo],
        support_node_groups: dict[str, str],
        point_load_groups: dict[str, str],
        water_hammer_groups: dict[str, list[tuple[str, tuple[float, float, float]]]],
        pressure_thrust_groups: dict[str, list[tuple[str, tuple[float, float, float]]]],
        dist_load_groups: dict[str, list[tuple[str, tuple[float, float, float]]]],
    ) -> tuple[str, list[tuple[int, str]]]:
        export_files: list[tuple[int, str]] = []
        beam_tuple = ", ".join(f"'{g}'" for g in beam_group_names)

        lines: list[str] = [
            "DEBUT(LANG='FR')",
            "",
            "mesh = LIRE_MAILLAGE(FORMAT='MED', UNITE=20)",
            "",
            "model = AFFE_MODELE(",
            "    MAILLAGE=mesh,",
            "    AFFE=(",
            f"        _F(GROUP_MA=({beam_tuple},), PHENOMENE='MECANIQUE', MODELISATION='POU_D_T'),",
        ]
        if spring_groups:
            spring_names = ", ".join(f"'{g}'" for g, _ in spring_groups)
            lines.append(
                f"        _F(GROUP_MA=({spring_names},), PHENOMENE='MECANIQUE', "
                "MODELISATION='DIS_TR'),"
            )
        if contact_infos:
            cnt_names = ", ".join(f"'{c.group_name}'" for c in contact_infos)
            lines.append(
                f"        _F(GROUP_MA=({cnt_names},), PHENOMENE='MECANIQUE', "
                "MODELISATION='DIS_T'),"
            )
        if soil_infos:
            soil_names = ", ".join(f"'{s.group_name}'" for s in soil_infos)
            lines.append(
                f"        _F(GROUP_MA=({soil_names},), PHENOMENE='MECANIQUE', "
                "MODELISATION='DIS_T'),"
            )
        lines.extend(["    ),", ")", ""])

        # Element properties (CARA_ELEM)
        lines.append("elem_props = AFFE_CARA_ELEM(")
        lines.append("    MODELE=model,")
        lines.append("    POUTRE=(")
        for g_name, sec_id, mat_id, flex_k, _, _, comp_key in prop_group_info:
            sec = catalog.get_section(sec_id)
            mat = catalog.get_material(mat_id)
            if comp_key >= 0:
                comp_el = mesh.elements[comp_key]
                e_ref = mat.E_at(project.ref_temperature_c)
                a_eq, iy_eq, iz_eq, j_eq = compensator_equivalent_section(comp_el, e_ref)
                lines.append(
                    f"        _F(GROUP_MA='{g_name}', SECTION='GENERALE', "
                    f"CARA=('A', 'IY', 'IZ', 'JX', 'AY', 'AZ'), "
                    f"VALE=({a_eq:.8e}, {iy_eq:.8e}, {iz_eq:.8e}, "
                    f"{j_eq:.8e}, 1.00000000e+00, 1.00000000e+00)),"
                )
            elif sec.profile_shape != "pipe" or abs(flex_k - 1.0) > 1e-6:
                iy_eff = sec.Iy_m4 / flex_k
                iz_eff = sec.Iz_m4 / flex_k
                # code_aster SECTION='GENERALE' expects AY = AZ = A/As = 1/kappa
                ay_coeff = 1.0 / sec.shear_factor(mat.poisson)
                lines.append(
                    f"        _F(GROUP_MA='{g_name}', SECTION='GENERALE', "
                    f"CARA=('A', 'IY', 'IZ', 'JX', 'AY', 'AZ'), "
                    f"VALE=({sec.area_m2:.8e}, {iy_eff:.8e}, {iz_eff:.8e}, "
                    f"{sec.J_m4:.8e}, {ay_coeff:.8e}, {ay_coeff:.8e})),"
                )
            else:
                lines.append(
                    f"        _F(GROUP_MA='{g_name}', SECTION='CERCLE', "
                    f"CARA=('R', 'EP'), VALE=({sec.outer_radius_m:.8e}, "
                    f"{sec.wall_thickness_m:.8e})),"
                )
        lines.append("    ),")

        if spring_groups or contact_infos or soil_infos:
            lines.append("    DISCRET=(")
            for g_name, stiffs in spring_groups:
                vals_str = ", ".join(f"{k:.8e}" for k in stiffs)
                lines.append(
                    f"        _F(GROUP_MA='{g_name}', CARA='K_TR_D_N', VALE=({vals_str})),"
                )
            for c in contact_infos:
                lines.append(
                    f"        _F(GROUP_MA='{c.group_name}', CARA='K_T_D_N', "
                    f"VALE=({c.rigi_nor:.8e}, {c.rigi_tan:.8e}, {c.rigi_tan:.8e})),"
                )
            for s in soil_infos:
                lines.append(
                    f"        _F(GROUP_MA='{s.group_name}', CARA='K_T_D_N', REPERE='LOCAL', "
                    f"VALE=({s.k_el:.8e}, {s.k_el:.8e}, {s.k_el:.8e})),"
                )
            lines.append("    ),")

        if contact_infos or soil_infos:
            lines.append("    ORIENTATION=(")
            for c in contact_infos:
                vx, vy, vz = c.vect_x
                yx, yy, yz = c.vect_y
                lines.append(
                    f"        _F(GROUP_MA='{c.group_name}', CARA='VECT_X_Y', "
                    f"VALE=({vx:.6f}, {vy:.6f}, {vz:.6f}, {yx:.6f}, {yy:.6f}, {yz:.6f})),"
                )
            for s in soil_infos:
                lines.append(
                    f"        _F(GROUP_MA='{s.group_name}', CARA='VECT_X_Y', "
                    "VALE=(1.0, 0.0, 0.0, 0.0, 1.0, 0.0)),"
                )
            lines.append("    ),")
        lines.extend([")", ""])

        # Material definitions (ELAS_FO on beams with effective density for fluid + insulation)
        mat_concepts: dict[tuple[str, float, float, bool], str] = {}
        mat_idx = 0
        for _, _, mat_id, _, stiff_mult, rho_eff, comp_key in prop_group_info:
            is_comp = comp_key >= 0
            key = (mat_id, stiff_mult, rho_eff, is_comp)
            if key in mat_concepts:
                continue
            mat = catalog.get_material(mat_id)
            concept = f"MAT_{mat_idx}"
            e_fn = f"E_FN_{mat_idx}"
            a_fn = f"A_FN_{mat_idx}"
            nu_fn = f"NU_FN_{mat_idx}"
            rho_fn = f"RHO_FN_{mat_idx}"
            mat_idx += 1
            mat_concepts[key] = concept

            if is_comp:
                e_ref = mat.E_at(project.ref_temperature_c) * stiff_mult
                e_pts = (
                    f"{project.ref_temperature_c - 100:.4f}, {e_ref:.8e}, "
                    f"{project.ref_temperature_c + 400:.4f}, {e_ref:.8e}"
                )
                a_pts = (
                    f"{project.ref_temperature_c - 100:.4f}, 0.0, "
                    f"{project.ref_temperature_c + 400:.4f}, 0.0"
                )
            else:
                e_pts = ", ".join(
                    f"{t:.4f}, {e * stiff_mult:.8e}"
                    for t, e in sorted(mat.e_curve, key=lambda p: p[0])
                )
                a_pts = ", ".join(
                    f"{t:.4f}, {a:.8e}" for t, a in sorted(mat.alpha_curve, key=lambda p: p[0])
                )
            lines.append(
                f"{e_fn} = DEFI_FONCTION(NOM_PARA='TEMP', VALE=({e_pts}), "
                "PROL_DROITE='CONSTANT', PROL_GAUCHE='CONSTANT')"
            )
            lines.append(
                f"{a_fn} = DEFI_FONCTION(NOM_PARA='TEMP', VALE=({a_pts}), "
                "PROL_DROITE='CONSTANT', PROL_GAUCHE='CONSTANT')"
            )
            lines.append(f"{nu_fn} = DEFI_CONSTANTE(VALE={mat.poisson:.6f})")
            lines.append(f"{rho_fn} = DEFI_CONSTANTE(VALE={rho_eff:.6f})")
            lines.append(
                f"{concept} = DEFI_MATERIAU(ELAS_FO=_F(E={e_fn}, NU={nu_fn}, "
                f"RHO={rho_fn}, ALPHA={a_fn}, TEMP_DEF_ALPHA={project.ref_temperature_c:.6f}))"
            )

        # Contact/friction materials (DIS_CONTACT)
        cnt_mat_map: dict[str, str] = {}
        for c_idx, c in enumerate(contact_infos):
            cm_name = f"MCNT_{c_idx}"
            cnt_mat_map[c.group_name] = cm_name
            lines.append(
                f"{cm_name} = DEFI_MATERIAU(DIS_CONTACT=_F("
                f"RIGI_NOR={c.rigi_nor:.8e}, RIGI_TAN={c.rigi_tan:.8e}, "
                f"COULOMB={c.friction_mu:.6f}, DIST_1={c.dist_1:.8e}))"
            )

        # Soil spring materials (DIS_ECRO_CINE)
        soil_mat_map: dict[str, str] = {}
        for s_idx, s in enumerate(soil_infos):
            sm_name = f"MSOIL_{s_idx}"
            soil_mat_map[s.group_name] = sm_name
            lines.append(
                f"{sm_name} = DEFI_MATERIAU(DIS_ECRO_CINE=_F("
                f"LIMY_DX={s.f_yield:.8e}, LIMY_DY={s.f_yield:.8e}, LIMY_DZ={s.f_yield:.8e}, "
                f"KCIN_DX={s.k_cin:.8e}, KCIN_DY={s.k_cin:.8e}, KCIN_DZ={s.k_cin:.8e}))"
            )
        lines.append("")

        # Rigid boundary conditions (DDL_IMPO) — skip unilateral/gap DOFs handled by DIS_CHOC
        ddl_entries: list[str] = []
        dof_names = ("DX", "DY", "DZ", "DRX", "DRY", "DRZ")
        for sup in mesh.supports:
            gn = support_node_groups[sup.support_id]
            specs = sup.restraints.as_tuple()
            fixed = [f"{dof_names[i]}=0.0" for i, sp in enumerate(specs) if sp.kind == "rigid"]
            if fixed:
                ddl_entries.append(f"        _F(GROUP_NO='{gn}', {', '.join(fixed)}),")

        lines.append("bc_fix = AFFE_CHAR_MECA(")
        lines.append("    MODELE=model,")
        lines.append("    DDL_IMPO=(")
        lines.extend(ddl_entries)
        lines.extend(["    ),", ")", ""])

        # Helper for material assignment including discrete contact/soil groups
        def _append_chmat(lc_idx: int, t_op: float, t_ref: float, include_nl: bool) -> None:
            if include_nl and abs(t_op - t_ref) > 1e-6:
                # Ramp temperature from t_ref (t=0) to t_op (t=1) for STAT_NON_LINE
                lines.append(
                    f"t0_{lc_idx} = CREA_CHAMP(TYPE_CHAM='NOEU_TEMP_R', OPERATION='AFFE', "
                    f"MAILLAGE=mesh, AFFE=_F(TOUT='OUI', NOM_CMP='TEMP', VALE={t_ref:.6f}))"
                )
                lines.append(
                    f"t1_{lc_idx} = CREA_CHAMP(TYPE_CHAM='NOEU_TEMP_R', OPERATION='AFFE', "
                    f"MAILLAGE=mesh, AFFE=_F(TOUT='OUI', NOM_CMP='TEMP', VALE={t_op:.6f}))"
                )
                lines.append(
                    f"evth_{lc_idx} = CREA_RESU(OPERATION='AFFE', TYPE_RESU='EVOL_THER', "
                    f"AFFE=(_F(NOM_CHAM='TEMP', CHAM_GD=t0_{lc_idx}, INST=0.0), "
                    f"_F(NOM_CHAM='TEMP', CHAM_GD=t1_{lc_idx}, INST=1.0)))"
                )
                varc_line = (
                    f"    AFFE_VARC=_F(GROUP_MA=({beam_tuple},), NOM_VARC='TEMP', "
                    f"EVOL=evth_{lc_idx}, VALE_REF={t_ref:.6f}),"
                )
            else:
                lines.append(
                    f"temp_{lc_idx} = CREA_CHAMP(TYPE_CHAM='NOEU_TEMP_R', OPERATION='AFFE', "
                    f"MAILLAGE=mesh, AFFE=_F(TOUT='OUI', NOM_CMP='TEMP', VALE={t_op:.6f}))"
                )
                varc_line = (
                    f"    AFFE_VARC=_F(GROUP_MA=({beam_tuple},), NOM_VARC='TEMP', "
                    f"CHAM_GD=temp_{lc_idx}, VALE_REF={t_ref:.6f}),"
                )
            lines.append(f"chmat_{lc_idx} = AFFE_MATERIAU(")
            lines.append("    MAILLAGE=mesh,")
            lines.append("    MODELE=model,")
            lines.append("    AFFE=(")
            for g_name, _, mat_id, _, stiff_mult, rho_eff, comp_key in prop_group_info:
                concept = mat_concepts[(mat_id, stiff_mult, rho_eff, comp_key >= 0)]
                lines.append(f"        _F(GROUP_MA='{g_name}', MATER={concept}),")
            if include_nl:
                for c in contact_infos:
                    lines.append(
                        f"        _F(GROUP_MA='{c.group_name}', "
                        f"MATER={cnt_mat_map[c.group_name]}),"
                    )
                for s in soil_infos:
                    lines.append(
                        f"        _F(GROUP_MA='{s.group_name}', "
                        f"MATER={soil_mat_map[s.group_name]}),"
                    )
            lines.append("    ),")
            lines.append(varc_line)
            lines.append(")")

        use_nl = bool(contact_infos or soil_infos)
        if use_nl:
            lines.append("ramp = DEFI_FONCTION(NOM_PARA='INST', VALE=(0.0, 0.0, 1.0, 1.0))")
            lines.append(
                "l_reel = DEFI_LIST_REEL(DEBUT=0.0, INTERVALLE=_F(JUSQU_A=1.0, NOMBRE=5))"
            )
            lines.append(
                "l_inst = DEFI_LIST_INST(DEFI_LIST=_F(LIST_INST=l_reel), "
                "ECHEC=_F(ACTION='DECOUPE', SUBD_METHODE='AUTO'))"
            )
            lines.append("")

        unit_counter = 31
        for lc_idx, lc in enumerate(project.load_cases):
            lc_tag = _safe_name(lc.id)
            t_ref = project.ref_temperature_c
            t_op = project.ref_temperature_c

            if isinstance(lc, SeismicSpectrumLoadCase):
                _append_chmat(lc_idx, t_ref, t_ref, include_nl=False)
                # Assemble K and M matrices, extract modes, run COMB_SISM_MODAL
                lines.append(
                    f"ASSEMBLAGE(MODELE=model, CHAM_MATER=chmat_{lc_idx}, CARA_ELEM=elem_props, "
                    f"CHARGE=bc_fix, NUME_DDL=CO('nddl_{lc_idx}'), "
                    "MATR_ASSE=("
                    f"_F(MATRICE=CO('KMAT_{lc_idx}'), OPTION='RIGI_MECA'), "
                    f"_F(MATRICE=CO('MMAT_{lc_idx}'), OPTION='MASS_MECA'),))"
                )
                lines.append(
                    f"modes_{lc_idx} = CALC_MODES("
                    f"MATR_RIGI=KMAT_{lc_idx}, MATR_MASS=MMAT_{lc_idx}, "
                    f"OPTION='PLUS_PETITE', CALC_FREQ=_F(NMAX_FREQ={lc.n_modes}))"
                )
                lines.append(
                    f"modes_{lc_idx} = NORM_MODE(reuse=modes_{lc_idx}, MODE=modes_{lc_idx}, "
                    "NORME='MASS_GENE')"
                )
                lines.append(
                    f"modes_{lc_idx} = CALC_CHAMP(reuse=modes_{lc_idx}, RESULTAT=modes_{lc_idx}, "
                    f"MODELE=model, CHAM_MATER=chmat_{lc_idx}, CARA_ELEM=elem_props, "
                    "CONTRAINTE='EFGE_ELNO', FORCE='REAC_NODA')"
                )

                # Modal parameters CSV export
                u_modes = unit_counter
                unit_counter += 1
                f_modes = f"modes_{lc_tag}.csv"
                export_files.append((u_modes, f_modes))
                lines.append(
                    f"tab_m_{lc_idx} = RECU_TABLE(CO=modes_{lc_idx}, "
                    "NOM_PARA=('FREQ', 'MASS_EFFE_DX', 'MASS_EFFE_DY', 'MASS_EFFE_DZ'))"
                )
                lines.append(f"IMPR_TABLE(TABLE=tab_m_{lc_idx}, UNITE={u_modes}, SEPARATEUR=',')")

                # EC8 Type-1 response spectrum curve
                pts = ec8_spectrum_freq_curve(
                    a_g_mps2=lc.a_g_mps2,
                    soil_class=lc.soil_class,
                    damping_ratio=lc.damping_ratio,
                    behavior_q=lc.behavior_q,
                )
                pts_str = ", ".join(f"{f:.6f}, {a:.6f}" for f, a in pts)
                lines.append(
                    f"spec_f_{lc_idx} = DEFI_FONCTION(NOM_PARA='FREQ', VALE=({pts_str}), "
                    "PROL_DROITE='CONSTANT', PROL_GAUCHE='CONSTANT')"
                )
                lines.append(
                    f"spec_n_{lc_idx} = DEFI_NAPPE(NOM_PARA='AMOR', "
                    f"PARA=({lc.damping_ratio:.6f},), FONCTION=(spec_f_{lc_idx},))"
                )

                spectre_entries: list[str] = []
                for ax_name, scale in zip(("X", "Y", "Z"), lc.directions, strict=True):
                    if scale > 0.0:
                        spectre_entries.append(
                            f"_F(LIST_AXE=('{ax_name}',), SPEC_OSCI=spec_n_{lc_idx}, "
                            f"ECHELLE={scale:.6f}, NATURE='ACCE')"
                        )
                lines.append(
                    f"res_{lc_idx} = COMB_SISM_MODAL(MODE_MECA=modes_{lc_idx}, "
                    f"AMOR_REDUIT={lc.damping_ratio:.6f}, TYPE_ANALYSE='MONO_APPUI', "
                    f"SPECTRE=({', '.join(spectre_entries)},), "
                    f"COMB_MODE=_F(TYPE='{lc.combination_rule}'), "
                    "COMB_DIRECTION='QUAD', "
                    "OPTION=('DEPL', 'EFGE_ELNO', 'REAC_NODA'), "
                    "TYPE_RESU=_F(TYPE='VALE_TOTA'))"
                )

                u_depl, u_efge, u_reac = unit_counter, unit_counter + 1, unit_counter + 2
                unit_counter += 3
                export_files.extend(
                    [
                        (u_depl, f"depl_{lc_tag}.csv"),
                        (u_efge, f"efge_{lc_tag}.csv"),
                        (u_reac, f"reac_{lc_tag}.csv"),
                    ]
                )
                lines.append(
                    f"tab_d_{lc_idx} = CREA_TABLE(RESU=_F(RESULTAT=res_{lc_idx}, "
                    "NOM_CHAM='DEPL', TOUT='OUI', NOM_CMP=('DX','DY','DZ','DRX','DRY','DRZ'), "
                    "TOUT_ORDRE='OUI'))"
                )
                lines.append(f"IMPR_TABLE(TABLE=tab_d_{lc_idx}, UNITE={u_depl}, SEPARATEUR=',')")
                lines.append(
                    f"tab_e_{lc_idx} = CREA_TABLE(RESU=_F(RESULTAT=res_{lc_idx}, "
                    "NOM_CHAM='EFGE_ELNO', TOUT='OUI', NOM_CMP=('N','VY','VZ','MT','MFY','MFZ'), "
                    "TOUT_ORDRE='OUI'))"
                )
                lines.append(f"IMPR_TABLE(TABLE=tab_e_{lc_idx}, UNITE={u_efge}, SEPARATEUR=',')")
                lines.append(
                    f"tab_r_{lc_idx} = CREA_TABLE(RESU=_F(RESULTAT=res_{lc_idx}, "
                    "NOM_CHAM='REAC_NODA', TOUT='OUI', NOM_CMP=('DX','DY','DZ','DRX','DRY','DRZ'), "
                    "TOUT_ORDRE='OUI'))"
                )
                lines.append(f"IMPR_TABLE(TABLE=tab_r_{lc_idx}, UNITE={u_reac}, SEPARATEUR=',')")
                lines.append("")
                continue

            if isinstance(lc, ThermalLoadCase):
                t_op = lc.operating_temperature_c
                if lc.ref_temperature_c is not None:
                    t_ref = lc.ref_temperature_c
            elif isinstance(lc, StartupShutdownLoadCase):
                t_ref, t_op = startup_shutdown_temperatures(lc)

            has_thermal = abs(t_op - t_ref) > 1e-6
            if isinstance(lc, GravityLoadCase):
                has_mech = abs(lc.scale) > 1e-12
            elif isinstance(lc, SeismicStaticLoadCase):
                has_mech = math.sqrt(sum(a * a for a in lc.accel_g)) > 1e-12
            elif isinstance(lc, PointLoadCase):
                has_mech = any(
                    math.hypot(*p.force) > 1e-12 or math.hypot(*p.moment) > 1e-12
                    for p in lc.loads
                )
            elif isinstance(lc, WaterHammerLoadCase):
                has_mech = bool(water_hammer_groups.get(lc.id))
            elif isinstance(lc, PressureLoadCase):
                has_mech = bool(pressure_thrust_groups.get(lc.id))
            elif isinstance(lc, (WindLoadCase, SnowLoadCase)):
                has_mech = bool(dist_load_groups.get(lc.id))
            else:
                has_mech = False
            lc_uses_nl = use_nl and (has_mech or has_thermal)

            _append_chmat(lc_idx, t_op, t_ref, include_nl=lc_uses_nl)

            excit_entries = ["_F(CHARGE=bc_fix)"]
            if isinstance(lc, GravityLoadCase):
                gx, gy, gz = (c * lc.scale for c in project.gravity)
                g_mag = math.sqrt(gx * gx + gy * gy + gz * gz)
                dir_v = (gx / g_mag, gy / g_mag, gz / g_mag) if g_mag > 1e-12 else (0.0, 0.0, -1.0)
                lines.append(
                    f"load_{lc_idx} = AFFE_CHAR_MECA(MODELE=model, "
                    f"PESANTEUR=_F(GRAVITE={g_mag:.8e}, "
                    f"DIRECTION=({dir_v[0]:.6f}, {dir_v[1]:.6f}, {dir_v[2]:.6f})))"
                )
                excit_entries.append(
                    f"_F(CHARGE=load_{lc_idx}, FONC_MULT=ramp)"
                    if lc_uses_nl
                    else f"_F(CHARGE=load_{lc_idx})"
                )
            elif isinstance(lc, SeismicStaticLoadCase):
                ax, ay, az = (a * G_STD for a in lc.accel_g)
                a_mag = math.sqrt(ax * ax + ay * ay + az * az)
                if a_mag > 1e-12:
                    dir_v = (ax / a_mag, ay / a_mag, az / a_mag)
                    lines.append(
                        f"load_{lc_idx} = AFFE_CHAR_MECA(MODELE=model, "
                        f"PESANTEUR=_F(GRAVITE={a_mag:.8e}, "
                        f"DIRECTION=({dir_v[0]:.6f}, {dir_v[1]:.6f}, {dir_v[2]:.6f})))"
                    )
                    excit_entries.append(
                        f"_F(CHARGE=load_{lc_idx}, FONC_MULT=ramp)"
                        if lc_uses_nl
                        else f"_F(CHARGE=load_{lc_idx})"
                    )
            elif isinstance(lc, PointLoadCase) and lc.loads:
                lines.append(f"load_{lc_idx} = AFFE_CHAR_MECA(")
                lines.append("    MODELE=model,")
                lines.append("    FORCE_NODALE=(")
                for p_idx, p_load in enumerate(lc.loads):
                    gn = point_load_groups[f"{lc.id}_{p_idx}"]
                    fx, fy, fz = p_load.force
                    mx, my, mz = p_load.moment
                    lines.append(
                        f"        _F(GROUP_NO='{gn}', FX={fx:.8e}, FY={fy:.8e}, FZ={fz:.8e}, "
                        f"MX={mx:.8e}, MY={my:.8e}, MZ={mz:.8e}),"
                    )
                lines.append("    ),")
                lines.append(")")
                excit_entries.append(
                    f"_F(CHARGE=load_{lc_idx}, FONC_MULT=ramp)"
                    if lc_uses_nl
                    else f"_F(CHARGE=load_{lc_idx})"
                )
            elif isinstance(lc, WaterHammerLoadCase):
                wh_entries = water_hammer_groups.get(lc.id, [])
                if wh_entries:
                    lines.append(f"load_{lc_idx} = AFFE_CHAR_MECA(")
                    lines.append("    MODELE=model,")
                    lines.append("    FORCE_NODALE=(")
                    for gn, (fx, fy, fz) in wh_entries:
                        lines.append(
                            f"        _F(GROUP_NO='{gn}', FX={fx:.8e}, FY={fy:.8e}, FZ={fz:.8e}),"
                        )
                    lines.append("    ),")
                    lines.append(")")
                    excit_entries.append(
                        f"_F(CHARGE=load_{lc_idx}, FONC_MULT=ramp)"
                        if lc_uses_nl
                        else f"_F(CHARGE=load_{lc_idx})"
                    )
            elif isinstance(lc, PressureLoadCase):
                pt_entries = pressure_thrust_groups.get(lc.id, [])
                if pt_entries:
                    lines.append(f"load_{lc_idx} = AFFE_CHAR_MECA(")
                    lines.append("    MODELE=model,")
                    lines.append("    FORCE_NODALE=(")
                    for gn, (fx, fy, fz) in pt_entries:
                        lines.append(
                            f"        _F(GROUP_NO='{gn}', FX={fx:.8e}, FY={fy:.8e}, FZ={fz:.8e}),"
                        )
                    lines.append("    ),")
                    lines.append(")")
                    excit_entries.append(
                        f"_F(CHARGE=load_{lc_idx}, FONC_MULT=ramp)"
                        if lc_uses_nl
                        else f"_F(CHARGE=load_{lc_idx})"
                    )
            elif isinstance(lc, (WindLoadCase, SnowLoadCase)):
                dl_entries = dist_load_groups.get(lc.id, [])
                if dl_entries:
                    lines.append(f"load_{lc_idx} = AFFE_CHAR_MECA(")
                    lines.append("    MODELE=model,")
                    lines.append("    FORCE_POUTRE=(")
                    for gn, (fx, fy, fz) in dl_entries:
                        lines.append(
                            f"        _F(GROUP_MA='{gn}', FX={fx:.8e}, FY={fy:.8e}, FZ={fz:.8e}),"
                        )
                    lines.append("    ),")
                    lines.append(")")
                    excit_entries.append(
                        f"_F(CHARGE=load_{lc_idx}, FONC_MULT=ramp)"
                        if lc_uses_nl
                        else f"_F(CHARGE=load_{lc_idx})"
                    )

            if lc_uses_nl:
                comp_entries = [
                    f"_F(GROUP_MA=({beam_tuple},), RELATION='ELAS')",
                ]
                if contact_infos:
                    cnt_tuple = ", ".join(f"'{c.group_name}'" for c in contact_infos)
                    comp_entries.append(f"_F(GROUP_MA=({cnt_tuple},), RELATION='DIS_CHOC')")
                if soil_infos:
                    soil_tuple = ", ".join(f"'{s.group_name}'" for s in soil_infos)
                    comp_entries.append(f"_F(GROUP_MA=({soil_tuple},), RELATION='DIS_ECRO_CINE')")
                if spring_groups:
                    sp_tuple = ", ".join(f"'{g}'" for g, _ in spring_groups)
                    comp_entries.append(f"_F(GROUP_MA=({sp_tuple},), RELATION='ELAS')")

                lines.append(
                    f"res_{lc_idx} = STAT_NON_LINE("
                    f"MODELE=model, CHAM_MATER=chmat_{lc_idx}, CARA_ELEM=elem_props, "
                    f"EXCIT=({', '.join(excit_entries)},), "
                    f"COMPORTEMENT=({', '.join(comp_entries)},), "
                    "INCREMENT=_F(LIST_INST=l_inst), "
                    "NEWTON=_F(MATRICE='TANGENTE', REAC_ITER=1), "
                    "CONVERGENCE=_F(ITER_GLOB_MAXI=40))"
                )
            else:
                lines.append(
                    f"res_{lc_idx} = MECA_STATIQUE(MODELE=model, CHAM_MATER=chmat_{lc_idx}, "
                    f"CARA_ELEM=elem_props, EXCIT=({', '.join(excit_entries)},))"
                )

            lines.append(
                f"res_{lc_idx} = CALC_CHAMP(reuse=res_{lc_idx}, RESULTAT=res_{lc_idx}, "
                "CONTRAINTE='EFGE_ELNO', FORCE='REAC_NODA')"
            )

            u_depl, u_efge, u_reac = unit_counter, unit_counter + 1, unit_counter + 2
            unit_counter += 3
            export_files.extend(
                [
                    (u_depl, f"depl_{lc_tag}.csv"),
                    (u_efge, f"efge_{lc_tag}.csv"),
                    (u_reac, f"reac_{lc_tag}.csv"),
                ]
            )

            lines.append(
                f"tab_d_{lc_idx} = CREA_TABLE(RESU=_F(RESULTAT=res_{lc_idx}, "
                "NOM_CHAM='DEPL', TOUT='OUI', NOM_CMP=('DX','DY','DZ','DRX','DRY','DRZ'), "
                "TOUT_ORDRE='OUI'))"
            )
            lines.append(f"IMPR_TABLE(TABLE=tab_d_{lc_idx}, UNITE={u_depl}, SEPARATEUR=',')")

            lines.append(
                f"tab_e_{lc_idx} = CREA_TABLE(RESU=_F(RESULTAT=res_{lc_idx}, "
                "NOM_CHAM='EFGE_ELNO', TOUT='OUI', NOM_CMP=('N','VY','VZ','MT','MFY','MFZ'), "
                "TOUT_ORDRE='OUI'))"
            )
            lines.append(f"IMPR_TABLE(TABLE=tab_e_{lc_idx}, UNITE={u_efge}, SEPARATEUR=',')")

            lines.append(
                f"tab_r_{lc_idx} = CREA_TABLE(RESU=_F(RESULTAT=res_{lc_idx}, "
                "NOM_CHAM='REAC_NODA', TOUT='OUI', NOM_CMP=('DX','DY','DZ','DRX','DRY','DRZ'), "
                "TOUT_ORDRE='OUI'))"
            )
            lines.append(f"IMPR_TABLE(TABLE=tab_r_{lc_idx}, UNITE={u_reac}, SEPARATEUR=',')")
            lines.append("")

        lines.append("FIN()")
        lines.append("")
        return "\n".join(lines), export_files

    def _render_export(self, export_files: list[tuple[int, str]]) -> str:
        lines = [
            "P actions make_etude",
            "P debug nodebug",
            "P memjob 1048576",
            "P memory_limit 1024.0",
            "P mode interactif",
            "P ncpus 1",
            "P time_limit 300",
            "F comm model.comm D 1",
            "F mmed model.med D 20",
            "F mess model.mess R 6",
        ]
        for unit, filename in export_files:
            lines.append(f"F libr {filename} R {unit}")
        lines.append("")
        return "\n".join(lines)


def _read_aster_csv(path: Path) -> list[dict[str, str]]:
    """Read a CSV table emitted by code_aster IMPR_TABLE (skipping '#' comment lines)."""
    raw_lines = [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not raw_lines:
        return []
    reader = csv.DictReader(raw_lines)
    rows: list[dict[str, str]] = []
    for row in reader:
        cleaned = {k.strip(): (v.strip() if v is not None else "") for k, v in row.items() if k}
        rows.append(cleaned)
    return rows


def _filter_final_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Keep COMB_SISM_MODAL 'TOTA' rows or the final NUME_ORDRE step from STAT_NON_LINE."""
    if not rows:
        return []
    if "NOM_CAS" in rows[0]:
        tota = [r for r in rows if r.get("NOM_CAS", "").startswith("TOTA")]
        if tota:
            return tota
    if "NUME_ORDRE" in rows[0]:
        orders = [int(r["NUME_ORDRE"]) for r in rows if r.get("NUME_ORDRE", "").isdigit()]
        if orders:
            max_ord = str(max(orders))
            return [r for r in rows if r.get("NUME_ORDRE") == max_ord]
    return rows


def _node_label_to_id(label: str, mesh: FEMesh) -> str:
    """Resolve code_aster node name (e.g. 'N1' or '1') to mesh node ID."""
    if label in mesh.node_index_by_id:
        return label
    stripped = label.lstrip("Nn")
    if stripped.isdigit():
        idx = int(stripped) - 1
        if 0 <= idx < len(mesh.nodes):
            return mesh.nodes[idx].id
    return label


def _safe_float(val: str | None) -> float:
    if val is None or val == "" or val == "-":
        return 0.0
    try:
        return float(val)
    except ValueError:
        return 0.0


class CodeAsterResultParser:
    """Parses IMPR_TABLE CSV exports back into a canonical ResultSet."""

    def parse_results(
        self,
        job_dir: Path,
        project: PipingProject,
        mesh: FEMesh,
        *,
        nonlinear_used: bool = False,
    ) -> ResultSet:
        lc_results: dict[str, LoadCaseResult] = {}
        modal_results: list[ModeInfo] = []

        for lc in project.load_cases:
            lc_tag = _safe_name(lc.id)
            depl_path = job_dir / f"depl_{lc_tag}.csv"
            efge_path = job_dir / f"efge_{lc_tag}.csv"
            reac_path = job_dir / f"reac_{lc_tag}.csv"
            modes_path = job_dir / f"modes_{lc_tag}.csv"

            if modes_path.is_file() and not modal_results:
                mode_rows = _read_aster_csv(modes_path)
                # Compute total active mass sum for normalization if values are in kg
                m_x = [_safe_float(r.get("MASS_EFFE_DX")) for r in mode_rows]
                m_y = [_safe_float(r.get("MASS_EFFE_DY")) for r in mode_rows]
                m_z = [_safe_float(r.get("MASS_EFFE_DZ")) for r in mode_rows]
                sum_x = sum(m_x) or 1.0
                sum_y = sum(m_y) or 1.0
                sum_z = sum(m_z) or 1.0
                for idx_m, row in enumerate(mode_rows, start=1):
                    freq = _safe_float(row.get("FREQ"))
                    if freq <= 0.0:
                        continue
                    modal_results.append(
                        ModeInfo(
                            mode_number=idx_m,
                            frequency_hz=freq,
                            period_s=1.0 / freq,
                            mass_eff_x_pct=100.0 * m_x[idx_m - 1] / sum_x,
                            mass_eff_y_pct=100.0 * m_y[idx_m - 1] / sum_y,
                            mass_eff_z_pct=100.0 * m_z[idx_m - 1] / sum_z,
                        )
                    )

            displacements: dict[str, NodalDisplacement] = {}
            max_disp = 0.0
            if depl_path.is_file():
                for row in _filter_final_rows(_read_aster_csv(depl_path)):
                    nid = _node_label_to_id(row.get("NOEUD", ""), mesh)
                    dx = _safe_float(row.get("DX"))
                    dy = _safe_float(row.get("DY"))
                    dz = _safe_float(row.get("DZ"))
                    drx = _safe_float(row.get("DRX"))
                    dry = _safe_float(row.get("DRY"))
                    drz = _safe_float(row.get("DRZ"))
                    displacements[nid] = NodalDisplacement(
                        ux=dx, uy=dy, uz=dz, rx=drx, ry=dry, rz=drz
                    )
                    max_disp = max(max_disp, float(np.linalg.norm([dx, dy, dz])))

            # Parse reactions keyed by resolved node_id
            reac_by_node: dict[str, tuple[float, float, float, float, float, float]] = {}
            if reac_path.is_file():
                for row in _filter_final_rows(_read_aster_csv(reac_path)):
                    nid = _node_label_to_id(row.get("NOEUD", ""), mesh)
                    reac_by_node[nid] = (
                        _safe_float(row.get("DX")),
                        _safe_float(row.get("DY")),
                        _safe_float(row.get("DZ")),
                        _safe_float(row.get("DRX")),
                        _safe_float(row.get("DRY")),
                        _safe_float(row.get("DRZ")),
                    )

            support_reactions: dict[str, SupportReaction] = {}
            for sup in mesh.supports:
                fx, fy, fz, mx, my, mz = reac_by_node.get(
                    sup.node_id, (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
                )
                support_reactions[sup.support_id] = SupportReaction(
                    support_id=sup.support_id,
                    node_id=sup.node_id,
                    fx=fx,
                    fy=fy,
                    fz=fz,
                    mx=mx,
                    my=my,
                    mz=mz,
                )

            # Parse EFGE_ELNO element end forces grouped by element/maille
            efge_grouped: dict[str, list[ElementEndForces]] = {}
            if efge_path.is_file():
                for row in _filter_final_rows(_read_aster_csv(efge_path)):
                    m_label = row.get("MAILLE", "")
                    end_f = ElementEndForces(
                        N=_safe_float(row.get("N")),
                        Vy=_safe_float(row.get("VY")),
                        Vz=_safe_float(row.get("VZ")),
                        T=_safe_float(row.get("MT")),
                        My=_safe_float(row.get("MFY")),
                        Mz=_safe_float(row.get("MFZ")),
                    )
                    efge_grouped.setdefault(m_label, []).append(end_f)

            element_forces: list[ElementInternalForces] = []
            for elem in mesh.elements:
                m_key = f"M{elem.index + 1}"
                pair = efge_grouped.get(m_key) or efge_grouped.get(elem.id)
                if pair and len(pair) >= 2:
                    end_i, end_j = pair[0], pair[1]
                elif pair and len(pair) == 1:
                    end_i = end_j = pair[0]
                else:
                    zero = ElementEndForces(N=0.0, Vy=0.0, Vz=0.0, T=0.0, My=0.0, Mz=0.0)
                    end_i = end_j = zero
                element_forces.append(
                    ElementInternalForces(
                        element_id=elem.id,
                        segment_id=elem.segment_id,
                        node_i=mesh.nodes[elem.node_i].id,
                        node_j=mesh.nodes[elem.node_j].id,
                        end_i=end_i,
                        end_j=end_j,
                    )
                )

            lc_results[lc.id] = LoadCaseResult(
                load_case_id=lc.id,
                displacements=displacements,
                element_forces=element_forces,
                support_reactions=support_reactions,
                max_displacement_m=max_disp,
            )

        combo_results = {
            combo.id: _combine_results(combo, lc_results) for combo in project.load_combinations
        }
        return ResultSet(
            solver_name="code_aster",
            project_id=project.id,
            load_case_results=lc_results,
            combination_results=combo_results,
            modal_results=modal_results,
            nonlinear_used=nonlinear_used,
        )


class CodeAsterSolver:
    """SolverBackend dispatching jobs to the persistent Docker aster-worker service."""

    name = "code_aster"

    def __init__(
        self,
        worker_url: str | None = None,
        job_dir_root: Path | None = None,
        timeout_s: float = 120.0,
        enable_soil_springs: bool = True,
    ) -> None:
        self.worker_url = (
            worker_url or os.environ.get("ASTER_WORKER_URL", "http://localhost:8100")
        ).rstrip("/")
        self.job_dir_root = Path(
            job_dir_root or os.environ.get("ASTER_JOB_DIR", "data/jobs")
        ).resolve()
        self.timeout_s = timeout_s
        self.enable_soil_springs = enable_soil_springs
        self._generator = CodeAsterGenerator()
        self._parser = CodeAsterResultParser()

    def is_available(self) -> bool:
        try:
            resp = httpx.get(f"{self.worker_url}/health", timeout=2.0)
            return resp.status_code == 200
        except httpx.HTTPError:
            return False

    def solve(
        self,
        project: PipingProject,
        mesh: FEMesh,
        catalog: CatalogStore,
    ) -> ResultSet:
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        job_dir = self.job_dir_root / job_id
        self._generator.generate_job(
            project,
            mesh,
            catalog,
            job_dir,
            job_id=job_id,
            enable_soil_springs=self.enable_soil_springs,
        )

        try:
            resp = httpx.post(
                f"{self.worker_url}/jobs/{job_id}/run",
                timeout=self.timeout_s,
            )
        except httpx.HTTPError as exc:
            raise RuntimeError(
                f"Failed to reach code_aster worker at {self.worker_url}: {exc}"
            ) from exc

        if resp.status_code != 200:
            raise RuntimeError(
                f"code_aster worker returned HTTP {resp.status_code}: {resp.text[:1000]}"
            )

        nl_used = _has_nonlinear_features(project, self.enable_soil_springs)
        return self._parser.parse_results(job_dir, project, mesh, nonlinear_used=nl_used)
