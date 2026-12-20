"""3D beam/pipe FE mesher with bend arc discretization and EN 13480-3 k/SIF factors."""

from __future__ import annotations

import math

import numpy as np
from pydantic import BaseModel, Field

from pipestress.catalog import CatalogStore, PipeSection
from pipestress.model import (
    BendSegment,
    CompensatorSegment,
    DofRestraints,
    PipingProject,
    RigidComponentSegment,
)


def compute_bend_factors(section: PipeSection, radius_m: float) -> tuple[float, float]:
    """Compute bend flexibility factor k and SIF i per EN 13480-3 / ASME B31.3.

    h = t * R / r_m^2
    k = max(1.0, 1.65 / h)
    i = max(1.0, 0.9 / h^(2/3))
    """
    r_m = section.mean_radius_m
    h = (section.wall_thickness_m * radius_m) / (r_m * r_m)
    if h <= 0.0:
        raise ValueError("Bend characteristic h must be positive.")
    k = max(1.0, 1.65 / h)
    sif = max(1.0, 0.9 / (h ** (2.0 / 3.0)))
    return k, sif


class MeshNode(BaseModel):
    """Discretized FE node."""

    id: str
    index: int
    coords: tuple[float, float, float]
    source_node_id: str | None = None


class MeshElement(BaseModel):
    """Discretized 2-node 3D beam element."""

    id: str
    index: int
    segment_id: str
    node_i: int
    node_j: int
    section_id: str
    material_id: str
    fluid_id: str | None = None
    insulation_id: str | None = None
    length: float
    flexibility_factor: float = 1.0
    sif: float = 1.0
    mass_per_length_kg_m: float = 0.0
    pipe_mass_per_length_kg_m: float = 0.0
    fluid_mass_per_length_kg_m: float = 0.0
    insulation_mass_per_length_kg_m: float = 0.0
    extra_point_mass_kg: float = 0.0
    ref_vector: tuple[float, float, float] | None = None
    stiffness_multiplier: float = 1.0
    is_compensator: bool = False
    axial_stiffness_n_m: float | None = None
    lateral_stiffness_n_m: float | None = None
    angular_stiffness_nm_rad: float | None = None
    effective_area_m2: float = 0.0


class MeshSupport(BaseModel):
    """Support mapped to a concrete FE mesh node index."""

    support_id: str
    node_index: int
    node_id: str
    restraints: DofRestraints
    friction_mu: float = 0.0


class FEMesh(BaseModel):
    """Complete finite element mesh ready for any SolverBackend."""

    nodes: list[MeshNode]
    elements: list[MeshElement]
    supports: list[MeshSupport]
    node_index_by_id: dict[str, int]
    source_node_to_mesh_index: dict[str, int]
    element_groups: dict[str, list[int]] = Field(default_factory=dict)
    node_groups: dict[str, list[int]] = Field(default_factory=dict)


def _normalize(vec: np.ndarray, label: str) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    if norm < 1e-12:
        raise ValueError(f"Zero-length vector encountered while computing {label}.")
    return vec / norm


def _discretize_bend_points(
    p1: np.ndarray,
    p2: np.ndarray,
    bend: BendSegment,
    subdivisions: int,
) -> tuple[list[np.ndarray], tuple[float, float, float]]:
    """Return polyline points along circular arc [p1, ..., p2] and bend-plane normal."""
    r = bend.radius
    if bend.center_coords is not None:
        center = np.array(bend.center_coords, dtype=float)
        u1 = p1 - center
        u2 = p2 - center
        n_vec = np.cross(u1, u2)
        normal = _normalize(n_vec, f"bend '{bend.id}' plane normal")
    else:
        assert bend.tangent_coords is not None
        pt = np.array(bend.tangent_coords, dtype=float)
        t1 = _normalize(pt - p1, f"bend '{bend.id}' start tangent")
        t2 = _normalize(p2 - pt, f"bend '{bend.id}' end tangent")
        normal = _normalize(np.cross(t1, t2), f"bend '{bend.id}' plane normal")
        r1 = _normalize(np.cross(normal, t1), f"bend '{bend.id}' radial vector")
        if float(np.dot(p2 - p1, r1)) < 0.0:
            r1 = -r1
        center = p1 + r * r1
        u1 = p1 - center
        u2 = p2 - center

    r1_len = float(np.linalg.norm(u1))
    r2_len = float(np.linalg.norm(u2))
    tol = max(1e-3 * r, 1e-5)
    if abs(r1_len - r) > tol or abs(r2_len - r) > tol:
        raise ValueError(
            f"Bend '{bend.id}' endpoints are inconsistent with radius {r} m "
            f"(distances: {r1_len:.6f} m, {r2_len:.6f} m)."
        )

    e1 = u1 / r1_len
    cos_theta = float(np.clip(np.dot(e1, u2 / r2_len), -1.0, 1.0))
    theta = math.acos(cos_theta)
    if theta < 1e-6:
        raise ValueError(f"Bend '{bend.id}' sweep angle is degenerate.")

    e2_raw = u2 - float(np.dot(u2, e1)) * e1
    e2 = _normalize(e2_raw, f"bend '{bend.id}' arc basis")

    pts: list[np.ndarray] = [p1]
    for step in range(1, subdivisions):
        alpha = theta * (step / subdivisions)
        pts.append(center + r * (math.cos(alpha) * e1 + math.sin(alpha) * e2))
    pts.append(p2)

    return pts, (float(normal[0]), float(normal[1]), float(normal[2]))


def _line_masses(
    section: PipeSection,
    material_id: str,
    fluid_id: str | None,
    insulation_id: str | None,
    ref_temp_c: float,
    catalog: CatalogStore,
) -> tuple[float, float, float]:
    """Return (pipe_kg_m, fluid_kg_m, insulation_kg_m)."""
    mat = catalog.get_material(material_id)
    m_pipe = mat.density_kg_m3 * section.area_m2

    m_fluid = 0.0
    if fluid_id is not None:
        fluid = catalog.get_fluid(fluid_id)
        m_fluid = fluid.density_at(ref_temp_c) * section.inner_area_m2

    m_ins = 0.0
    if insulation_id is not None:
        ins = catalog.get_insulation(insulation_id)
        r_o = section.outer_radius_m
        r_iso = r_o + ins.thickness_m
        area_iso = math.pi * (r_iso * r_iso - r_o * r_o)
        m_ins = ins.density_kg_m3 * area_iso + ins.cladding_mass_kg_m2 * (2.0 * math.pi * r_iso)

    return m_pipe, m_fluid, m_ins


def generate_mesh(
    project: PipingProject,
    catalog: CatalogStore,
    *,
    max_element_length: float = 0.5,
    bend_subdivisions: int = 8,
) -> FEMesh:
    """Discretize a canonical PipingProject into an FEMesh."""
    if max_element_length <= 0.0:
        raise ValueError("max_element_length must be strictly positive.")
    if bend_subdivisions < 1:
        raise ValueError("bend_subdivisions must be >= 1.")

    project_nodes = {n.id: n for n in project.nodes}

    mesh_nodes: list[MeshNode] = []
    node_index_by_id: dict[str, int] = {}
    source_node_to_mesh_index: dict[str, int] = {}

    def _add_node(
        node_id: str,
        coords: tuple[float, float, float],
        source_node_id: str | None = None,
    ) -> int:
        if node_id in node_index_by_id:
            return node_index_by_id[node_id]
        idx = len(mesh_nodes)
        mesh_nodes.append(
            MeshNode(id=node_id, index=idx, coords=coords, source_node_id=source_node_id)
        )
        node_index_by_id[node_id] = idx
        if source_node_id is not None:
            source_node_to_mesh_index[source_node_id] = idx
        return idx

    # Pre-register all project topology nodes so source references always map cleanly
    for pn in project.nodes:
        _add_node(pn.id, pn.coords, source_node_id=pn.id)

    # Index parametric supports by segment_id
    seg_supports: dict[str, list[tuple[float, str]]] = {}
    for sup in project.supports:
        if sup.segment_id is not None and sup.s is not None:
            seg_supports.setdefault(sup.segment_id, []).append((sup.s, sup.id))

    mesh_elements: list[MeshElement] = []
    element_groups: dict[str, list[int]] = {}
    node_groups: dict[str, list[int]] = {}
    parametric_support_node: dict[str, int] = {}

    for seg in project.segments:
        p1 = np.array(project_nodes[seg.start_node_id].coords, dtype=float)
        p2 = np.array(project_nodes[seg.end_node_id].coords, dtype=float)
        section = catalog.get_section(seg.section_id)
        m_pipe, m_fluid, m_ins = _line_masses(
            section,
            seg.material_id,
            seg.fluid_id,
            seg.insulation_id,
            project.ref_temperature_c,
            catalog,
        )
        m_total = m_pipe + m_fluid + m_ins

        flex_k = 1.0
        sif = 1.0
        stiff_mult = 1.0
        extra_mass_total = 0.0
        ref_vector: tuple[float, float, float] | None = None
        is_comp = False
        comp_ax: float | None = None
        comp_lat: float | None = None
        comp_ang: float | None = None
        comp_area = 0.0

        if isinstance(seg, BendSegment):
            calc_k, calc_sif = compute_bend_factors(section, seg.radius)
            flex_k = (
                seg.flexibility_factor_override
                if seg.flexibility_factor_override is not None
                else calc_k
            )
            sif = seg.sif_override if seg.sif_override is not None else calc_sif
            arc_pts, ref_vector = _discretize_bend_points(p1, p2, seg, bend_subdivisions)

            # Build node indices for arc
            arc_indices: list[int] = [source_node_to_mesh_index[seg.start_node_id]]
            for k_idx in range(1, len(arc_pts) - 1):
                c = arc_pts[k_idx]
                nid = f"{seg.id}_b{k_idx}"
                arc_indices.append(_add_node(nid, (float(c[0]), float(c[1]), float(c[2]))))
            arc_indices.append(source_node_to_mesh_index[seg.end_node_id])

            # Map any parametric supports on the bend to the closest arc node
            for s_val, sup_id in seg_supports.get(seg.id, []):
                nearest = round(s_val * (len(arc_indices) - 1))
                parametric_support_node[sup_id] = arc_indices[nearest]

            node_chain = arc_indices
        else:
            if isinstance(seg, RigidComponentSegment):
                stiff_mult = seg.stiffness_multiplier
                extra_mass_total = seg.mass_kg
            elif isinstance(seg, CompensatorSegment):
                is_comp = True
                comp_ax = seg.axial_stiffness
                comp_lat = seg.lateral_stiffness
                comp_ang = seg.angular_stiffness
                comp_area = seg.effective_area_m2

            span_len = float(np.linalg.norm(p2 - p1))
            if span_len < 1e-12:
                raise ValueError(f"Segment '{seg.id}' has zero length.")

            n_uniform = 1 if is_comp else max(1, math.ceil(span_len / max_element_length))
            s_points: list[tuple[float, str | None]] = [
                (i / n_uniform, None) for i in range(1, n_uniform)
            ]

            for s_val, sup_id in seg_supports.get(seg.id, []):
                if s_val <= 1e-9:
                    parametric_support_node[sup_id] = source_node_to_mesh_index[seg.start_node_id]
                elif s_val >= 1.0 - 1e-9:
                    parametric_support_node[sup_id] = source_node_to_mesh_index[seg.end_node_id]
                else:
                    s_points.append((s_val, sup_id))

            s_points.sort(key=lambda item: item[0])

            # Merge nearly coincident s points, keeping support labels
            merged: list[tuple[float, list[str]]] = []
            for s_val, sup_id in s_points:
                if merged and abs(s_val - merged[-1][0]) < 1e-6:
                    if sup_id is not None:
                        merged[-1][1].append(sup_id)
                else:
                    merged.append((s_val, [sup_id] if sup_id is not None else []))

            node_chain = [source_node_to_mesh_index[seg.start_node_id]]
            for k_idx, (s_val, sup_ids) in enumerate(merged, start=1):
                c = p1 + s_val * (p2 - p1)
                nid = f"{seg.id}_n{k_idx}"
                idx = _add_node(nid, (float(c[0]), float(c[1]), float(c[2])))
                node_chain.append(idx)
                for sid in sup_ids:
                    parametric_support_node[sid] = idx
            node_chain.append(source_node_to_mesh_index[seg.end_node_id])

        n_elems = len(node_chain) - 1
        seg_elem_indices: list[int] = []
        for local_i in range(n_elems):
            ni = node_chain[local_i]
            nj = node_chain[local_i + 1]
            pi = np.array(mesh_nodes[ni].coords, dtype=float)
            pj = np.array(mesh_nodes[nj].coords, dtype=float)
            elem_len = float(np.linalg.norm(pj - pi))
            elem_idx = len(mesh_elements)
            elem_id = f"{seg.id}_e{local_i}"
            mesh_elements.append(
                MeshElement(
                    id=elem_id,
                    index=elem_idx,
                    segment_id=seg.id,
                    node_i=ni,
                    node_j=nj,
                    section_id=seg.section_id,
                    material_id=seg.material_id,
                    fluid_id=seg.fluid_id,
                    insulation_id=seg.insulation_id,
                    length=elem_len,
                    flexibility_factor=flex_k,
                    sif=sif,
                    mass_per_length_kg_m=m_total,
                    pipe_mass_per_length_kg_m=m_pipe,
                    fluid_mass_per_length_kg_m=m_fluid,
                    insulation_mass_per_length_kg_m=m_ins,
                    extra_point_mass_kg=extra_mass_total / n_elems,
                    ref_vector=ref_vector,
                    stiffness_multiplier=stiff_mult,
                    is_compensator=is_comp,
                    axial_stiffness_n_m=comp_ax,
                    lateral_stiffness_n_m=comp_lat,
                    angular_stiffness_nm_rad=comp_ang,
                    effective_area_m2=comp_area,
                )
            )
            seg_elem_indices.append(elem_idx)

        element_groups[f"SEG_{seg.id}"] = seg_elem_indices

    # Map supports to mesh node indices
    mesh_supports: list[MeshSupport] = []
    for sup in project.supports:
        if sup.node_id is not None:
            n_idx = source_node_to_mesh_index[sup.node_id]
        else:
            n_idx = parametric_support_node[sup.id]
        mesh_supports.append(
            MeshSupport(
                support_id=sup.id,
                node_index=n_idx,
                node_id=mesh_nodes[n_idx].id,
                restraints=sup.restraints,
                friction_mu=sup.friction_mu,
            )
        )
        node_groups[f"SUP_{sup.id}"] = [n_idx]

    return FEMesh(
        nodes=mesh_nodes,
        elements=mesh_elements,
        supports=mesh_supports,
        node_index_by_id=node_index_by_id,
        source_node_to_mesh_index=source_node_to_mesh_index,
        element_groups=element_groups,
        node_groups=node_groups,
    )
