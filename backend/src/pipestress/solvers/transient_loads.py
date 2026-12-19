"""Shared helpers for transient load cases: water hammer and startup/shutdown."""

from __future__ import annotations

import numpy as np

from pipestress.catalog import CatalogStore
from pipestress.meshing import FEMesh
from pipestress.model import PipingProject, StartupShutdownLoadCase, WaterHammerLoadCase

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
