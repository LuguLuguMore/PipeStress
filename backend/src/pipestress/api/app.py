"""FastAPI backend exposing catalog lookup, examples, solver, and code-check endpoints."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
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
from pipestress.model import BendSegment, DofRestraints, PipingProject, ResultSet
from pipestress.solvers import CodeAsterSolver, LinearBeamSolver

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
    flexibility_factor: float
    sif: float
    is_bend: bool
    has_soil: bool = False


class MeshSupportDTO(BaseModel):
    support_id: str
    node_id: str
    coords: tuple[float, float, float]
    support_type: str
    restraints: DofRestraints
    friction_mu: float = 0.0
    allowable_force_n: tuple[float, float, float] | None = None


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


class AnalysisResponse(BaseModel):
    mesh: MeshGeometryDTO
    results: ResultSet
    code_check: CodeCheckReport
    element_fields: dict[str, dict[str, ElementFieldDTO]] = Field(default_factory=dict)
    field_summaries: dict[str, LoadCaseFieldSummaryDTO] = Field(default_factory=dict)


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

            sigma_h = hoop_stress_pa(sec, p_max)
            sigma_lp = pressure_axial_stress_pa(sec, p_max)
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
            outer_diameter_m=_catalog.get_section(e.section_id).outer_diameter_m,
            flexibility_factor=e.flexibility_factor,
            sif=e.sif,
            is_bend=e.segment_id in bend_seg_ids,
            has_soil=e.segment_id in soil_seg_ids,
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
        return _aster_solver.solve(request.project, mesh, _catalog)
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
    return AnalysisResponse(
        mesh=mesh_dto,
        results=results,
        code_check=code_check,
        element_fields=element_fields,
        field_summaries=field_summaries,
    )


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
