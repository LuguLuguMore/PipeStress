"""Shared helpers for transient load cases: water hammer and startup/shutdown."""

from __future__ import annotations

import numpy as np

from pipestress.catalog import CatalogStore, PipeSection
from pipestress.meshing import FEMesh, MeshElement
from pipestress.model import (
    PipingProject,
    SnowLoadCase,
    StartupShutdownLoadCase,
    WaterHammerLoadCase,
    WindLoadCase,
)

DEFAULT_FLUID_DENSITY_KG_M3 = 1000.0


def compute_joukowsky_pressure_pa(
    lc: WaterHammerLoadCase,
    fluid_density_kg_m3: float,
) -> float:
    """Return surge pressure [Pa]: explicit override if set, else Joukowsky rho * c * dv."""
    if lc.surge_pressure_pa is not None:
        return float(lc.surge_pressure_pa)
    return float(fluid_density_kg_m3 * lc.wave_speed_mps * lc.delta_velocity_mps)


def compute_water_hammer_nodal_forces(
    project: PipingProject,
    mesh: FEMesh,
    catalog: CatalogStore,
    lc: WaterHammerLoadCase,
) -> dict[int, np.ndarray]:
    """Compute unbalanced global nodal thrust vectors [N] for a water hammer load case.

    For each beam element with unit tangent t_hat (node_i -> node_j) and surge thrust
    F0 = daf * dp * A_inner:
      - incoming end (node_j) receives +t_hat * F0
      - outgoing end (node_i) receives -t_hat * F0
    At collinear interior nodes of identical cross-section/fluid, forces cancel to zero;
    unbalanced thrusts naturally appear at bends, reducers, tees, and dead-ends.
    """
    node_coords = [np.array(n.coords, dtype=float) for n in mesh.nodes]
    forces: dict[int, np.ndarray] = {}

    for elem in mesh.elements:
        sec = catalog.get_section(elem.section_id)
        if elem.fluid_id is not None:
            rho = catalog.get_fluid(elem.fluid_id).density_at(project.ref_temperature_c)
        else:
            rho = DEFAULT_FLUID_DENSITY_KG_M3

        dp = compute_joukowsky_pressure_pa(lc, rho)
        f0 = lc.daf * dp * sec.inner_area_m2

        delta = node_coords[elem.node_j] - node_coords[elem.node_i]
        length = float(np.linalg.norm(delta))
        if length < 1e-12:
            continue
        t_hat = delta / length
        vec = f0 * t_hat

        forces[elem.node_i] = forces.get(elem.node_i, np.zeros(3, dtype=float)) - vec
        forces[elem.node_j] = forces.get(elem.node_j, np.zeros(3, dtype=float)) + vec

    allowed: set[int] | None = None
    if lc.target_node_ids is not None:
        allowed = {mesh.source_node_to_mesh_index[nid] for nid in lc.target_node_ids}

    return {
        n_idx: f_vec
        for n_idx, f_vec in forces.items()
        if (allowed is None or n_idx in allowed) and float(np.linalg.norm(f_vec)) >= 1e-3
    }


def startup_shutdown_temperatures(lc: StartupShutdownLoadCase) -> tuple[float, float]:
    """Return (t_ref_c, t_op_c) for a startup/shutdown/cycle load case."""
    if lc.mode == "shutdown":
        return lc.t_max_c, lc.t_min_c
    return lc.t_min_c, lc.t_max_c


def compute_wind_element_load(
    mesh: FEMesh,
    elem: MeshElement,
    sec: PipeSection,
    lc: WindLoadCase,
) -> np.ndarray:
    """Global distributed wind line load [N/m] on an element per EN 1991-1-4."""
    d_vec = np.array(lc.direction, dtype=float)
    d_norm = float(np.linalg.norm(d_vec))
    if d_norm < 1e-12 or lc.dynamic_pressure_pa <= 0.0:
        return np.zeros(3, dtype=float)
    dir_hat = d_vec / d_norm

    p_i = np.array(mesh.nodes[elem.node_i].coords, dtype=float)
    p_j = np.array(mesh.nodes[elem.node_j].coords, dtype=float)
    delta = p_j - p_i
    length = float(np.linalg.norm(delta))
    if length < 1e-12:
        return np.zeros(3, dtype=float)
    t_hat = delta / length
    sin_theta = float(np.linalg.norm(np.cross(dir_hat, t_hat)))
    if sin_theta < 1e-6:
        return np.zeros(3, dtype=float)

    horiz_ratio = float(np.hypot(delta[0], delta[1])) / length
    if lc.projected_height_m is not None and horiz_ratio >= 0.5:
        d_proj = lc.projected_height_m
    else:
        d_proj = sec.casing_outer_diameter_m or sec.outer_diameter_m

    q_mag = lc.dynamic_pressure_pa * lc.drag_coeff * d_proj * sin_theta
    return q_mag * dir_hat


def compute_snow_element_load(
    mesh: FEMesh,
    elem: MeshElement,
    lc: SnowLoadCase,
) -> np.ndarray:
    """Global distributed snow line load [N/m] on horizontal elements per EN 1991-1-3."""
    if lc.snow_load_pa <= 0.0:
        return np.zeros(3, dtype=float)
    d_vec = np.array(lc.direction, dtype=float)
    d_norm = float(np.linalg.norm(d_vec))
    if d_norm < 1e-12:
        return np.zeros(3, dtype=float)
    dir_hat = d_vec / d_norm

    p_i = np.array(mesh.nodes[elem.node_i].coords, dtype=float)
    p_j = np.array(mesh.nodes[elem.node_j].coords, dtype=float)
    delta = p_j - p_i
    length = float(np.linalg.norm(delta))
    if length < 1e-12:
        return np.zeros(3, dtype=float)
    horiz_ratio = float(np.hypot(delta[0], delta[1])) / length
    if horiz_ratio < 0.5:
        return np.zeros(3, dtype=float)

    q_mag = lc.snow_load_pa * lc.tributary_width_m * horiz_ratio
    return q_mag * dir_hat


def compute_compensator_pressure_thrust(
    mesh: FEMesh,
    pressure_pa: float,
) -> dict[int, np.ndarray]:
    """Outward axial bellows pressure thrust [N] at compensator end nodes: F = p_i * A_eff."""
    if pressure_pa <= 0.0:
        return {}
    forces: dict[int, np.ndarray] = {}
    for elem in mesh.elements:
        if not elem.is_compensator or elem.effective_area_m2 <= 0.0:
            continue
        p_i = np.array(mesh.nodes[elem.node_i].coords, dtype=float)
        p_j = np.array(mesh.nodes[elem.node_j].coords, dtype=float)
        delta = p_j - p_i
        length = float(np.linalg.norm(delta))
        if length < 1e-12:
            continue
        t_hat = delta / length
        vec = (pressure_pa * elem.effective_area_m2) * t_hat
        forces[elem.node_i] = forces.get(elem.node_i, np.zeros(3, dtype=float)) - vec
        forces[elem.node_j] = forces.get(elem.node_j, np.zeros(3, dtype=float)) + vec
    return {k: v for k, v in forces.items() if float(np.linalg.norm(v)) >= 1e-3}


def compensator_equivalent_section(
    elem: MeshElement,
    e_mod: float,
) -> tuple[float, float, float, float]:
    """Return (A_eq, Iy_eq, Iz_eq, J_eq) giving exact axial & angular bellows stiffness."""
    length = max(elem.length, 1e-6)
    e_safe = max(e_mod, 1.0)
    k_ax = elem.axial_stiffness_n_m or 1e5
    k_ang = elem.angular_stiffness_nm_rad or 1e4
    a_eq = k_ax * length / e_safe
    iy_eq = k_ang * length / e_safe
    iz_eq = iy_eq
    j_eq = 2.0 * iy_eq
    return a_eq, iy_eq, iz_eq, j_eq
