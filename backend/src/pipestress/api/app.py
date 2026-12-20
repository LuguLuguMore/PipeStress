"""FastAPI backend exposing catalog lookup, examples, solver, and code-check endpoints."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from pipestress import __version__
from pipestress.catalog import (
    CatalogStore,
    Fluid,
    Insulation,
    Material,
    PipeSection,
    SoilProfile,
)
from pipestress.codes import CodeCheckReport, evaluate_code_check
from pipestress.codes.common import (
    extract_operating_conditions,
    hoop_stress_pa,
    max_element_end_forces,
    max_signed_axial_force,
    pressure_axial_stress_pa,
)
from pipestress.meshing import FEMesh, generate_mesh
from pipestress.model import (
    BendSegment,
    DofRestraints,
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
from pipestress.optimizer import OptimizationConfig, OptimizationReport, SupportOptimizer
from pipestress.reporting import (
    ReportMetadata,
    render_html_report,
    render_markdown_report,
)
from pipestress.solvers import CodeAsterSolver, LinearBeamSolver
from pipestress.solvers.buckling import compute_buckling_modes
from pipestress.solvers.transient_loads import (
    compute_compensator_pressure_thrust,
    compute_snow_element_load,
    compute_water_hammer_nodal_forces,
    compute_wind_element_load,
    startup_shutdown_temperatures,
)

from .examples import ExampleProjectSummary, get_example_projects

app = FastAPI(title="PipeStress API", version=__version__)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_catalog = CatalogStore.default()
_linear_solver = LinearBeamSolver()
_aster_solver = CodeAsterSolver()
_optimizer = SupportOptimizer(_linear_solver, _aster_solver)


class SolveRequest(BaseModel):
    """Request payload for running a structural piping analysis."""

    project: PipingProject
    solver: Literal["linear", "code_aster"] = "linear"
    max_element_length: float = Field(default=0.5, gt=0.0)
    bend_subdivisions: int = Field(default=8, ge=1)


class MeshNodeDTO(BaseModel):
    id: str
    coords: tuple[float, float, float]
    is_topology_node: bool = False


class MeshElementDTO(BaseModel):
    id: str
    segment_id: str
    node_i_id: str
    node_j_id: str
    outer_diameter_m: float
    wall_thickness_m: float = 0.004
    profile_shape: Literal["pipe", "box", "i_beam"] = "pipe"
    width_m: float | None = None
    height_m: float | None = None
    flange_thickness_m: float | None = None
    web_thickness_m: float | None = None
    flexibility_factor: float
    sif: float
    is_bend: bool
    has_soil: bool = False
    is_structural: bool = False
    is_compensator: bool = False


class MeshSupportDTO(BaseModel):
    support_id: str
    node_id: str
    coords: tuple[float, float, float]
    support_type: str
    restraints: DofRestraints
    friction_mu: float = 0.0
    allowable_force_n: tuple[float, float, float] | None = None
    allowable_moment_nm: tuple[float, float, float] | None = None


class MeshGeometryDTO(BaseModel):
    nodes: list[MeshNodeDTO]
    elements: list[MeshElementDTO]
    supports: list[MeshSupportDTO]


class ElementFieldDTO(BaseModel):
    von_mises_mpa: float
    bending_moment_knm: float
    axial_force_kn: float
    displacement_mm: float
    utilization_pct: float


class LoadCaseFieldSummaryDTO(BaseModel):
    max_von_mises_mpa: float
    max_von_mises_element_id: str | None = None
    max_displacement_mm: float
    max_displacement_node_id: str | None = None
    max_bending_moment_knm: float
    max_bending_element_id: str | None = None
    max_axial_force_kn: float
    max_support_force_kn: float


class AppliedNodalLoadDTO(BaseModel):
    node_id: str
    coords: tuple[float, float, float]
    force_n: tuple[float, float, float]
    moment_nm: tuple[float, float, float] = (0.0, 0.0, 0.0)
    label: str = ""


class AppliedElementLoadDTO(BaseModel):
    element_id: str
    midpoint: tuple[float, float, float]
    tangent: tuple[float, float, float]
    load_kind: Literal["distributed_force", "thermal_strain", "internal_pressure"]
    vector_n_per_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    scalar_value: float = 0.0
    label: str = ""


class AppliedLoadCaseDTO(BaseModel):
    load_case_id: str
    kind: str
    summary: str
    nodal_loads: list[AppliedNodalLoadDTO] = Field(default_factory=list)
    element_loads: list[AppliedElementLoadDTO] = Field(default_factory=list)
    total_applied_force_n: tuple[float, float, float] = (0.0, 0.0, 0.0)


class AnalysisResponse(BaseModel):
    mesh: MeshGeometryDTO
    results: ResultSet
    code_check: CodeCheckReport
    element_fields: dict[str, dict[str, ElementFieldDTO]] = Field(default_factory=dict)
    field_summaries: dict[str, LoadCaseFieldSummaryDTO] = Field(default_factory=dict)
    applied_loads: dict[str, AppliedLoadCaseDTO] = Field(default_factory=dict)


def _compute_element_fields(
    project: PipingProject,
    mesh: FEMesh,
    results: ResultSet,
    code_check: CodeCheckReport,
) -> tuple[dict[str, dict[str, ElementFieldDTO]], dict[str, LoadCaseFieldSummaryDTO]]:
    _, p_max = extract_operating_conditions(project)
    util_map = code_check.element_max_utilization
    elem_by_id = {e.id: e for e in mesh.elements}

    all_fields: dict[str, dict[str, ElementFieldDTO]] = {}
    all_summaries: dict[str, LoadCaseFieldSummaryDTO] = {}

    for lc_id, lc_res in results.load_case_results.items():
        lc_fields: dict[str, ElementFieldDTO] = {}
        max_vm = 0.0
        max_vm_el: str | None = None
        max_mb = 0.0
        max_mb_el: str | None = None
        max_n = 0.0

        for ef in lc_res.element_forces:
            elem = elem_by_id[ef.element_id]
            sec = _catalog.get_section(elem.section_id)
            n_abs, mb_abs, t_abs = max_element_end_forces(ef)
            n_signed = max_signed_axial_force(ef)

            p_eff = 0.0 if sec.profile_shape != "pipe" else p_max
            sigma_h = hoop_stress_pa(sec, p_eff)
            sigma_lp = pressure_axial_stress_pa(sec, p_eff)
            sigma_ax_mean = sigma_lp + (n_signed / sec.area_m2)
            sigma_bend = elem.sif * mb_abs / sec.W_m3
            tau = t_abs / (2.0 * sec.W_m3)

            s_pos = sigma_ax_mean + sigma_bend
            s_neg = sigma_ax_mean - sigma_bend
            vm_pos = math.sqrt(
                s_pos * s_pos - s_pos * sigma_h + sigma_h * sigma_h + 3.0 * tau * tau
            )
            vm_neg = math.sqrt(
                s_neg * s_neg - s_neg * sigma_h + sigma_h * sigma_h + 3.0 * tau * tau
            )
            vm_mpa = max(vm_pos, vm_neg) / 1e6

            di = lc_res.displacements.get(ef.node_i)
            dj = lc_res.displacements.get(ef.node_j)
            u_i = math.hypot(di.ux, di.uy, di.uz) if di else 0.0
            u_j = math.hypot(dj.ux, dj.uy, dj.uz) if dj else 0.0
            disp_mm = max(u_i, u_j) * 1000.0
            mb_knm = mb_abs / 1e3
            n_kn = n_abs / 1e3

            lc_fields[ef.element_id] = ElementFieldDTO(
                von_mises_mpa=vm_mpa,
                bending_moment_knm=mb_knm,
                axial_force_kn=n_kn,
                displacement_mm=disp_mm,
                utilization_pct=util_map.get(ef.element_id, 0.0) * 100.0,
            )
            if vm_mpa >= max_vm:
                max_vm = vm_mpa
                max_vm_el = ef.element_id
            if mb_knm >= max_mb:
                max_mb = mb_knm
                max_mb_el = ef.element_id
            max_n = max(max_n, n_kn)

        max_u = 0.0
        max_u_node: str | None = None
        for nid, d in lc_res.displacements.items():
            um = math.hypot(d.ux, d.uy, d.uz) * 1000.0
            if um >= max_u:
                max_u = um
                max_u_node = nid

        max_sup_f = 0.0
        for r in lc_res.support_reactions.values():
            max_sup_f = max(max_sup_f, math.hypot(r.fx, r.fy, r.fz) / 1e3)

        all_fields[lc_id] = lc_fields
        all_summaries[lc_id] = LoadCaseFieldSummaryDTO(
            max_von_mises_mpa=max_vm,
            max_von_mises_element_id=max_vm_el,
            max_displacement_mm=max_u,
            max_displacement_node_id=max_u_node,
            max_bending_moment_knm=max_mb,
            max_bending_element_id=max_mb_el,
            max_axial_force_kn=max_n,
            max_support_force_kn=max_sup_f,
        )

    return all_fields, all_summaries


_G_STD = 9.80665


def _compute_applied_loads(
    project: PipingProject,
    mesh: FEMesh,
) -> dict[str, AppliedLoadCaseDTO]:
    """Build explicit per-load-case applied load vectors for 3D visualization and equilibrium."""
    out: dict[str, AppliedLoadCaseDTO] = {}
    node_by_idx = mesh.nodes

    for lc in project.load_cases:
        nodal_loads: list[AppliedNodalLoadDTO] = []
        element_loads: list[AppliedElementLoadDTO] = []
        tot_fx = 0.0
        tot_fy = 0.0
        tot_fz = 0.0
        summary = lc.name

        if isinstance(lc, GravityLoadCase):
            gx, gy, gz = (c * lc.scale for c in project.gravity)
            for elem in mesh.elements:
                m_lin = 0.0
                if lc.include_pipe:
                    m_lin += elem.pipe_mass_per_length_kg_m
                if lc.include_fluid:
                    m_lin += elem.fluid_mass_per_length_kg_m
                if lc.include_insulation:
                    m_lin += elem.insulation_mass_per_length_kg_m
                qx, qy, qz = m_lin * gx, m_lin * gy, m_lin * gz
                p_i = node_by_idx[elem.node_i].coords
                p_j = node_by_idx[elem.node_j].coords
                dx, dy, dz = p_j[0] - p_i[0], p_j[1] - p_i[1], p_j[2] - p_i[2]
                length = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
                mid = (0.5 * (p_i[0] + p_j[0]), 0.5 * (p_i[1] + p_j[1]), 0.5 * (p_i[2] + p_j[2]))
                tan = (dx / length, dy / length, dz / length)
                q_mag = math.sqrt(qx * qx + qy * qy + qz * qz)
                element_loads.append(
                    AppliedElementLoadDTO(
                        element_id=elem.id,
                        midpoint=mid,
                        tangent=tan,
                        load_kind="distributed_force",
                        vector_n_per_m=(qx, qy, qz),
                        scalar_value=q_mag,
                        label=f"q = {q_mag / 1e3:.2f} kN/m",
                    )
                )
                tot_fx += qx * elem.length + elem.extra_point_mass_kg * gx
                tot_fy += qy * elem.length + elem.extra_point_mass_kg * gy
                tot_fz += qz * elem.length + elem.extra_point_mass_kg * gz
            tot_mag = math.sqrt(tot_fx * tot_fx + tot_fy * tot_fy + tot_fz * tot_fz)
            summary = f"Eigengewicht (Faktor {lc.scale:.2f}): ΣF = {tot_mag / 1e3:.2f} kN"

        elif isinstance(lc, SeismicStaticLoadCase):
            ax, ay, az = (a * _G_STD for a in lc.accel_g)
            for elem in mesh.elements:
                m_lin = elem.mass_per_length_kg_m
                qx, qy, qz = m_lin * ax, m_lin * ay, m_lin * az
                p_i = node_by_idx[elem.node_i].coords
                p_j = node_by_idx[elem.node_j].coords
                dx, dy, dz = p_j[0] - p_i[0], p_j[1] - p_i[1], p_j[2] - p_i[2]
                length = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
                mid = (0.5 * (p_i[0] + p_j[0]), 0.5 * (p_i[1] + p_j[1]), 0.5 * (p_i[2] + p_j[2]))
                tan = (dx / length, dy / length, dz / length)
                q_mag = math.sqrt(qx * qx + qy * qy + qz * qz)
                element_loads.append(
                    AppliedElementLoadDTO(
                        element_id=elem.id,
                        midpoint=mid,
                        tangent=tan,
                        load_kind="distributed_force",
                        vector_n_per_m=(qx, qy, qz),
                        scalar_value=q_mag,
                        label=f"q_EQ = {q_mag / 1e3:.2f} kN/m",
                    )
                )
                tot_fx += qx * elem.length + elem.extra_point_mass_kg * ax
                tot_fy += qy * elem.length + elem.extra_point_mass_kg * ay
                tot_fz += qz * elem.length + elem.extra_point_mass_kg * az
            tot_mag = math.sqrt(tot_fx * tot_fx + tot_fy * tot_fy + tot_fz * tot_fz)
            summary = (
                f"Erdbeben statisch ({lc.accel_g[0]:.2f} / {lc.accel_g[1]:.2f} / "
                f"{lc.accel_g[2]:.2f} g): ΣF = {tot_mag / 1e3:.2f} kN"
            )

        elif isinstance(lc, SeismicSpectrumLoadCase):
            a_rep = lc.a_g_mps2 / lc.behavior_q
            ax, ay, az = (d * a_rep for d in lc.directions)
            for elem in mesh.elements:
                m_lin = elem.mass_per_length_kg_m
                qx, qy, qz = m_lin * ax, m_lin * ay, m_lin * az
                p_i = node_by_idx[elem.node_i].coords
                p_j = node_by_idx[elem.node_j].coords
                dx, dy, dz = p_j[0] - p_i[0], p_j[1] - p_i[1], p_j[2] - p_i[2]
                length = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
                mid = (0.5 * (p_i[0] + p_j[0]), 0.5 * (p_i[1] + p_j[1]), 0.5 * (p_i[2] + p_j[2]))
                tan = (dx / length, dy / length, dz / length)
                q_mag = math.sqrt(qx * qx + qy * qy + qz * qz)
                element_loads.append(
                    AppliedElementLoadDTO(
                        element_id=elem.id,
                        midpoint=mid,
                        tangent=tan,
                        load_kind="distributed_force",
                        vector_n_per_m=(qx, qy, qz),
                        scalar_value=q_mag,
                        label=f"±q_S ≈ {q_mag / 1e3:.2f} kN/m",
                    )
                )
                tot_fx += qx * elem.length + elem.extra_point_mass_kg * ax
                tot_fy += qy * elem.length + elem.extra_point_mass_kg * ay
                tot_fz += qz * elem.length + elem.extra_point_mass_kg * az
            summary = (
                f"EC8 Antwortspektrum ({lc.combination_rule}, Boden {lc.soil_class}, "
                f"a_g={lc.a_g_mps2:.2f} m/s², q={lc.behavior_q:.2f}) — ± Hüllkurve"
            )

        elif isinstance(lc, (ThermalLoadCase, StartupShutdownLoadCase)):
            if isinstance(lc, ThermalLoadCase):
                t_ref = (
                    lc.ref_temperature_c
                    if lc.ref_temperature_c is not None
                    else project.ref_temperature_c
                )
                t_op = lc.operating_temperature_c
                summary = (
                    f"Thermische Dehnung: {t_ref:.0f} → {t_op:.0f} °C "
                    f"(ΔT = {t_op - t_ref:+.0f} K)"
                )
            else:
                t_ref, t_op = startup_shutdown_temperatures(lc)
                mode_lbl = {
                    "startup": "Anfahren",
                    "shutdown": "Abfahren",
                    "cycle": "Zyklus",
                }[lc.mode]
                summary = (
                    f"{mode_lbl}: {t_ref:.0f} → {t_op:.0f} °C (ΔT = {t_op - t_ref:+.0f} K, "
                    f"N = {lc.n_cycles})"
                )
            dt = t_op - t_ref
            for elem in mesh.elements:
                p_i = node_by_idx[elem.node_i].coords
                p_j = node_by_idx[elem.node_j].coords
                dx, dy, dz = p_j[0] - p_i[0], p_j[1] - p_i[1], p_j[2] - p_i[2]
                length = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
                mid = (0.5 * (p_i[0] + p_j[0]), 0.5 * (p_i[1] + p_j[1]), 0.5 * (p_i[2] + p_j[2]))
                tan = (dx / length, dy / length, dz / length)
                element_loads.append(
                    AppliedElementLoadDTO(
                        element_id=elem.id,
                        midpoint=mid,
                        tangent=tan,
                        load_kind="thermal_strain",
                        scalar_value=dt,
                        label=f"ΔT = {dt:+.0f} K",
                    )
                )

        elif isinstance(lc, WaterHammerLoadCase):
            wh_forces = compute_water_hammer_nodal_forces(project, mesh, _catalog, lc)
            for n_idx, f_vec in sorted(wh_forces.items()):
                fx, fy, fz = float(f_vec[0]), float(f_vec[1]), float(f_vec[2])
                f_mag = math.sqrt(fx * fx + fy * fy + fz * fz)
                node = node_by_idx[n_idx]
                nodal_loads.append(
                    AppliedNodalLoadDTO(
                        node_id=node.id,
                        coords=node.coords,
                        force_n=(fx, fy, fz),
                        label=f"Druckstoß {f_mag / 1e3:.2f} kN",
                    )
                )
                tot_fx += fx
                tot_fy += fy
                tot_fz += fz
            tot_mag = math.sqrt(tot_fx * tot_fx + tot_fy * tot_fy + tot_fz * tot_fz)
            summary = (
                f"Druckstoß (DAF {lc.daf:.2f}): {len(nodal_loads)} Knotenkräfte, "
                f"ΣF = {tot_mag / 1e3:.2f} kN"
            )

        elif isinstance(lc, PointLoadCase):
            for p_load in lc.loads:
                n_idx = mesh.source_node_to_mesh_index[p_load.node_id]
                node = node_by_idx[n_idx]
                fx, fy, fz = p_load.force
                f_mag = math.sqrt(fx * fx + fy * fy + fz * fz)
                nodal_loads.append(
                    AppliedNodalLoadDTO(
                        node_id=node.id,
                        coords=node.coords,
                        force_n=p_load.force,
                        moment_nm=p_load.moment,
                        label=f"Punktlast {f_mag / 1e3:.2f} kN",
                    )
                )
                tot_fx += fx
                tot_fy += fy
                tot_fz += fz
            tot_mag = math.sqrt(tot_fx * tot_fx + tot_fy * tot_fy + tot_fz * tot_fz)
            summary = f"Einzellasten ({len(nodal_loads)} Knoten): ΣF = {tot_mag / 1e3:.2f} kN"

        elif isinstance(lc, PressureLoadCase):
            p_bar = lc.internal_pressure_pa / 1e5
            pt_forces = compute_compensator_pressure_thrust(mesh, lc.internal_pressure_pa)
            for n_idx, f_vec in sorted(pt_forces.items()):
                fx, fy, fz = float(f_vec[0]), float(f_vec[1]), float(f_vec[2])
                f_mag = math.sqrt(fx * fx + fy * fy + fz * fz)
                node = node_by_idx[n_idx]
                nodal_loads.append(
                    AppliedNodalLoadDTO(
                        node_id=node.id,
                        coords=node.coords,
                        force_n=(fx, fy, fz),
                        label=f"Pressure Thrust {f_mag / 1e3:.2f} kN",
                    )
                )
                tot_fx += fx
                tot_fy += fy
                tot_fz += fz
            for elem in mesh.elements:
                p_i = node_by_idx[elem.node_i].coords
                p_j = node_by_idx[elem.node_j].coords
                dx, dy, dz = p_j[0] - p_i[0], p_j[1] - p_i[1], p_j[2] - p_i[2]
                length = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
                mid = (0.5 * (p_i[0] + p_j[0]), 0.5 * (p_i[1] + p_j[1]), 0.5 * (p_i[2] + p_j[2]))
                tan = (dx / length, dy / length, dz / length)
                element_loads.append(
                    AppliedElementLoadDTO(
                        element_id=elem.id,
                        midpoint=mid,
                        tangent=tan,
                        load_kind="internal_pressure",
                        scalar_value=p_bar,
                        label=f"p_i = {p_bar:.1f} bar",
                    )
                )
            if pt_forces:
                f_one = math.sqrt(sum(v * v for v in next(iter(pt_forces.values())))) / 1e3
                summary = (
                    f"Innendruck p_i = {p_bar:.1f} bar + Kompensator-Druckschub "
                    f"±{f_one:.1f} kN"
                )
            else:
                summary = f"Innendruck p_i = {p_bar:.1f} bar (radial / Normnachweis)"

        elif isinstance(lc, (WindLoadCase, SnowLoadCase)):
            for elem in mesh.elements:
                sec = _catalog.get_section(elem.section_id)
                q_vec = (
                    compute_wind_element_load(mesh, elem, sec, lc)
                    if isinstance(lc, WindLoadCase)
                    else compute_snow_element_load(mesh, elem, lc)
                )
                qx, qy, qz = float(q_vec[0]), float(q_vec[1]), float(q_vec[2])
                q_mag = math.sqrt(qx * qx + qy * qy + qz * qz)
                if q_mag < 1e-6:
                    continue
                p_i = node_by_idx[elem.node_i].coords
                p_j = node_by_idx[elem.node_j].coords
                dx, dy, dz = p_j[0] - p_i[0], p_j[1] - p_i[1], p_j[2] - p_i[2]
                length = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
                mid = (0.5 * (p_i[0] + p_j[0]), 0.5 * (p_i[1] + p_j[1]), 0.5 * (p_i[2] + p_j[2]))
                tan = (dx / length, dy / length, dz / length)
                prefix = "q_W" if isinstance(lc, WindLoadCase) else "q_S"
                element_loads.append(
                    AppliedElementLoadDTO(
                        element_id=elem.id,
                        midpoint=mid,
                        tangent=tan,
                        load_kind="distributed_force",
                        vector_n_per_m=(qx, qy, qz),
                        scalar_value=q_mag,
                        label=f"{prefix} = {q_mag / 1e3:.2f} kN/m",
                    )
                )
                tot_fx += qx * elem.length
                tot_fy += qy * elem.length
                tot_fz += qz * elem.length
            tot_mag = math.sqrt(tot_fx * tot_fx + tot_fy * tot_fy + tot_fz * tot_fz)
            if isinstance(lc, WindLoadCase):
                summary = (
                    f"Wind (q_p={lc.dynamic_pressure_pa / 1e3:.2f} kN/m², "
                    f"c_f={lc.drag_coeff:.2f}): ΣF = {tot_mag / 1e3:.2f} kN"
                )
            else:
                summary = (
                    f"Schnee (s_k={lc.snow_load_pa / 1e3:.2f} kN/m², "
                    f"b={lc.tributary_width_m:.2f} m): ΣF = {tot_mag / 1e3:.2f} kN"
                )

        out[lc.id] = AppliedLoadCaseDTO(
            load_case_id=lc.id,
            kind=lc.kind,
            summary=summary,
            nodal_loads=nodal_loads,
            element_loads=element_loads,
            total_applied_force_n=(tot_fx, tot_fy, tot_fz),
        )
    return out


def _build_mesh_geometry_dto(project: PipingProject, mesh: FEMesh) -> MeshGeometryDTO:
    bend_seg_ids = {s.id for s in project.segments if isinstance(s, BendSegment)}
    soil_seg_ids = {s.id for s in project.segments if s.soil_profile_id is not None}
    sup_map = {s.id: s for s in project.supports}

    nodes = [
        MeshNodeDTO(id=n.id, coords=n.coords, is_topology_node=n.source_node_id is not None)
        for n in mesh.nodes
    ]
    elements = [
        MeshElementDTO(
            id=e.id,
            segment_id=e.segment_id,
            node_i_id=mesh.nodes[e.node_i].id,
            node_j_id=mesh.nodes[e.node_j].id,
            outer_diameter_m=(sec := _catalog.get_section(e.section_id)).outer_diameter_m,
            wall_thickness_m=sec.wall_thickness_m,
            profile_shape=sec.profile_shape,
            width_m=sec.width_m,
            height_m=sec.height_m,
            flange_thickness_m=sec.flange_thickness_m,
            web_thickness_m=sec.web_thickness_m,
            flexibility_factor=e.flexibility_factor,
            sif=e.sif,
            is_bend=e.segment_id in bend_seg_ids,
            has_soil=e.segment_id in soil_seg_ids,
            is_structural=sec.profile_shape != "pipe",
            is_compensator=e.is_compensator,
        )
        for e in mesh.elements
    ]
    supports = [
        MeshSupportDTO(
            support_id=ms.support_id,
            node_id=ms.node_id,
            coords=mesh.nodes[ms.node_index].coords,
            support_type=sup_map[ms.support_id].support_type
            if ms.support_id in sup_map
            else "FixedPoint",
            restraints=ms.restraints,
            friction_mu=ms.friction_mu,
            allowable_force_n=sup_map[ms.support_id].allowable_force_n
            if ms.support_id in sup_map
            else None,
            allowable_moment_nm=sup_map[ms.support_id].allowable_moment_nm
            if ms.support_id in sup_map
            else None,
        )
        for ms in mesh.supports
    ]
    return MeshGeometryDTO(nodes=nodes, elements=elements, supports=supports)


def _run_solver(request: SolveRequest, mesh: FEMesh) -> ResultSet:
    if request.solver == "linear":
        try:
            return _linear_solver.solve(request.project, mesh, _catalog)
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not _aster_solver.is_available():
        raise HTTPException(
            status_code=503,
            detail=f"code_aster worker is not reachable at {_aster_solver.worker_url}",
        )
    try:
        res = _aster_solver.solve(request.project, mesh, _catalog)
        if not res.buckling_results:
            buck = compute_buckling_modes(
                request.project, mesh, res.load_case_results, _catalog
            )
            res = res.model_copy(update={"buckling_results": buck})
        return res
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "version": __version__,
        "catalog_sections": len(_catalog.list_sections()),
        "aster_worker_reachable": _aster_solver.is_available(),
    }


@app.get("/examples", response_model=list[ExampleProjectSummary])
def list_examples() -> list[ExampleProjectSummary]:
    return get_example_projects()


@app.get("/catalog/sections", response_model=list[PipeSection])
def list_sections() -> list[PipeSection]:
    return _catalog.list_sections()


@app.get("/catalog/materials", response_model=list[Material])
def list_materials() -> list[Material]:
    return _catalog.list_materials()


@app.get("/catalog/fluids", response_model=list[Fluid])
def list_fluids() -> list[Fluid]:
    return _catalog.list_fluids()


@app.get("/catalog/insulations", response_model=list[Insulation])
def list_insulations() -> list[Insulation]:
    return _catalog.list_insulations()


@app.get("/catalog/soil-profiles", response_model=list[SoilProfile])
def list_soil_profiles() -> list[SoilProfile]:
    return _catalog.list_soil_profiles()


@app.post("/solve", response_model=ResultSet)
def solve_project(request: SolveRequest) -> ResultSet:
    try:
        mesh = generate_mesh(
            request.project,
            _catalog,
            max_element_length=request.max_element_length,
            bend_subdivisions=request.bend_subdivisions,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return _run_solver(request, mesh)


@app.post("/analyze", response_model=AnalysisResponse)
def analyze_project(request: SolveRequest) -> AnalysisResponse:
    """Mesh, solve, and run design code verification in one call for the Web-UI."""
    try:
        mesh = generate_mesh(
            request.project,
            _catalog,
            max_element_length=request.max_element_length,
            bend_subdivisions=request.bend_subdivisions,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    results = _run_solver(request, mesh)
    code_check = evaluate_code_check(request.project, mesh, results, _catalog)
    mesh_dto = _build_mesh_geometry_dto(request.project, mesh)
    element_fields, field_summaries = _compute_element_fields(
        request.project, mesh, results, code_check
    )
    applied_loads = _compute_applied_loads(request.project, mesh)
    return AnalysisResponse(
        mesh=mesh_dto,
        results=results,
        code_check=code_check,
        element_fields=element_fields,
        field_summaries=field_summaries,
        applied_loads=applied_loads,
    )


class ReportRequest(BaseModel):
    """Request payload for generating a calculation report (HTML/PDF-print or Markdown)."""

    project: PipingProject
    solver: Literal["linear", "code_aster"] = "linear"
    format: Literal["html", "markdown"] = "html"
    max_element_length: float = Field(default=0.5, gt=0.0)
    bend_subdivisions: int = Field(default=8, ge=1)
    bolt_spacing_mm: float = Field(default=160.0, ge=40.0, le=1000.0)
    project_number: str = ""
    author: str = ""
    results: ResultSet | None = None
    code_check: CodeCheckReport | None = None


@app.post("/report")
def generate_report(request: ReportRequest) -> Response:
    """Generate a self-contained HTML (A4 print/PDF) or Markdown engineering report."""
    try:
        mesh = generate_mesh(
            request.project,
            _catalog,
            max_element_length=request.max_element_length,
            bend_subdivisions=request.bend_subdivisions,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if request.results is not None:
        results = request.results
    else:
        solve_req = SolveRequest(
            project=request.project,
            solver=request.solver,
            max_element_length=request.max_element_length,
            bend_subdivisions=request.bend_subdivisions,
        )
        results = _run_solver(solve_req, mesh)

    code_check = (
        request.code_check
        if request.code_check is not None
        else evaluate_code_check(request.project, mesh, results, _catalog)
    )
    _, field_summaries = _compute_element_fields(request.project, mesh, results, code_check)
    applied_loads = _compute_applied_loads(request.project, mesh)
    meta = ReportMetadata(
        project_number=request.project_number,
        author=request.author,
        bolt_spacing_mm=request.bolt_spacing_mm,
    )

    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", request.project.id) or "pipestress"
    if request.format == "markdown":
        content = render_markdown_report(
            request.project,
            mesh,
            results,
            code_check,
            _catalog,
            applied_loads,
            field_summaries,
            meta,
        )
        return Response(
            content=content,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'inline; filename="{safe_id}_bericht.md"'},
        )

    content = render_html_report(
        request.project,
        mesh,
        results,
        code_check,
        _catalog,
        applied_loads,
        field_summaries,
        meta,
    )
    return Response(
        content=content,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'inline; filename="{safe_id}_bericht.html"'},
    )


class OptimizeRequest(BaseModel):
    """Request payload for running Phase 4 support/span/nozzle/profile optimization."""

    project: PipingProject
    config: OptimizationConfig = Field(default_factory=OptimizationConfig)


@app.post("/optimize", response_model=OptimizationReport)
def optimize_project(request: OptimizeRequest) -> OptimizationReport:
    """Optimize supports, free spans, nozzle loads, and structural beam profiles."""
    try:
        return _optimizer.optimize(request.project, _catalog, request.config)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Optimization failed: {exc}") from exc


_FRONTEND_DIST = Path(__file__).resolve().parents[4] / "frontend" / "dist"
if _FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(_FRONTEND_DIST), html=True), name="frontend")
else:

    @app.get("/")
    def root_info() -> dict[str, str]:
        return {
            "service": "PipeStress API",
            "version": __version__,
            "docs": "/docs",
            "health": "/health",
        }
