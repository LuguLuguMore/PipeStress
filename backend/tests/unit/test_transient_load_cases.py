"""Unit tests for water hammer (Druckstoß) and startup/shutdown (An-/Abfahren) load cases."""

from __future__ import annotations

import math

import numpy as np
import pytest
from pydantic import ValidationError

from pipestress.catalog import CatalogStore
from pipestress.codes.common import (
    cyclic_reduction_factor_en13480,
    thermal_shock_stress_pa,
)
from pipestress.codes.en12201_pe100 import EN12201PE100Checker
from pipestress.codes.en13480 import EN13480Checker
from pipestress.meshing import generate_mesh
from pipestress.model import (
    Node,
    PipingProject,
    PressureLoadCase,
    StartupShutdownLoadCase,
    StraightPipeSegment,
    Support,
    WaterHammerLoadCase,
)
from pipestress.solvers import LinearBeamSolver
from pipestress.solvers.transient_loads import (
    compute_joukowsky_pressure_pa,
    compute_water_hammer_nodal_forces,
    startup_shutdown_temperatures,
)


def test_joukowsky_formula_and_override() -> None:
    lc_jouk = WaterHammerLoadCase(
        id="WH1", name="Joukowsky", delta_velocity_mps=1.5, wave_speed_mps=1100.0
    )
    assert compute_joukowsky_pressure_pa(lc_jouk, 1000.0) == pytest.approx(1.65e6)

    lc_ovr = WaterHammerLoadCase(
        id="WH2",
        name="Override",
        delta_velocity_mps=1.5,
        wave_speed_mps=1100.0,
        surge_pressure_pa=3.5e5,
    )
    assert compute_joukowsky_pressure_pa(lc_ovr, 1000.0) == pytest.approx(3.5e5)


def test_water_hammer_forces_straight_bend_and_dead_end() -> None:
    catalog = CatalogStore.default()
    lc = WaterHammerLoadCase(
        id="LC_WH", name="Surge", surge_pressure_pa=4.0e5, daf=1.5
    )
    # 90-degree sharp corner N1 -> N_MID -> N2 -> N3
    project = PipingProject(
        id="wh_geom",
        name="WH geometry test",
        nodes=[
            Node(id="N1", coords=(0.0, 0.0, 0.0)),
            Node(id="N_MID", coords=(2.0, 0.0, 0.0)),
            Node(id="N2", coords=(4.0, 0.0, 0.0)),
            Node(id="N3", coords=(4.0, 3.0, 0.0)),
        ],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N_MID",
                section_id="EN10220_DN100",
                material_id="P235GH",
                fluid_id="water",
            ),
            StraightPipeSegment(
                id="S2",
                start_node_id="N_MID",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
                fluid_id="water",
            ),
            StraightPipeSegment(
                id="S3",
                start_node_id="N2",
                end_node_id="N3",
                section_id="EN10220_DN100",
                material_id="P235GH",
                fluid_id="water",
            ),
        ],
        supports=[Support.fixed_point("FIX1", "N1"), Support.fixed_point("FIX2", "N3")],
        load_cases=[lc],
    )
    mesh = generate_mesh(project, catalog, max_element_length=1.0)
    forces = compute_water_hammer_nodal_forces(project, mesh, catalog, lc)

    sec = catalog.get_section("EN10220_DN100")
    f0 = lc.daf * 4.0e5 * sec.inner_area_m2

    # Collinear interior node N_MID cancels to zero and is filtered out
    assert mesh.source_node_to_mesh_index["N_MID"] not in forces

    # Dead-end N1 gets -F0 along X, N3 gets +F0 along Y
    f_n1 = forces[mesh.source_node_to_mesh_index["N1"]]
    f_n3 = forces[mesh.source_node_to_mesh_index["N3"]]
    assert np.allclose(f_n1, [-f0, 0.0, 0.0], rtol=1e-6, atol=1e-6)
    assert np.allclose(f_n3, [0.0, f0, 0.0], rtol=1e-6, atol=1e-6)

    # 90-degree corner N2 gets (+F0, -F0, 0) with magnitude sqrt(2) * F0
    f_n2 = forces[mesh.source_node_to_mesh_index["N2"]]
    assert np.allclose(f_n2, [f0, -f0, 0.0], rtol=1e-6, atol=1e-6)
    assert float(np.linalg.norm(f_n2)) == pytest.approx(math.sqrt(2.0) * f0, rel=1e-6)

    # Target node filter limits forces to specified nodes
    lc_filtered = lc.model_copy(update={"target_node_ids": ["N2"]})
    forces_filt = compute_water_hammer_nodal_forces(project, mesh, catalog, lc_filtered)
    assert list(forces_filt.keys()) == [mesh.source_node_to_mesh_index["N2"]]


def test_water_hammer_invalid_target_node_raises() -> None:
    with pytest.raises(ValidationError, match="unknown target_node_id"):
        PipingProject(
            id="bad_wh",
            name="Bad WH",
            nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(2.0, 0.0, 0.0))],
            segments=[
                StraightPipeSegment(
                    id="S1",
                    start_node_id="N1",
                    end_node_id="N2",
                    section_id="EN10220_DN100",
                    material_id="P235GH",
                )
            ],
            supports=[Support.fixed_point("FIX1", "N1")],
            load_cases=[
                WaterHammerLoadCase(id="LC_WH", name="WH", target_node_ids=["NO_SUCH_NODE"])
            ],
        )


def test_startup_vs_shutdown_opposite_axial_reaction() -> None:
    catalog = CatalogStore.default()
    lc_start = StartupShutdownLoadCase(
        id="LC_START", name="Startup", mode="startup", t_min_c=20.0, t_max_c=140.0
    )
    lc_shut = StartupShutdownLoadCase(
        id="LC_SHUT", name="Shutdown", mode="shutdown", t_min_c=20.0, t_max_c=140.0
    )
    assert startup_shutdown_temperatures(lc_start) == (20.0, 140.0)
    assert startup_shutdown_temperatures(lc_shut) == (140.0, 20.0)

    project = PipingProject(
        id="su_sd_test",
        name="Startup vs Shutdown",
        nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(4.0, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
            )
        ],
        supports=[Support.fixed_point("FIX1", "N1"), Support.fixed_point("FIX2", "N2")],
        load_cases=[lc_start, lc_shut],
    )
    mesh = generate_mesh(project, catalog, max_element_length=1.0)
    res = LinearBeamSolver().solve(project, mesh, catalog)
    fx_start = res.load_case_results["LC_START"].support_reactions["FIX1"].fx
    fx_shut = res.load_case_results["LC_SHUT"].support_reactions["FIX1"].fx
    assert fx_start > 0.0
    assert fx_shut < 0.0
    assert abs(fx_start) == pytest.approx(abs(fx_shut), rel=0.05)


@pytest.mark.parametrize(
    ("n_cycles", "expected"),
    [
        (1, 1.0),
        (7000, 1.0),
        (7001, 0.9),
        (14000, 0.9),
        (14001, 0.8),
        (22000, 0.8),
        (22001, 0.7),
        (45000, 0.7),
        (45001, 0.6),
        (100000, 0.6),
        (100001, 0.5),
        (500000, 0.5),
    ],
)
def test_cyclic_reduction_factor_en13480_breakpoints(n_cycles: int, expected: float) -> None:
    assert cyclic_reduction_factor_en13480(n_cycles) == pytest.approx(expected)


def test_thermal_shock_stress_formula() -> None:
    e_pa = 200.0e9
    alpha = 1.2e-5
    nu = 0.3
    dt1 = 25.0
    expected = e_pa * alpha * dt1 / (2.0 * (1.0 - nu))
    assert thermal_shock_stress_pa(e_pa, alpha, nu, dt1) == pytest.approx(expected)
    assert thermal_shock_stress_pa(e_pa, alpha, nu, -dt1) == pytest.approx(expected)
    assert thermal_shock_stress_pa(e_pa, alpha, nu, 0.0) == 0.0


def test_code_checkers_handle_surge_and_cycles() -> None:
    catalog = CatalogStore.default()
    project = PipingProject(
        id="en13480_transient",
        name="EN 13480 transient check",
        design_code="EN13480-3",
        nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(4.0, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
                fluid_id="water",
            )
        ],
        supports=[Support.fixed_point("FIX1", "N1"), Support.fixed_point("FIX2", "N2")],
        load_cases=[
            PressureLoadCase(id="LC_P", name="P", internal_pressure_pa=10.0e5),
            WaterHammerLoadCase(id="LC_WH", name="WH", surge_pressure_pa=4.0e5, daf=1.5),
            StartupShutdownLoadCase(
                id="LC_SU",
                name="SU",
                t_min_c=20.0,
                t_max_c=160.0,
                n_cycles=15000,
                radial_temp_gradient_k=20.0,
            ),
        ],
    )
    mesh = generate_mesh(project, catalog, max_element_length=1.0)
    res = LinearBeamSolver().solve(project, mesh, catalog)
    report = EN13480Checker().evaluate(project, mesh, res, catalog)
    assert "occasional" in report.summary_by_category
    assert "expansion" in report.summary_by_category
    assert any("f_cyc = 0.80" in n for n in report.notes)
    assert any("ΔT1 = 20.0 K" in n for n in report.notes)

    pe_proj = project.model_copy(
        update={
            "id": "pe100_transient",
            "design_code": "EN12201_PE100",
            "segments": [
                StraightPipeSegment(
                    id="S1",
                    start_node_id="N1",
                    end_node_id="N2",
                    section_id="PE100_SDR11_d160",
                    material_id="PE100_LONGTERM",
                    fluid_id="brine_glycol_25",
                )
            ],
            "load_cases": [
                PressureLoadCase(id="LC_P", name="P", internal_pressure_pa=6.0e5),
                WaterHammerLoadCase(id="LC_WH", name="WH", surge_pressure_pa=2.0e5, daf=1.5),
                StartupShutdownLoadCase(
                    id="LC_SU", name="SU", t_min_c=5.0, t_max_c=20.0, n_cycles=2000
                ),
            ],
        }
    )
    pe_mesh = generate_mesh(pe_proj, catalog, max_element_length=1.0)
    pe_res = LinearBeamSolver().solve(pe_proj, pe_mesh, catalog)
    pe_rep = EN12201PE100Checker().evaluate(pe_proj, pe_mesh, pe_res, catalog)
    assert "hoop_surge" in pe_rep.summary_by_category
