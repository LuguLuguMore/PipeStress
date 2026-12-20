"""Unit tests for linear eigenvalue buckling and EN 1993-1-1 flexural buckling checks."""

from __future__ import annotations

import math

from pipestress.catalog import CatalogStore
from pipestress.codes import evaluate_code_check
from pipestress.meshing import generate_mesh
from pipestress.model import (
    DofRestraints,
    DofSpec,
    NodalLoad,
    Node,
    PipingProject,
    PointLoadCase,
    StraightPipeSegment,
    Support,
    ThermalLoadCase,
)
from pipestress.solvers import LinearBeamSolver


def test_euler_buckling_cantilever_exact() -> None:
    cat = CatalogStore.default()
    length = 4.0
    p_comp = 10_000.0
    proj = PipingProject(
        id="euler_cantilever",
        name="Kragstab Euler-Knicken",
        nodes=[Node(id="N0", coords=(0.0, 0.0, 0.0)), Node(id="N1", coords=(length, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N0",
                end_node_id="N1",
                section_id="EN10220_DN100",
                material_id="P235GH",
            )
        ],
        supports=[Support.fixed_point("FIX_0", "N0")],
        load_cases=[
            PointLoadCase(
                id="LC_P",
                name="Druckkraft",
                loads=[NodalLoad(node_id="N1", force=(-p_comp, 0.0, 0.0))],
            )
        ],
    )
    mesh = generate_mesh(proj, cat, max_element_length=0.5)
    res = LinearBeamSolver().solve(proj, mesh, cat)
    modes = res.buckling_results["LC_P"]
    assert len(modes) >= 1

    sec = cat.get_section("EN10220_DN100")
    mat = cat.get_material("P235GH")
    n_cr_exact = (math.pi**2 * mat.E_at(20.0) * sec.Iy_m4) / ((2.0 * length) ** 2)
    rel_err = abs(modes[0].critical_force_n - n_cr_exact) / n_cr_exact
    assert rel_err < 0.01


def test_euler_buckling_pinned_pinned_exact() -> None:
    cat = CatalogStore.default()
    length = 6.0
    p_comp = 10_000.0
    rigid = DofSpec(kind="rigid")
    proj = PipingProject(
        id="euler_pinned",
        name="Gelenkstab Euler-Knicken",
        nodes=[Node(id="N0", coords=(0.0, 0.0, 0.0)), Node(id="N1", coords=(length, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N0",
                end_node_id="N1",
                section_id="EN10220_DN100",
                material_id="P235GH",
            )
        ],
        supports=[
            Support(
                id="PIN_0",
                node_id="N0",
                support_type="FixedPoint",
                restraints=DofRestraints(ux=rigid, uy=rigid, uz=rigid, rx=rigid),
            ),
            Support(
                id="PIN_1",
                node_id="N1",
                support_type="Guide",
                restraints=DofRestraints(uy=rigid, uz=rigid),
            ),
        ],
        load_cases=[
            PointLoadCase(
                id="LC_P",
                name="Druckkraft",
                loads=[NodalLoad(node_id="N1", force=(-p_comp, 0.0, 0.0))],
            )
        ],
    )
    mesh = generate_mesh(proj, cat, max_element_length=0.5)
    res = LinearBeamSolver().solve(proj, mesh, cat)
    modes = res.buckling_results["LC_P"]
    assert len(modes) >= 1

    sec = cat.get_section("EN10220_DN100")
    mat = cat.get_material("P235GH")
    n_cr_exact = (math.pi**2 * mat.E_at(20.0) * sec.Iy_m4) / (length**2)
    rel_err = abs(modes[0].critical_force_n - n_cr_exact) / n_cr_exact
    assert rel_err < 0.01


def test_euler_buckling_clamped_clamped_thermal_dn100() -> None:
    """User screenshot scenario: 6 m DN100 P235GH clamped at both ends, dT = +120 K."""
    cat = CatalogStore.default()
    length = 6.0
    proj = PipingProject(
        id="thermal_buckling_dn100",
        name="Thermisches Knicken DN100",
        design_code="EN13480-3",
        ref_temperature_c=20.0,
        nodes=[
            Node(id="N1", coords=(0.0, 0.0, 0.0)),
            Node(id="N2", coords=(3.0, 0.0, 0.0)),
            Node(id="N3", coords=(length, 0.0, 0.0)),
        ],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
            ),
            StraightPipeSegment(
                id="S2",
                start_node_id="N2",
                end_node_id="N3",
                section_id="EN10220_DN100",
                material_id="P235GH",
            ),
        ],
        supports=[Support.fixed_point("FIX_1", "N1"), Support.fixed_point("FIX_2", "N3")],
        load_cases=[
            ThermalLoadCase(id="LC_T", name="Wärme 140 °C", operating_temperature_c=140.0)
        ],
    )
    mesh = generate_mesh(proj, cat, max_element_length=0.5)
    res = LinearBeamSolver().solve(proj, mesh, cat)
    modes = res.buckling_results["LC_T"]
    assert len(modes) >= 1

    sec = cat.get_section("EN10220_DN100")
    mat = cat.get_material("P235GH")
    n_cr_exact = (4.0 * math.pi**2 * mat.E_at(140.0) * sec.Iy_m4) / (length**2)
    rel_err = abs(modes[0].critical_force_n - n_cr_exact) / n_cr_exact
    assert rel_err < 0.02

    # Midpoint N2 must exhibit significant lateral buckling deflection (Y or Z)
    u_mid = modes[0].mode_shape["N2"]
    assert math.hypot(u_mid[1], u_mid[2]) > 0.8

    # EN 1993-1-1 flexural buckling check must flag FAIL for high axial thermal compression
    rep = evaluate_code_check(proj, mesh, res, cat)
    buck_checks = [c for c in rep.element_checks if c.check_name == "buckling"]
    assert len(buck_checks) > 0
    assert any(c.status == "FAIL" for c in buck_checks)
    assert rep.overall_status == "FAIL"


def test_tension_only_pipe_has_no_buckling_failure() -> None:
    cat = CatalogStore.default()
    proj = PipingProject(
        id="tension_pipe",
        name="Abkühlung (reiner Zug)",
        design_code="EN13480-3",
        ref_temperature_c=20.0,
        nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(6.0, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
            )
        ],
        supports=[Support.fixed_point("FIX_1", "N1"), Support.fixed_point("FIX_2", "N2")],
        load_cases=[
            ThermalLoadCase(id="LC_COLD", name="Kälte -20 °C", operating_temperature_c=-20.0)
        ],
    )
    mesh = generate_mesh(proj, cat, max_element_length=0.5)
    res = LinearBeamSolver().solve(proj, mesh, cat)
    assert "LC_COLD" not in res.buckling_results
    rep = evaluate_code_check(proj, mesh, res, cat)
    assert not any(c.check_name == "buckling" for c in rep.element_checks)
