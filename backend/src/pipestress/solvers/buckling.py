"""Linear eigenvalue buckling analysis (K_E * phi = -lambda * K_G(N) * phi)."""

from __future__ import annotations

import math

import numpy as np
from scipy.linalg import eigh
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import eigsh

from pipestress.catalog import CatalogStore
from pipestress.meshing import FEMesh
from pipestress.model import (
    BucklingModeInfo,
    LoadCaseResult,
    PipingProject,
    SeismicSpectrumLoadCase,
    StartupShutdownLoadCase,
    ThermalLoadCase,
)

from .transient_loads import compensator_equivalent_section, startup_shutdown_temperatures

DOF_PER_NODE = 6
MIN_COMPRESSION_N = 100.0
_DENSE_THRESHOLD = 240


def _element_rotation_matrix(
    p_i: np.ndarray,
    p_j: np.ndarray,
    ref_vector: tuple[float, float, float] | None,
) -> tuple[np.ndarray, float]:
    delta = p_j - p_i
    length = float(np.linalg.norm(delta))
    if length < 1e-12:
        raise ValueError("Zero-length beam element encountered.")
    e_x = delta / length
    if ref_vector is not None:
        v_ref = np.array(ref_vector, dtype=float)
        v_norm = float(np.linalg.norm(v_ref))
        v_ref = v_ref / v_norm if v_norm > 1e-12 else np.array([0.0, 0.0, 1.0], dtype=float)
    else:
        v_ref = np.array([0.0, 0.0, 1.0], dtype=float)
    if abs(float(np.dot(e_x, v_ref))) > 0.99:
        v_ref = np.array([1.0, 0.0, 0.0], dtype=float)
    e_y = np.cross(v_ref, e_x)
    e_y = e_y / float(np.linalg.norm(e_y))
    e_z = np.cross(e_x, e_y)
    return np.vstack([e_x, e_y, e_z]), length


def _transform_12(r_mat: np.ndarray) -> np.ndarray:
    t_mat = np.zeros((12, 12), dtype=float)
    for block in range(4):
        sl = slice(block * 3, (block + 1) * 3)
        t_mat[sl, sl] = r_mat
    return t_mat


def _timoshenko_local_stiffness(
    length: float,
    e_mod: float,
    g_mod: float,
    area: float,
    iy: float,
    iz: float,
    j_tors: float,
    kappa: float,
) -> np.ndarray:
    k_loc = np.zeros((12, 12), dtype=float)
    l2 = length * length
    l3 = l2 * length

    k_ax = e_mod * area / length
    k_loc[0, 0] = k_ax
    k_loc[0, 6] = -k_ax
    k_loc[6, 0] = -k_ax
    k_loc[6, 6] = k_ax

    k_tor = g_mod * j_tors / length
    k_loc[3, 3] = k_tor
    k_loc[3, 9] = -k_tor
    k_loc[9, 3] = -k_tor
    k_loc[9, 9] = k_tor

    phi_y = (12.0 * e_mod * iz) / (kappa * g_mod * area * l2)
    cy = (e_mod * iz) / (l3 * (1.0 + phi_y))
    k_xy = cy * np.array(
        [
            [12.0, 6.0 * length, -12.0, 6.0 * length],
            [6.0 * length, (4.0 + phi_y) * l2, -6.0 * length, (2.0 - phi_y) * l2],
            [-12.0, -6.0 * length, 12.0, -6.0 * length],
            [6.0 * length, (2.0 - phi_y) * l2, -6.0 * length, (4.0 + phi_y) * l2],
        ],
        dtype=float,
    )
    idx_xy = [1, 5, 7, 11]
    k_loc[np.ix_(idx_xy, idx_xy)] = k_xy

    phi_z = (12.0 * e_mod * iy) / (kappa * g_mod * area * l2)
    cz = (e_mod * iy) / (l3 * (1.0 + phi_z))
    k_xz = cz * np.array(
        [
            [12.0, -6.0 * length, -12.0, -6.0 * length],
            [-6.0 * length, (4.0 + phi_z) * l2, 6.0 * length, (2.0 - phi_z) * l2],
            [-12.0, 6.0 * length, 12.0, 6.0 * length],
            [-6.0 * length, (2.0 - phi_z) * l2, 6.0 * length, (4.0 + phi_z) * l2],
        ],
        dtype=float,
    )
    idx_xz = [2, 4, 8, 10]
    k_loc[np.ix_(idx_xz, idx_xz)] = k_xz
    return k_loc


def _geometric_stiffness_local(length: float, axial_force_n: float) -> np.ndarray:
    """Consistent 12x12 geometric stiffness matrix K_G(N).

    Sign convention: axial_force_n > 0 is tension (stiffening), < 0 is compression (softening).
    """
    k_g = np.zeros((12, 12), dtype=float)
    if abs(axial_force_n) < 1e-9:
        return k_g
    l2 = length * length
    fac = axial_force_n / (30.0 * length)

    # Local x-y bending (v' = +rz)
    g_xy = fac * np.array(
        [
            [36.0, 3.0 * length, -36.0, 3.0 * length],
            [3.0 * length, 4.0 * l2, -3.0 * length, -l2],
            [-36.0, -3.0 * length, 36.0, -3.0 * length],
            [3.0 * length, -l2, -3.0 * length, 4.0 * l2],
        ],
        dtype=float,
    )
    idx_xy = [1, 5, 7, 11]
    k_g[np.ix_(idx_xy, idx_xy)] = g_xy

    # Local x-z bending (w' = -ry)
    g_xz = fac * np.array(
        [
            [36.0, -3.0 * length, -36.0, -3.0 * length],
            [-3.0 * length, 4.0 * l2, 3.0 * length, -l2],
            [-36.0, 3.0 * length, 36.0, 3.0 * length],
            [-3.0 * length, -l2, 3.0 * length, 4.0 * l2],
        ],
        dtype=float,
    )
    idx_xz = [2, 4, 8, 10]
    k_g[np.ix_(idx_xz, idx_xz)] = g_xz
    return k_g


def _assemble_elastic_stiffness(
    project: PipingProject,
    mesh: FEMesh,
    catalog: CatalogStore,
    eval_temp_c: float,
) -> tuple[np.ndarray | object, np.ndarray, list[tuple[np.ndarray, float, np.ndarray]]]:
    n_dofs = len(mesh.nodes) * DOF_PER_NODE
    node_coords = [np.array(n.coords, dtype=float) for n in mesh.nodes]

    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []
    elem_geom_cache: list[tuple[np.ndarray, float, np.ndarray]] = []

    for elem in mesh.elements:
        section = catalog.get_section(elem.section_id)
        mat = catalog.get_material(elem.material_id)
        e_ref = mat.E_at(project.ref_temperature_c)
        r_mat, length = _element_rotation_matrix(
            node_coords[elem.node_i], node_coords[elem.node_j], elem.ref_vector
        )
        t_mat = _transform_12(r_mat)

        if elem.is_compensator:
            a_eq, iy_eq, iz_eq, j_eq = compensator_equivalent_section(elem, e_ref)
            g_ref = e_ref / (2.0 * (1.0 + mat.poisson))
            k_loc = _timoshenko_local_stiffness(length, e_ref, g_ref, a_eq, iy_eq, iz_eq, j_eq, 1e4)
        else:
            e_mod = mat.E_at(eval_temp_c) * elem.stiffness_multiplier
            g_mod = mat.G_at(eval_temp_c) * elem.stiffness_multiplier
            iy_eff = section.Iy_m4 / elem.flexibility_factor
            iz_eff = section.Iz_m4 / elem.flexibility_factor
            kappa = section.shear_factor(mat.poisson)
            k_loc = _timoshenko_local_stiffness(
                length, e_mod, g_mod, section.area_m2, iy_eff, iz_eff, section.J_m4, kappa
            )

        k_glob = t_mat.T @ k_loc @ t_mat
        dofs = np.array(
            [
                *(elem.node_i * DOF_PER_NODE + k for k in range(DOF_PER_NODE)),
                *(elem.node_j * DOF_PER_NODE + k for k in range(DOF_PER_NODE)),
            ],
            dtype=int,
        )
        r_idx, c_idx = np.meshgrid(dofs, dofs, indexing="ij")
        rows.extend(r_idx.ravel().tolist())
        cols.extend(c_idx.ravel().tolist())
        vals.extend(k_glob.ravel().tolist())
        elem_geom_cache.append((t_mat, length, dofs))

    rigid_dofs: set[int] = set()
    for sup in mesh.supports:
        for local_d, spec in enumerate(sup.restraints.as_tuple()):
            gdof = sup.node_index * DOF_PER_NODE + local_d
            if spec.kind in ("rigid", "unilateral"):
                rigid_dofs.add(gdof)
            elif spec.kind == "spring":
                assert spec.stiffness is not None
                rows.append(gdof)
                cols.append(gdof)
                vals.append(spec.stiffness)

    k_global = coo_matrix((vals, (rows, cols)), shape=(n_dofs, n_dofs)).tocsr()
    free_mask = np.ones(n_dofs, dtype=bool)
    if rigid_dofs:
        free_mask[sorted(rigid_dofs)] = False
    free_idx = np.arange(n_dofs, dtype=int)[free_mask]
    k_ff = k_global[free_idx, :][:, free_idx]
    return k_ff, free_idx, elem_geom_cache


def compute_buckling_modes(
    project: PipingProject,
    mesh: FEMesh,
    lc_results: dict[str, LoadCaseResult],
    catalog: CatalogStore,
    n_modes: int = 3,
) -> dict[str, list[BucklingModeInfo]]:
    """Compute linear buckling eigenvalues and mode shapes for load cases with compression."""
    lc_map = {lc.id: lc for lc in project.load_cases}
    n_dofs = len(mesh.nodes) * DOF_PER_NODE
    out: dict[str, list[BucklingModeInfo]] = {}

    k_cache: dict[float, tuple[object, np.ndarray, list[tuple[np.ndarray, float, np.ndarray]]]] = {}

    for lc_id, lc_res in lc_results.items():
        lc = lc_map.get(lc_id)
        if lc is None or isinstance(lc, SeismicSpectrumLoadCase):
            continue

        # Check for significant compressive axial force in any non-compensator element
        elem_axial = [
            0.5 * (ef.end_i.N + ef.end_j.N) for ef in lc_res.element_forces
        ]
        max_comp = max((-n for n in elem_axial), default=0.0)
        if max_comp <= MIN_COMPRESSION_N:
            continue

        if isinstance(lc, ThermalLoadCase):
            eval_temp = lc.operating_temperature_c
        elif isinstance(lc, StartupShutdownLoadCase):
            _, eval_temp = startup_shutdown_temperatures(lc)
        else:
            eval_temp = project.ref_temperature_c

        cache_key = round(eval_temp, 2)
        if cache_key not in k_cache:
            k_cache[cache_key] = _assemble_elastic_stiffness(project, mesh, catalog, eval_temp)
        k_ff, free_idx, elem_geom_cache = k_cache[cache_key]
        n_free = free_idx.size
        if n_free < 2:
            continue

        # Assemble B = -K_G(N)
        rows: list[int] = []
        cols: list[int] = []
        vals: list[float] = []
        for idx, (t_mat, length, dofs) in enumerate(elem_geom_cache):
            n_ax = elem_axial[idx]
            if abs(n_ax) < 1e-6:
                continue
            kg_loc = _geometric_stiffness_local(length, n_ax)
            b_glob = -(t_mat.T @ kg_loc @ t_mat)
            r_idx, c_idx = np.meshgrid(dofs, dofs, indexing="ij")
            rows.extend(r_idx.ravel().tolist())
            cols.extend(c_idx.ravel().tolist())
            vals.extend(b_glob.ravel().tolist())

        if not vals:
            continue

        b_global = coo_matrix((vals, (rows, cols)), shape=(n_dofs, n_dofs)).tocsr()
        b_ff = b_global[free_idx, :][:, free_idx]

        try:
            if n_free <= _DENSE_THRESHOLD:
                k_dense = k_ff.toarray()  # type: ignore[union-attr]
                b_dense = b_ff.toarray()
                k_sym = 0.5 * (k_dense + k_dense.T)
                b_sym = 0.5 * (b_dense + b_dense.T)
                eigvals, eigvecs = eigh(b_sym, k_sym)
            else:
                k_req = min(max(n_modes * 2, n_modes), n_free - 2)
                eigvals, eigvecs = eigsh(b_ff, k=k_req, M=k_ff, which="LA")
        except Exception:
            continue

        # Keep largest positive mu = 1 / lambda (smallest positive buckling load factors)
        pos_pairs = [
            (float(eigvals[i]), i) for i in range(eigvals.size) if float(eigvals[i]) > 1e-9
        ]
        pos_pairs.sort(key=lambda p: p[0], reverse=True)
        if not pos_pairs:
            continue

        modes: list[BucklingModeInfo] = []
        for rank, (mu, col_idx) in enumerate(pos_pairs[:n_modes], start=1):
            lam = 1.0 / mu
            if not math.isfinite(lam) or lam <= 0.0:
                continue
            u_full = np.zeros(n_dofs, dtype=float)
            u_full[free_idx] = eigvecs[:, col_idx]

            # Normalize 3D translational mode shape to max magnitude 1.0
            max_mag = 0.0
            raw_shapes: dict[str, tuple[float, float, float]] = {}
            for node in mesh.nodes:
                base = node.index * DOF_PER_NODE
                ux, uy, uz = float(u_full[base]), float(u_full[base + 1]), float(u_full[base + 2])
                mag = math.sqrt(ux * ux + uy * uy + uz * uz)
                max_mag = max(max_mag, mag)
                raw_shapes[node.id] = (ux, uy, uz)
            scale = 1.0 / max_mag if max_mag > 1e-12 else 0.0
            norm_shapes = {
                nid: (v[0] * scale, v[1] * scale, v[2] * scale) for nid, v in raw_shapes.items()
            }

            modes.append(
                BucklingModeInfo(
                    mode_number=rank,
                    load_case_id=lc_id,
                    load_factor=round(lam, 4),
                    critical_force_n=round(lam * max_comp, 2),
                    max_compression_n=round(max_comp, 2),
                    mode_shape=norm_shapes,
                )
            )

        if modes:
            out[lc_id] = modes

    return out
