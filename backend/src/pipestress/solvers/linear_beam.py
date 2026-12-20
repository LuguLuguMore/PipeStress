"""Fast 3D Timoshenko beam solver using NumPy and SciPy sparse linear algebra."""

from __future__ import annotations

import math

import numpy as np
from scipy.linalg import eigh
from scipy.sparse import coo_matrix, csr_matrix
from scipy.sparse.linalg import eigsh, spsolve

from pipestress.catalog import CatalogStore
from pipestress.codes.ec8_spectrum import ec8_type1_accel_mps2
from pipestress.meshing import FEMesh, MeshElement
from pipestress.model import (
    ElementEndForces,
    ElementInternalForces,
    GravityLoadCase,
    LoadCase,
    LoadCaseResult,
    LoadCombination,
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

from .buckling import compute_buckling_modes
from .transient_loads import (
    compensator_equivalent_section,
    compute_compensator_pressure_thrust,
    compute_snow_element_load,
    compute_water_hammer_nodal_forces,
    compute_wind_element_load,
    startup_shutdown_temperatures,
)

G_STD = 9.80665
DOF_PER_NODE = 6


def _element_rotation_matrix(
    p_i: np.ndarray,
    p_j: np.ndarray,
    ref_vector: tuple[float, float, float] | None,
) -> tuple[np.ndarray, float]:
    """Return 3x3 direction cosine matrix R (rows = local axes e_x, e_y, e_z) and length L.

    Right-handed local triad satisfies e_x x e_y = e_z and det(R) = +1.
    For a horizontal beam along +X with default ref=(0, 0, 1):
        e_x = (1, 0, 0), e_y = (0, 1, 0), e_z = (0, 0, 1).
    """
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
    r_mat = np.vstack([e_x, e_y, e_z])
    return r_mat, length


def _transform_12(r_mat: np.ndarray) -> np.ndarray:
    """Build 12x12 transformation matrix T such that u_local = T @ u_global."""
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
    """Build 12x12 local 3D Timoshenko beam stiffness matrix.

    DOF ordering: [u1, v1, w1, rx1, ry1, rz1, u2, v2, w2, rx2, ry2, rz2].
    - x-y bending (v, rz): v' = +rz
    - x-z bending (w, ry): w' = -ry (opposite off-diagonal coupling sign)
    """
    k_loc = np.zeros((12, 12), dtype=float)
    l2 = length * length
    l3 = l2 * length

    # Axial (u1=0, u2=6)
    k_ax = e_mod * area / length
    k_loc[0, 0] = k_ax
    k_loc[0, 6] = -k_ax
    k_loc[6, 0] = -k_ax
    k_loc[6, 6] = k_ax

    # Torsion (rx1=3, rx2=9)
    k_tor = g_mod * j_tors / length
    k_loc[3, 3] = k_tor
    k_loc[3, 9] = -k_tor
    k_loc[9, 3] = -k_tor
    k_loc[9, 9] = k_tor

    # Bending in local x-y plane (v1=1, rz1=5, v2=7, rz2=11) — uses Iz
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

    # Bending in local x-z plane (w1=2, ry1=4, w2=8, ry2=10) — uses Iy
    # Right-hand rule: w' = -ry => opposite signs on coupling terms vs x-y plane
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


def _distributed_load_local(length: float, q_loc: np.ndarray) -> np.ndarray:
    """Equivalent consistent nodal force vector in local axes for uniform load (qx, qy, qz)."""
    qx, qy, qz = float(q_loc[0]), float(q_loc[1]), float(q_loc[2])
    l2 = length * length
    return np.array(
        [
            0.5 * qx * length,
            0.5 * qy * length,
            0.5 * qz * length,
            0.0,
            -qz * l2 / 12.0,  # w' = -ry
            qy * l2 / 12.0,  # v' = +rz
            0.5 * qx * length,
            0.5 * qy * length,
            0.5 * qz * length,
            0.0,
            qz * l2 / 12.0,
            -qy * l2 / 12.0,
        ],
        dtype=float,
    )


def _thermal_load_local(f_th: float) -> np.ndarray:
    """Equivalent local nodal force vector for thermal strain (F_th = E * A * alpha * dT)."""
    f = np.zeros(12, dtype=float)
    f[0] = -f_th
    f[6] = f_th
    return f


def _combine_results(
    combo: LoadCombination,
    lc_results: dict[str, LoadCaseResult],
) -> LoadCaseResult:
    """Linearly superimpose LoadCaseResults according to combination factors."""
    first_res = next(iter(lc_results.values()))
    node_ids = list(first_res.displacements.keys())
    sup_ids = list(first_res.support_reactions.keys())
    n_elems = len(first_res.element_forces)

    disp_acc = {nid: np.zeros(6, dtype=float) for nid in node_ids}
    reac_acc = {sid: np.zeros(6, dtype=float) for sid in sup_ids}
    elem_i_acc = [np.zeros(6, dtype=float) for _ in range(n_elems)]
    elem_j_acc = [np.zeros(6, dtype=float) for _ in range(n_elems)]

    for lc_id, factor in combo.factors.items():
        res = lc_results[lc_id]
        for nid in node_ids:
            d = res.displacements[nid]
            disp_acc[nid] += factor * np.array([d.ux, d.uy, d.uz, d.rx, d.ry, d.rz])
        for sid in sup_ids:
            r = res.support_reactions[sid]
            reac_acc[sid] += factor * np.array([r.fx, r.fy, r.fz, r.mx, r.my, r.mz])
        for idx, ef in enumerate(res.element_forces):
            ei = ef.end_i
            ej = ef.end_j
            elem_i_acc[idx] += factor * np.array([ei.N, ei.Vy, ei.Vz, ei.T, ei.My, ei.Mz])
            elem_j_acc[idx] += factor * np.array([ej.N, ej.Vy, ej.Vz, ej.T, ej.My, ej.Mz])

    displacements: dict[str, NodalDisplacement] = {}
    max_disp = 0.0
    for nid, vec in disp_acc.items():
        displacements[nid] = NodalDisplacement(
            ux=float(vec[0]),
            uy=float(vec[1]),
            uz=float(vec[2]),
            rx=float(vec[3]),
            ry=float(vec[4]),
            rz=float(vec[5]),
        )
        max_disp = max(max_disp, float(np.linalg.norm(vec[:3])))

    support_reactions = {
        sid: SupportReaction(
            support_id=sid,
            node_id=first_res.support_reactions[sid].node_id,
            fx=float(vec[0]),
            fy=float(vec[1]),
            fz=float(vec[2]),
            mx=float(vec[3]),
            my=float(vec[4]),
            mz=float(vec[5]),
        )
        for sid, vec in reac_acc.items()
    }

    element_forces = [
        ElementInternalForces(
            element_id=first_res.element_forces[idx].element_id,
            segment_id=first_res.element_forces[idx].segment_id,
            node_i=first_res.element_forces[idx].node_i,
            node_j=first_res.element_forces[idx].node_j,
            end_i=ElementEndForces(
                N=float(elem_i_acc[idx][0]),
                Vy=float(elem_i_acc[idx][1]),
                Vz=float(elem_i_acc[idx][2]),
                T=float(elem_i_acc[idx][3]),
                My=float(elem_i_acc[idx][4]),
                Mz=float(elem_i_acc[idx][5]),
            ),
            end_j=ElementEndForces(
                N=float(elem_j_acc[idx][0]),
                Vy=float(elem_j_acc[idx][1]),
                Vz=float(elem_j_acc[idx][2]),
                T=float(elem_j_acc[idx][3]),
                My=float(elem_j_acc[idx][4]),
                Mz=float(elem_j_acc[idx][5]),
            ),
        )
        for idx in range(n_elems)
    ]

    return LoadCaseResult(
        load_case_id=combo.id,
        displacements=displacements,
        element_forces=element_forces,
        support_reactions=support_reactions,
        max_displacement_m=max_disp,
    )


class LinearBeamSolver:
    """Linear-static 3D Timoshenko beam solver with exact support reactions."""

    name = "linear_beam"

    def _element_mass_per_length(self, elem: MeshElement, lc: GravityLoadCase) -> float:
        m = 0.0
        if lc.include_pipe:
            m += elem.pipe_mass_per_length_kg_m
        if lc.include_fluid:
            m += elem.fluid_mass_per_length_kg_m
        if lc.include_insulation:
            m += elem.insulation_mass_per_length_kg_m
        return m

    def _solve_load_case(
        self,
        project: PipingProject,
        mesh: FEMesh,
        catalog: CatalogStore,
        lc: LoadCase,
        warnings: list[str],
    ) -> LoadCaseResult:
        n_nodes = len(mesh.nodes)
        n_dofs = n_nodes * DOF_PER_NODE

        # Evaluate elastic moduli at load-case temperature (or reference temperature)
        if isinstance(lc, ThermalLoadCase):
            eval_temp_c = lc.operating_temperature_c
        elif isinstance(lc, StartupShutdownLoadCase):
            _, eval_temp_c = startup_shutdown_temperatures(lc)
        else:
            eval_temp_c = project.ref_temperature_c

        rows: list[int] = []
        cols: list[int] = []
        vals: list[float] = []
        f_global = np.zeros(n_dofs, dtype=float)

        # Cached element data for post-processing recovery
        elem_cache: list[tuple[MeshElement, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []

        node_coords = [np.array(n.coords, dtype=float) for n in mesh.nodes]

        for elem in mesh.elements:
            section = catalog.get_section(elem.section_id)
            mat = catalog.get_material(elem.material_id)

            e_mod = mat.E_at(eval_temp_c) * elem.stiffness_multiplier
            g_mod = mat.G_at(eval_temp_c) * elem.stiffness_multiplier
            if elem.is_compensator:
                area, iy_eff, iz_eff, j_tors = compensator_equivalent_section(elem, e_mod)
                kappa = 1.0e4
            else:
                area = section.area_m2
                iy_eff = section.Iy_m4 / elem.flexibility_factor
                iz_eff = section.Iz_m4 / elem.flexibility_factor
                j_tors = section.J_m4
                kappa = section.shear_factor(mat.poisson)

            r_mat, length = _element_rotation_matrix(
                node_coords[elem.node_i], node_coords[elem.node_j], elem.ref_vector
            )
            t_mat = _transform_12(r_mat)
            k_loc = _timoshenko_local_stiffness(
                length, e_mod, g_mod, area, iy_eff, iz_eff, j_tors, kappa
            )
            k_glob = t_mat.T @ k_loc @ t_mat

            dofs = np.array(
                [
                    *(elem.node_i * DOF_PER_NODE + d for d in range(DOF_PER_NODE)),
                    *(elem.node_j * DOF_PER_NODE + d for d in range(DOF_PER_NODE)),
                ],
                dtype=int,
            )

            # Assemble global stiffness triplets
            r_idx, c_idx = np.meshgrid(dofs, dofs, indexing="ij")
            rows.extend(r_idx.ravel().tolist())
            cols.extend(c_idx.ravel().tolist())
            vals.extend(k_glob.ravel().tolist())

            # Element equivalent nodal load vectors (local)
            f_loc_dist = np.zeros(12, dtype=float)
            f_loc_th = np.zeros(12, dtype=float)

            if isinstance(lc, GravityLoadCase):
                m_lin = self._element_mass_per_length(elem, lc)
                g_vec = np.array(project.gravity, dtype=float) * lc.scale
                q_glob = m_lin * g_vec
                q_loc = r_mat @ q_glob
                f_loc_dist = _distributed_load_local(length, q_loc)
                if elem.extra_point_mass_kg > 0.0:
                    half_f = 0.5 * elem.extra_point_mass_kg * g_vec
                    f_global[dofs[:3]] += half_f
                    f_global[dofs[6:9]] += half_f
            elif isinstance(lc, SeismicStaticLoadCase):
                a_vec = np.array(lc.accel_g, dtype=float) * G_STD
                q_glob = elem.mass_per_length_kg_m * a_vec
                q_loc = r_mat @ q_glob
                f_loc_dist = _distributed_load_local(length, q_loc)
                if elem.extra_point_mass_kg > 0.0:
                    half_f = 0.5 * elem.extra_point_mass_kg * a_vec
                    f_global[dofs[:3]] += half_f
                    f_global[dofs[6:9]] += half_f
            elif isinstance(lc, ThermalLoadCase):
                if not elem.is_compensator:
                    t_def = project.ref_temperature_c
                    t_ref = lc.ref_temperature_c if lc.ref_temperature_c is not None else t_def
                    t_op = lc.operating_temperature_c
                    eps_th = (
                        mat.alpha_at(t_op) * (t_op - t_def)
                        - mat.alpha_at(t_ref) * (t_ref - t_def)
                    )
                    f_th = e_mod * area * eps_th
                    f_loc_th = _thermal_load_local(f_th)
            elif isinstance(lc, StartupShutdownLoadCase):
                if not elem.is_compensator:
                    t_def = project.ref_temperature_c
                    t_ref, t_op = startup_shutdown_temperatures(lc)
                    eps_th = (
                        mat.alpha_at(t_op) * (t_op - t_def)
                        - mat.alpha_at(t_ref) * (t_ref - t_def)
                    )
                    f_th = e_mod * area * eps_th
                    f_loc_th = _thermal_load_local(f_th)
            elif isinstance(lc, WindLoadCase):
                q_glob = compute_wind_element_load(mesh, elem, section, lc)
                if float(np.linalg.norm(q_glob)) > 1e-9:
                    q_loc = r_mat @ q_glob
                    f_loc_dist = _distributed_load_local(length, q_loc)
            elif isinstance(lc, SnowLoadCase):
                q_glob = compute_snow_element_load(mesh, elem, lc)
                if float(np.linalg.norm(q_glob)) > 1e-9:
                    q_loc = r_mat @ q_glob
                    f_loc_dist = _distributed_load_local(length, q_loc)

            f_elem_glob = t_mat.T @ (f_loc_dist + f_loc_th)
            f_global[dofs] += f_elem_glob

            elem_cache.append((elem, t_mat, k_loc, f_loc_dist, f_loc_th))

        if isinstance(lc, PointLoadCase):
            for p_load in lc.loads:
                n_idx = mesh.source_node_to_mesh_index[p_load.node_id]
                base = n_idx * DOF_PER_NODE
                f_global[base : base + 3] += np.array(p_load.force, dtype=float)
                f_global[base + 3 : base + 6] += np.array(p_load.moment, dtype=float)
        elif isinstance(lc, WaterHammerLoadCase):
            wh_forces = compute_water_hammer_nodal_forces(project, mesh, catalog, lc)
            for n_idx, f_vec in wh_forces.items():
                base = n_idx * DOF_PER_NODE
                f_global[base : base + 3] += f_vec
        elif isinstance(lc, PressureLoadCase):
            pt_forces = compute_compensator_pressure_thrust(mesh, lc.internal_pressure_pa)
            if pt_forces:
                for n_idx, f_vec in pt_forces.items():
                    base = n_idx * DOF_PER_NODE
                    f_global[base : base + 3] += f_vec
            else:
                warnings.append(
                    f"PressureLoadCase '{lc.id}': axial Bourdon/pressure-thrust beam effects "
                    "not applied in LinearBeamSolver (handled in code checks / CodeAsterSolver)."
                )

        # Apply supports (rigid restraints and linear springs)
        rigid_dofs: set[int] = set()
        spring_stiffness: dict[int, float] = {}
        for sup in mesh.supports:
            specs = sup.restraints.as_tuple()
            for local_d, spec in enumerate(specs):
                gdof = sup.node_index * DOF_PER_NODE + local_d
                if spec.kind == "rigid":
                    rigid_dofs.add(gdof)
                elif spec.kind == "spring":
                    assert spec.stiffness is not None
                    rows.append(gdof)
                    cols.append(gdof)
                    vals.append(spec.stiffness)
                    spring_stiffness[gdof] = spring_stiffness.get(gdof, 0.0) + spec.stiffness
                elif spec.kind == "unilateral":
                    rigid_dofs.add(gdof)
                    warnings.append(
                        f"Support '{sup.support_id}' DOF {local_d} is 'unilateral'; "
                        "LinearBeamSolver treats it as rigid (use code_aster for lift-off)."
                    )
                elif spec.kind == "gap":
                    warnings.append(
                        f"Support '{sup.support_id}' DOF {local_d} is 'gap'; "
                        "LinearBeamSolver treats it as free (use code_aster for contact)."
                    )
            if sup.friction_mu > 0.0:
                warnings.append(
                    f"Support '{sup.support_id}' has friction_mu={sup.friction_mu}; "
                    "ignored in LinearBeamSolver (use code_aster for STAT_NON_LINE)."
                )

        k_global: csr_matrix = coo_matrix((vals, (rows, cols)), shape=(n_dofs, n_dofs)).tocsr()

        fixed_idx = np.array(sorted(rigid_dofs), dtype=int)
        all_idx = np.arange(n_dofs, dtype=int)
        free_mask = np.ones(n_dofs, dtype=bool)
        if fixed_idx.size > 0:
            free_mask[fixed_idx] = False
        free_idx = all_idx[free_mask]

        if free_idx.size == 0:
            u_global = np.zeros(n_dofs, dtype=float)
        else:
            k_ff = k_global[free_idx, :][:, free_idx]
            f_f = f_global[free_idx]
            u_f = spsolve(k_ff, f_f)
            if not np.all(np.isfinite(u_f)):
                raise ValueError(
                    "System stiffness matrix is singular or ill-conditioned. "
                    "Check that the piping model is adequately supported."
                )
            u_global = np.zeros(n_dofs, dtype=float)
            u_global[free_idx] = u_f

        # Exact global nodal reaction vector: R = K u - F_ext
        r_global = k_global @ u_global - f_global

        # Map nodal displacements
        displacements: dict[str, NodalDisplacement] = {}
        max_disp = 0.0
        for node in mesh.nodes:
            base = node.index * DOF_PER_NODE
            vec = u_global[base : base + DOF_PER_NODE]
            displacements[node.id] = NodalDisplacement(
                ux=float(vec[0]),
                uy=float(vec[1]),
                uz=float(vec[2]),
                rx=float(vec[3]),
                ry=float(vec[4]),
                rz=float(vec[5]),
            )
            max_disp = max(max_disp, float(np.linalg.norm(vec[:3])))

        # Map support reactions (exact rigid reactions + spring forces R = -k * u)
        support_reactions: dict[str, SupportReaction] = {}
        for sup in mesh.supports:
            r_vec = np.zeros(6, dtype=float)
            specs = sup.restraints.as_tuple()
            for local_d, spec in enumerate(specs):
                gdof = sup.node_index * DOF_PER_NODE + local_d
                if spec.kind in ("rigid", "unilateral"):
                    r_vec[local_d] = r_global[gdof]
                elif spec.kind == "spring":
                    assert spec.stiffness is not None
                    r_vec[local_d] = -spec.stiffness * u_global[gdof]
            support_reactions[sup.support_id] = SupportReaction(
                support_id=sup.support_id,
                node_id=sup.node_id,
                fx=float(r_vec[0]),
                fy=float(r_vec[1]),
                fz=float(r_vec[2]),
                mx=float(r_vec[3]),
                my=float(r_vec[4]),
                mz=float(r_vec[5]),
            )

        # Recover element internal end forces in local axes
        element_forces: list[ElementInternalForces] = []
        for elem, t_mat, k_loc, f_loc_dist, f_loc_th in elem_cache:
            dofs = np.array(
                [
                    *(elem.node_i * DOF_PER_NODE + d for d in range(DOF_PER_NODE)),
                    *(elem.node_j * DOF_PER_NODE + d for d in range(DOF_PER_NODE)),
                ],
                dtype=int,
            )
            u_loc = t_mat @ u_global[dofs]
            f_loc = k_loc @ u_loc - f_loc_dist - f_loc_th
            element_forces.append(
                ElementInternalForces(
                    element_id=elem.id,
                    segment_id=elem.segment_id,
                    node_i=mesh.nodes[elem.node_i].id,
                    node_j=mesh.nodes[elem.node_j].id,
                    end_i=ElementEndForces(
                        N=float(-f_loc[0]),
                        Vy=float(-f_loc[1]),
                        Vz=float(-f_loc[2]),
                        T=float(-f_loc[3]),
                        My=float(-f_loc[4]),
                        Mz=float(-f_loc[5]),
                    ),
                    end_j=ElementEndForces(
                        N=float(f_loc[6]),
                        Vy=float(f_loc[7]),
                        Vz=float(f_loc[8]),
                        T=float(f_loc[9]),
                        My=float(f_loc[10]),
                        Mz=float(f_loc[11]),
                    ),
                )
            )

        return LoadCaseResult(
            load_case_id=lc.id,
            displacements=displacements,
            element_forces=element_forces,
            support_reactions=support_reactions,
            max_displacement_m=max_disp,
        )

    def _assemble_mass_diag(self, mesh: FEMesh) -> np.ndarray:
        """Assemble lumped positive-definite global mass diagonal vector."""
        n_dofs = len(mesh.nodes) * DOF_PER_NODE
        m_diag = np.zeros(n_dofs, dtype=float)
        for elem in mesh.elements:
            m_elem = elem.mass_per_length_kg_m * elem.length + elem.extra_point_mass_kg
            m_half = 0.5 * m_elem
            i_rot = max(m_elem * elem.length * elem.length / 78.0, 1e-9)
            base_i = elem.node_i * DOF_PER_NODE
            base_j = elem.node_j * DOF_PER_NODE
            m_diag[base_i : base_i + 3] += m_half
            m_diag[base_j : base_j + 3] += m_half
            m_diag[base_i + 3 : base_i + 6] += i_rot
            m_diag[base_j + 3 : base_j + 6] += i_rot
        return np.maximum(m_diag, 1e-12)

    def _assemble_stiffness_for_modal(
        self,
        project: PipingProject,
        mesh: FEMesh,
        catalog: CatalogStore,
    ) -> tuple[
        csr_matrix,
        np.ndarray,
        np.ndarray,
        list[tuple[MeshElement, np.ndarray, np.ndarray]],
    ]:
        n_dofs = len(mesh.nodes) * DOF_PER_NODE
        eval_temp_c = project.ref_temperature_c
        node_coords = [np.array(n.coords, dtype=float) for n in mesh.nodes]

        rows: list[int] = []
        cols: list[int] = []
        vals: list[float] = []
        elem_cache: list[tuple[MeshElement, np.ndarray, np.ndarray]] = []

        for elem in mesh.elements:
            section = catalog.get_section(elem.section_id)
            mat = catalog.get_material(elem.material_id)
            e_mod = mat.E_at(eval_temp_c) * elem.stiffness_multiplier
            g_mod = mat.G_at(eval_temp_c) * elem.stiffness_multiplier
            iy_eff = section.Iy_m4 / elem.flexibility_factor
            iz_eff = section.Iz_m4 / elem.flexibility_factor
            kappa = section.shear_factor(mat.poisson)

            r_mat, length = _element_rotation_matrix(
                node_coords[elem.node_i], node_coords[elem.node_j], elem.ref_vector
            )
            t_mat = _transform_12(r_mat)
            k_loc = _timoshenko_local_stiffness(
                length, e_mod, g_mod, section.area_m2, iy_eff, iz_eff, section.J_m4, kappa
            )
            k_glob = t_mat.T @ k_loc @ t_mat

            dofs = np.array(
                [
                    *(elem.node_i * DOF_PER_NODE + d for d in range(DOF_PER_NODE)),
                    *(elem.node_j * DOF_PER_NODE + d for d in range(DOF_PER_NODE)),
                ],
                dtype=int,
            )
            r_idx, c_idx = np.meshgrid(dofs, dofs, indexing="ij")
            rows.extend(r_idx.ravel().tolist())
            cols.extend(c_idx.ravel().tolist())
            vals.extend(k_glob.ravel().tolist())
            elem_cache.append((elem, t_mat, k_loc))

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
        fixed_idx = np.array(sorted(rigid_dofs), dtype=int)
        all_idx = np.arange(n_dofs, dtype=int)
        free_mask = np.ones(n_dofs, dtype=bool)
        if fixed_idx.size > 0:
            free_mask[fixed_idx] = False
        free_idx = all_idx[free_mask]
        return k_global, free_idx, fixed_idx, elem_cache

    @staticmethod
    def _combine_modes(
        values: np.ndarray,
        omegas: np.ndarray,
        xi: float,
        rule: str,
    ) -> float:
        """Combine modal scalar responses using SRSS or Der Kiureghian CQC."""
        if values.size == 0:
            return 0.0
        if rule == "SRSS":
            return float(np.sqrt(np.sum(values * values)))
        # CQC correlation matrix
        n_m = values.size
        total = 0.0
        for i in range(n_m):
            for j in range(n_m):
                if i == j:
                    rho = 1.0
                else:
                    r = omegas[j] / omegas[i]
                    num = 8.0 * (xi * xi) * (1.0 + r) * (r**1.5)
                    den = ((1.0 - r * r) ** 2) + 4.0 * (xi * xi) * r * ((1.0 + r) ** 2)
                    rho = num / max(den, 1e-18)
                total += rho * values[i] * values[j]
        return float(math.sqrt(max(total, 0.0)))

    def _solve_seismic_spectrum(
        self,
        project: PipingProject,
        mesh: FEMesh,
        catalog: CatalogStore,
        lc: SeismicSpectrumLoadCase,
    ) -> tuple[LoadCaseResult, list[ModeInfo]]:
        n_nodes = len(mesh.nodes)
        n_dofs = n_nodes * DOF_PER_NODE
        k_global, free_idx, _, elem_cache = self._assemble_stiffness_for_modal(
            project, mesh, catalog
        )
        m_diag = self._assemble_mass_diag(mesh)
        m_ff_diag = m_diag[free_idx]
        n_free = free_idx.size
        if n_free == 0:
            raise ValueError("Cannot run modal analysis: model has zero free DOFs.")

        n_modes = min(lc.n_modes, n_free)
        k_ff = k_global[free_idx, :][:, free_idx]
        if n_free <= 600:
            m_ff_dense = np.diag(m_ff_diag)
            eigvals, eigvecs = eigh(k_ff.toarray(), m_ff_dense)
            eigvals = eigvals[:n_modes]
            eigvecs = eigvecs[:, :n_modes]
        else:
            m_ff_sp = csr_matrix((m_ff_diag, (np.arange(n_free), np.arange(n_free))))
            eigvals, eigvecs = eigsh(k_ff, k=n_modes, M=m_ff_sp, sigma=0.0, which="LM")
            order = np.argsort(eigvals)
            eigvals = eigvals[order]
            eigvecs = eigvecs[:, order]

        pos_mask = eigvals > 1e-6
        eigvals = eigvals[pos_mask]
        eigvecs = eigvecs[:, pos_mask]
        omegas = np.sqrt(eigvals)
        freqs = omegas / (2.0 * math.pi)
        n_valid = omegas.size

        # Mass-normalize eigenvectors: phi^T M phi = 1
        for m in range(n_valid):
            phi = eigvecs[:, m]
            gm = float(np.sum(phi * phi * m_ff_diag))
            if gm > 0.0:
                eigvecs[:, m] = phi / math.sqrt(gm)

        # Participation factors & effective mass %
        gammas = np.zeros((3, n_valid), dtype=float)
        modes: list[ModeInfo] = []
        tot_masses = np.zeros(3, dtype=float)
        for d in range(3):
            r_d = (free_idx % DOF_PER_NODE == d).astype(float)
            tot_masses[d] = float(np.sum(m_ff_diag * r_d))
            for m in range(n_valid):
                gammas[d, m] = float(np.sum(eigvecs[:, m] * m_ff_diag * r_d))

        for m in range(n_valid):
            f_hz = float(freqs[m])
            pct_x = 100.0 * (gammas[0, m] ** 2) / max(tot_masses[0], 1e-12)
            pct_y = 100.0 * (gammas[1, m] ** 2) / max(tot_masses[1], 1e-12)
            pct_z = 100.0 * (gammas[2, m] ** 2) / max(tot_masses[2], 1e-12)
            modes.append(
                ModeInfo(
                    mode_number=m + 1,
                    frequency_hz=f_hz,
                    period_s=1.0 / f_hz,
                    mass_eff_x_pct=float(pct_x),
                    mass_eff_y_pct=float(pct_y),
                    mass_eff_z_pct=float(pct_z),
                )
            )

        # Spectral displacement, reaction, and element force arrays per (dir, mode)
        u_modes = np.zeros((3, n_valid, n_dofs), dtype=float)
        r_modes = np.zeros((3, n_valid, n_dofs), dtype=float)
        n_elems = len(elem_cache)
        e_i_modes = np.zeros((3, n_valid, n_elems, 6), dtype=float)
        e_j_modes = np.zeros((3, n_valid, n_elems, 6), dtype=float)

        for d in range(3):
            d_scale = lc.directions[d]
            if d_scale <= 0.0:
                continue
            for m in range(n_valid):
                s_a = ec8_type1_accel_mps2(
                    period_s=1.0 / float(freqs[m]),
                    a_g_mps2=lc.a_g_mps2,
                    soil_class=lc.soil_class,
                    damping_ratio=lc.damping_ratio,
                    behavior_q=lc.behavior_q,
                )
                amp = d_scale * gammas[d, m] * s_a / (omegas[m] ** 2)
                u_glob = np.zeros(n_dofs, dtype=float)
                u_glob[free_idx] = amp * eigvecs[:, m]
                u_modes[d, m, :] = u_glob
                r_modes[d, m, :] = k_global @ u_glob

                for e_idx, (elem, t_mat, k_loc) in enumerate(elem_cache):
                    dofs = np.array(
                        [
                            *(elem.node_i * DOF_PER_NODE + k for k in range(DOF_PER_NODE)),
                            *(elem.node_j * DOF_PER_NODE + k for k in range(DOF_PER_NODE)),
                        ],
                        dtype=int,
                    )
                    f_loc = k_loc @ (t_mat @ u_glob[dofs])
                    e_i_modes[d, m, e_idx, :] = -f_loc[:6]
                    e_j_modes[d, m, e_idx, :] = f_loc[6:]

        def _combine_3d(arr: np.ndarray) -> float:
            # arr has shape (3, n_valid)
            dir_vals = [
                self._combine_modes(arr[d], omegas, lc.damping_ratio, lc.combination_rule)
                for d in range(3)
                if lc.directions[d] > 0.0
            ]
            return float(math.sqrt(sum(v * v for v in dir_vals)))

        displacements: dict[str, NodalDisplacement] = {}
        max_disp = 0.0
        for node in mesh.nodes:
            base = node.index * DOF_PER_NODE
            vec = [_combine_3d(u_modes[:, :, base + k]) for k in range(6)]
            displacements[node.id] = NodalDisplacement(
                ux=vec[0], uy=vec[1], uz=vec[2], rx=vec[3], ry=vec[4], rz=vec[5]
            )
            max_disp = max(max_disp, float(math.hypot(vec[0], vec[1], vec[2])))

        support_reactions: dict[str, SupportReaction] = {}
        for sup in mesh.supports:
            base = sup.node_index * DOF_PER_NODE
            vec = [0.0] * 6
            for local_d, spec in enumerate(sup.restraints.as_tuple()):
                if spec.kind in ("rigid", "unilateral"):
                    vec[local_d] = _combine_3d(r_modes[:, :, base + local_d])
                elif spec.kind == "spring":
                    assert spec.stiffness is not None
                    vec[local_d] = spec.stiffness * _combine_3d(u_modes[:, :, base + local_d])
            support_reactions[sup.support_id] = SupportReaction(
                support_id=sup.support_id,
                node_id=sup.node_id,
                fx=vec[0],
                fy=vec[1],
                fz=vec[2],
                mx=vec[3],
                my=vec[4],
                mz=vec[5],
            )

        element_forces: list[ElementInternalForces] = []
        for e_idx, (elem, _, _) in enumerate(elem_cache):
            vi = [_combine_3d(e_i_modes[:, :, e_idx, k]) for k in range(6)]
            vj = [_combine_3d(e_j_modes[:, :, e_idx, k]) for k in range(6)]
            element_forces.append(
                ElementInternalForces(
                    element_id=elem.id,
                    segment_id=elem.segment_id,
                    node_i=mesh.nodes[elem.node_i].id,
                    node_j=mesh.nodes[elem.node_j].id,
                    end_i=ElementEndForces(
                        N=vi[0], Vy=vi[1], Vz=vi[2], T=vi[3], My=vi[4], Mz=vi[5]
                    ),
                    end_j=ElementEndForces(
                        N=vj[0], Vy=vj[1], Vz=vj[2], T=vj[3], My=vj[4], Mz=vj[5]
                    ),
                )
            )

        return (
            LoadCaseResult(
                load_case_id=lc.id,
                displacements=displacements,
                element_forces=element_forces,
                support_reactions=support_reactions,
                max_displacement_m=max_disp,
            ),
            modes,
        )

    def solve(
        self,
        project: PipingProject,
        mesh: FEMesh,
        catalog: CatalogStore,
    ) -> ResultSet:
        warnings: list[str] = []
        lc_results: dict[str, LoadCaseResult] = {}
        modal_results: list[ModeInfo] = []

        if any(s.soil_profile_id is not None for s in project.segments):
            warnings.append(
                "Project contains buried soil_profile_id segments; "
                "LinearBeamSolver omits nonlinear soil springs (use code_aster)."
            )

        for lc in project.load_cases:
            if isinstance(lc, SeismicSpectrumLoadCase):
                res, modes = self._solve_seismic_spectrum(project, mesh, catalog, lc)
                lc_results[lc.id] = res
                if not modal_results:
                    modal_results = modes
            else:
                lc_results[lc.id] = self._solve_load_case(project, mesh, catalog, lc, warnings)

        combo_results: dict[str, LoadCaseResult] = {}
        for combo in project.load_combinations:
            combo_results[combo.id] = _combine_results(combo, lc_results)

        buckling_results = compute_buckling_modes(project, mesh, lc_results, catalog)

        unique_warnings = list(dict.fromkeys(warnings))
        return ResultSet(
            solver_name=self.name,
            project_id=project.id,
            load_case_results=lc_results,
            combination_results=combo_results,
            modal_results=modal_results,
            buckling_results=buckling_results,
            nonlinear_used=False,
            warnings=unique_warnings,
        )


def compute_global_equilibrium(
    project: PipingProject,
    mesh: FEMesh,
    lc_result: LoadCaseResult,
    lc: LoadCase,
) -> tuple[np.ndarray, np.ndarray]:
    """Helper returning (sum_forces, sum_moments_about_origin) for equilibrium checks."""
    total_f = np.zeros(3, dtype=float)
    total_m = np.zeros(3, dtype=float)

    for reac in lc_result.support_reactions.values():
        n_idx = mesh.node_index_by_id[reac.node_id]
        pos = np.array(mesh.nodes[n_idx].coords, dtype=float)
        f_vec = np.array([reac.fx, reac.fy, reac.fz], dtype=float)
        m_vec = np.array([reac.mx, reac.my, reac.mz], dtype=float)
        total_f += f_vec
        total_m += m_vec + np.cross(pos, f_vec)

    if isinstance(lc, PointLoadCase):
        for p_load in lc.loads:
            n_idx = mesh.source_node_to_mesh_index[p_load.node_id]
            pos = np.array(mesh.nodes[n_idx].coords, dtype=float)
            f_vec = np.array(p_load.force, dtype=float)
            m_vec = np.array(p_load.moment, dtype=float)
            total_f += f_vec
            total_m += m_vec + np.cross(pos, f_vec)
    elif isinstance(lc, GravityLoadCase):
        g_vec = np.array(project.gravity, dtype=float) * lc.scale
        for elem in mesh.elements:
            m_lin = 0.0
            if lc.include_pipe:
                m_lin += elem.pipe_mass_per_length_kg_m
            if lc.include_fluid:
                m_lin += elem.fluid_mass_per_length_kg_m
            if lc.include_insulation:
                m_lin += elem.insulation_mass_per_length_kg_m
            mass = m_lin * elem.length + elem.extra_point_mass_kg
            pi = np.array(mesh.nodes[elem.node_i].coords, dtype=float)
            pj = np.array(mesh.nodes[elem.node_j].coords, dtype=float)
            mid = 0.5 * (pi + pj)
            f_vec = mass * g_vec
            total_f += f_vec
            total_m += np.cross(mid, f_vec)
    elif isinstance(lc, SeismicStaticLoadCase):
        a_vec = np.array(lc.accel_g, dtype=float) * G_STD
        for elem in mesh.elements:
            mass = elem.mass_per_length_kg_m * elem.length + elem.extra_point_mass_kg
            pi = np.array(mesh.nodes[elem.node_i].coords, dtype=float)
            pj = np.array(mesh.nodes[elem.node_j].coords, dtype=float)
            mid = 0.5 * (pi + pj)
            f_vec = mass * a_vec
            total_f += f_vec
            total_m += np.cross(mid, f_vec)

    # Suppress unused math import check if not needed
    _ = math.pi
    return total_f, total_m
