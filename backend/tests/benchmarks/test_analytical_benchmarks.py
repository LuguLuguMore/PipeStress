"""Analytical structural benchmarks and FastAPI endpoint tests."""

from __future__ import annotations

import numpy as np
import pytest
from fastapi.testclient import TestClient

from pipestress.api import app
from pipestress.catalog import CatalogStore
from pipestress.meshing import generate_mesh
from pipestress.model import (
    BendSegment,
    GravityLoadCase,
    LoadCombination,
    NodalLoad,
    Node,
    PipingProject,
    PointLoadCase,
    StraightPipeSegment,
    Support,
    ThermalLoadCase,
)
from pipestress.solvers import LinearBeamSolver, compute_global_equilibrium

CATALOG = CatalogStore.default()
SOLVER = LinearBeamSolver()


def test_benchmark_1_cantilever_tip_load_both_planes() -> None:
    """Exact Timoshenko deflection, rotation, and reactions in BOTH -Z and +Y planes."""
    length = 4.0
    p_force = 2500.0
    sec = CATALOG.get_section("EN10220_DN100")
    mat = CATALOG.get_material("P235GH")
    e_mod = mat.E_at(20.0)
    g_mod = mat.G_at(20.0)
    kappa = sec.shear_factor(mat.poisson)

    delta_exact = (p_force * length**3) / (3.0 * e_mod * sec.I_m4) + (p_force * length) / (
        kappa * g_mod * sec.area_m2
    )
    theta_exact = (p_force * length**2) / (2.0 * e_mod * sec.I_m4)

    project = PipingProject(
        id="bm1",
        name="Cantilever tip load",
        nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(length, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
            )
        ],
        supports=[Support.fixed_point("SUP1", "N1")],
        load_cases=[
            PointLoadCase(
                id="LC_Z",
                name="Tip -Z",
                loads=[NodalLoad(node_id="N2", force=(0.0, 0.0, -p_force))],
            ),
            PointLoadCase(
                id="LC_Y",
                name="Tip +Y",
                loads=[NodalLoad(node_id="N2", force=(0.0, p_force, 0.0))],
            ),
        ],
    )
    mesh = generate_mesh(project, CATALOG, max_element_length=1.0)
    res = SOLVER.solve(project, mesh, CATALOG)

    # x-z plane (-Z tip load => uz < 0, ry > 0, Rz = +P, RMy = -P*L)
    rz = res.load_case_results["LC_Z"]
    assert rz.displacements["N2"].uz == pytest.approx(-delta_exact, rel=1e-6)
    assert rz.displacements["N2"].ry == pytest.approx(theta_exact, rel=1e-6)
    assert rz.support_reactions["SUP1"].fz == pytest.approx(p_force, rel=1e-6)
    assert rz.support_reactions["SUP1"].my == pytest.approx(-p_force * length, rel=1e-6)

    # x-y plane (+Y tip load => uy > 0, rz > 0, Ry = -P, RMz = -P*L)
    ry = res.load_case_results["LC_Y"]
    assert ry.displacements["N2"].uy == pytest.approx(delta_exact, rel=1e-6)
    assert ry.displacements["N2"].rz == pytest.approx(theta_exact, rel=1e-6)
    assert ry.support_reactions["SUP1"].fy == pytest.approx(-p_force, rel=1e-6)
    assert ry.support_reactions["SUP1"].mz == pytest.approx(-p_force * length, rel=1e-6)


def test_benchmark_2_cantilever_gravity_self_weight() -> None:
    """Exact cantilever deflection and reactions under distributed self-weight + water + ins."""
    length = 5.0
    g_acc = 9.80665
    sec = CATALOG.get_section("EN10220_DN150")
    mat = CATALOG.get_material("P235GH")
    e_mod = mat.E_at(20.0)
    g_mod = mat.G_at(20.0)
    kappa = sec.shear_factor(mat.poisson)

    project = PipingProject(
        id="bm2",
        name="Cantilever gravity",
        nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(length, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN150",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="mineral_wool_60",
            )
        ],
        supports=[Support.fixed_point("SUP1", "N1")],
        load_cases=[GravityLoadCase(id="LC_G", name="Gravity")],
    )
    mesh = generate_mesh(project, CATALOG, max_element_length=0.5)
    w_lin = mesh.elements[0].mass_per_length_kg_m * g_acc

    delta_exact = (w_lin * length**4) / (8.0 * e_mod * sec.I_m4) + (w_lin * length**2) / (
        2.0 * kappa * g_mod * sec.area_m2
    )
    res = SOLVER.solve(project, mesh, CATALOG).load_case_results["LC_G"]
    assert res.displacements["N2"].uz == pytest.approx(-delta_exact, rel=1e-4)
    assert res.support_reactions["SUP1"].fz == pytest.approx(w_lin * length, rel=1e-6)
    assert res.support_reactions["SUP1"].my == pytest.approx(-0.5 * w_lin * length**2, rel=1e-6)


def test_benchmark_3_restrained_pipe_thermal() -> None:
    """Fully restrained straight pipe under dT = 100 K develops N = -E*A*alpha*dT."""
    length = 6.0
    t_op = 120.0
    t_ref = 20.0
    sec = CATALOG.get_section("EN10220_DN100")
    mat = CATALOG.get_material("P235GH")
    f_th = mat.E_at(t_op) * sec.area_m2 * mat.alpha_at(t_op) * (t_op - t_ref)

    project = PipingProject(
        id="bm3",
        name="Restrained thermal",
        ref_temperature_c=t_ref,
        nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(length, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
            )
        ],
        supports=[Support.fixed_point("SUP1", "N1"), Support.fixed_point("SUP2", "N2")],
        load_cases=[ThermalLoadCase(id="LC_T", name="Thermal", operating_temperature_c=t_op)],
    )
    mesh = generate_mesh(project, CATALOG, max_element_length=1.0)
    res = SOLVER.solve(project, mesh, CATALOG).load_case_results["LC_T"]

    for disp in res.displacements.values():
        assert abs(disp.ux) < 1e-12
        assert abs(disp.uy) < 1e-12
        assert abs(disp.uz) < 1e-12
    assert res.support_reactions["SUP1"].fx == pytest.approx(f_th, rel=1e-6)
    assert res.support_reactions["SUP2"].fx == pytest.approx(-f_th, rel=1e-6)
    for ef in res.element_forces:
        assert ef.end_i.N == pytest.approx(-f_th, rel=1e-6)
        assert ef.end_j.N == pytest.approx(-f_th, rel=1e-6)


def test_benchmark_4_free_end_pipe_thermal() -> None:
    """Free-end straight pipe expands freely by alpha * dT * L with zero axial force."""
    length = 6.0
    t_op = 120.0
    t_ref = 20.0
    mat = CATALOG.get_material("P235GH")
    expected_ux = mat.alpha_at(t_op) * (t_op - t_ref) * length

    project = PipingProject(
        id="bm4",
        name="Free thermal",
        ref_temperature_c=t_ref,
        nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(length, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
            )
        ],
        supports=[Support.fixed_point("SUP1", "N1")],
        load_cases=[ThermalLoadCase(id="LC_T", name="Thermal", operating_temperature_c=t_op)],
    )
    mesh = generate_mesh(project, CATALOG, max_element_length=1.0)
    res = SOLVER.solve(project, mesh, CATALOG).load_case_results["LC_T"]

    assert res.displacements["N2"].ux == pytest.approx(expected_ux, rel=1e-6)
    assert abs(res.support_reactions["SUP1"].fx) < 1e-6
    for ef in res.element_forces:
        assert abs(ef.end_i.N) < 1e-6


def test_benchmark_5_cantilever_pure_torsion() -> None:
    """Exact torsional twist phi_x = T * L / (G * J)."""
    length = 3.5
    torque = 1800.0
    sec = CATALOG.get_section("EN10220_DN100")
    mat = CATALOG.get_material("P235GH")
    expected_twist = (torque * length) / (mat.G_at(20.0) * sec.J_m4)

    project = PipingProject(
        id="bm5",
        name="Pure torsion",
        nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(length, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
            )
        ],
        supports=[Support.fixed_point("SUP1", "N1")],
        load_cases=[
            PointLoadCase(
                id="LC_TOR",
                name="Torque",
                loads=[NodalLoad(node_id="N2", moment=(torque, 0.0, 0.0))],
            )
        ],
    )
    mesh = generate_mesh(project, CATALOG, max_element_length=1.0)
    res = SOLVER.solve(project, mesh, CATALOG).load_case_results["LC_TOR"]

    assert res.displacements["N2"].rx == pytest.approx(expected_twist, rel=1e-6)
    assert res.support_reactions["SUP1"].mx == pytest.approx(-torque, rel=1e-6)


def test_benchmark_6_vertical_cantilever_no_gimbal_lock() -> None:
    """Vertical pipe along +Z loaded in +X must match exact Timoshenko cantilever formula."""
    height = 3.0
    p_force = 1500.0
    sec = CATALOG.get_section("EN10220_DN80")
    mat = CATALOG.get_material("P235GH")
    e_mod = mat.E_at(20.0)
    g_mod = mat.G_at(20.0)
    kappa = sec.shear_factor(mat.poisson)

    delta_exact = (p_force * height**3) / (3.0 * e_mod * sec.I_m4) + (p_force * height) / (
        kappa * g_mod * sec.area_m2
    )

    project = PipingProject(
        id="bm6",
        name="Vertical cantilever",
        nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(0.0, 0.0, height))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN80",
                material_id="P235GH",
            )
        ],
        supports=[Support.fixed_point("SUP1", "N1")],
        load_cases=[
            PointLoadCase(
                id="LC_X",
                name="Lateral +X",
                loads=[NodalLoad(node_id="N2", force=(p_force, 0.0, 0.0))],
            )
        ],
    )
    mesh = generate_mesh(project, CATALOG, max_element_length=1.0)
    res = SOLVER.solve(project, mesh, CATALOG).load_case_results["LC_X"]

    assert res.displacements["N2"].ux == pytest.approx(delta_exact, rel=1e-6)
    assert res.support_reactions["SUP1"].fx == pytest.approx(-p_force, rel=1e-6)
    # r x F = (0,0,H) x (P,0,0) = (0, +P*H, 0) => reaction My = -P*H
    assert res.support_reactions["SUP1"].my == pytest.approx(-p_force * height, rel=1e-6)


def test_benchmark_7_l_bend_thermal_equilibrium_and_flexibility() -> None:
    """3D L-pipe with 90° bend: equilibrium holds and k > 1 lowers anchor forces."""
    r_bend = 0.1524

    def _build(flex_override: float | None) -> PipingProject:
        return PipingProject(
            id="bm7",
            name="L-bend thermal",
            ref_temperature_c=20.0,
            nodes=[
                Node(id="A1", coords=(0.0, 0.0, 0.0)),
                Node(id="B_START", coords=(3.0, 0.0, 0.0)),
                Node(id="B_END", coords=(3.0 + r_bend, r_bend, 0.0)),
                Node(id="A2", coords=(3.0 + r_bend, 2.5, 0.0)),
            ],
            segments=[
                StraightPipeSegment(
                    id="S1",
                    start_node_id="A1",
                    end_node_id="B_START",
                    section_id="EN10220_DN100",
                    material_id="P235GH",
                ),
                BendSegment(
                    id="B1",
                    start_node_id="B_START",
                    end_node_id="B_END",
                    section_id="EN10220_DN100",
                    material_id="P235GH",
                    radius=r_bend,
                    tangent_coords=(3.0 + r_bend, 0.0, 0.0),
                    flexibility_factor_override=flex_override,
                ),
                StraightPipeSegment(
                    id="S2",
                    start_node_id="B_END",
                    end_node_id="A2",
                    section_id="EN10220_DN100",
                    material_id="P235GH",
                ),
            ],
            supports=[Support.fixed_point("SUP1", "A1"), Support.fixed_point("SUP2", "A2")],
            load_cases=[ThermalLoadCase(id="LC_T", name="Hot", operating_temperature_c=200.0)],
        )

    p_flex = _build(None)
    m_flex = generate_mesh(p_flex, CATALOG, max_element_length=0.5, bend_subdivisions=8)
    r_flex = SOLVER.solve(p_flex, m_flex, CATALOG).load_case_results["LC_T"]

    sum_f, sum_m = compute_global_equilibrium(p_flex, m_flex, r_flex, p_flex.load_cases[0])
    assert np.linalg.norm(sum_f) < 1e-5
    assert np.linalg.norm(sum_m) < 1e-5

    p_rigid = _build(1.0)
    m_rigid = generate_mesh(p_rigid, CATALOG, max_element_length=0.5, bend_subdivisions=8)
    r_rigid = SOLVER.solve(p_rigid, m_rigid, CATALOG).load_case_results["LC_T"]

    f_anchor_flex = np.linalg.norm(
        [
            r_flex.support_reactions["SUP1"].fx,
            r_flex.support_reactions["SUP1"].fy,
            r_flex.support_reactions["SUP1"].fz,
        ]
    )
    f_anchor_rigid = np.linalg.norm(
        [
            r_rigid.support_reactions["SUP1"].fx,
            r_rigid.support_reactions["SUP1"].fy,
            r_rigid.support_reactions["SUP1"].fz,
        ]
    )
    assert f_anchor_flex < f_anchor_rigid


def test_benchmark_8_load_combination_and_spring_hanger() -> None:
    """Verify linear load combination superposition and exact spring reaction R = -k*u."""
    k_spring = 50_000.0
    p_force = 2000.0
    project = PipingProject(
        id="bm8",
        name="Spring and combination",
        nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(3.0, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
            )
        ],
        supports=[
            Support.fixed_point("SUP1", "N1"),
            Support.spring_hanger("SPR1", "N2", stiffness=k_spring),
        ],
        load_cases=[
            PointLoadCase(
                id="LC_1",
                name="P1",
                loads=[NodalLoad(node_id="N2", force=(0.0, 0.0, -p_force))],
            ),
            PointLoadCase(
                id="LC_2",
                name="P2",
                loads=[NodalLoad(node_id="N2", force=(0.0, 0.0, -1000.0))],
            ),
        ],
        load_combinations=[
            LoadCombination(
                id="COMB_SUST",
                name="1.0*LC1 + 1.5*LC2",
                category="sustained",
                factors={"LC_1": 1.0, "LC_2": 1.5},
            )
        ],
    )
    mesh = generate_mesh(project, CATALOG, max_element_length=1.0)
    res = SOLVER.solve(project, mesh, CATALOG)

    r1 = res.load_case_results["LC_1"]
    r2 = res.load_case_results["LC_2"]
    rc = res.combination_results["COMB_SUST"]

    # Spring reaction relation R = -k * uz
    assert r1.support_reactions["SPR1"].fz == pytest.approx(
        -k_spring * r1.displacements["N2"].uz, rel=1e-9
    )
    # Linear superposition check
    assert rc.displacements["N2"].uz == pytest.approx(
        1.0 * r1.displacements["N2"].uz + 1.5 * r2.displacements["N2"].uz, rel=1e-9
    )
    assert rc.support_reactions["SUP1"].fz == pytest.approx(
        1.0 * r1.support_reactions["SUP1"].fz + 1.5 * r2.support_reactions["SUP1"].fz, rel=1e-9
    )


def test_fastapi_endpoints() -> None:
    client = TestClient(app)

    r_health = client.get("/health")
    assert r_health.status_code == 200
    body = r_health.json()
    assert body["status"] == "ok"
    assert body["catalog_sections"] >= 20

    r_sec = client.get("/catalog/sections")
    assert r_sec.status_code == 200
    assert any(s["id"] == "EN10220_DN100" for s in r_sec.json())

    r_solve = client.post(
        "/solve",
        json={
            "solver": "linear",
            "project": {
                "id": "api_demo",
                "name": "API cantilever",
                "nodes": [
                    {"id": "N1", "coords": [0.0, 0.0, 0.0]},
                    {"id": "N2", "coords": [2.0, 0.0, 0.0]},
                ],
                "segments": [
                    {
                        "kind": "straight",
                        "id": "S1",
                        "start_node_id": "N1",
                        "end_node_id": "N2",
                        "section_id": "EN10220_DN100",
                        "material_id": "P235GH",
                    }
                ],
                "supports": [
                    Support.fixed_point("SUP1", "N1").model_dump(),
                ],
                "load_cases": [
                    {
                        "kind": "point_load",
                        "id": "LC1",
                        "name": "Tip load",
                        "loads": [{"node_id": "N2", "force": [0.0, 0.0, -1000.0]}],
                    }
                ],
            },
        },
    )
    assert r_solve.status_code == 200
    data = r_solve.json()
    assert data["solver_name"] == "linear_beam"
    assert data["load_case_results"]["LC1"]["support_reactions"]["SUP1"]["fz"] == pytest.approx(
        1000.0, rel=1e-6
    )
