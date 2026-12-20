"""Live cross-verification tests between LinearBeamSolver and Docker code_aster worker.

Automatically skipped when the Docker aster-worker service is not running.
"""

from __future__ import annotations

import math

import pytest

from pipestress.api.examples import EXAMPLE_PROJECTS
from pipestress.catalog import CatalogStore
from pipestress.meshing import generate_mesh
from pipestress.model import (
    DofRestraints,
    DofSpec,
    GravityLoadCase,
    NodalLoad,
    Node,
    PipingProject,
    PointLoadCase,
    SeismicSpectrumLoadCase,
    StartupShutdownLoadCase,
    StraightPipeSegment,
    Support,
    ThermalLoadCase,
    WaterHammerLoadCase,
)
from pipestress.solvers import CodeAsterSolver, LinearBeamSolver


def _require_aster_worker() -> CodeAsterSolver:
    solver = CodeAsterSolver()
    if not solver.is_available():
        pytest.skip(f"Docker aster-worker not reachable at {solver.worker_url}")
    return solver


@pytest.mark.code_aster
def test_cross_verify_cantilever_tip_load() -> None:
    aster = _require_aster_worker()
    linear = LinearBeamSolver()
    catalog = CatalogStore.default()

    project = PipingProject(
        id="cv_cantilever",
        name="Cross-verify cantilever",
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
        supports=[Support.fixed_point("SUP1", "N1")],
        load_cases=[
            PointLoadCase(
                id="LC_TIP",
                name="Tip -Z",
                loads=[NodalLoad(node_id="N2", force=(0.0, 0.0, -2000.0))],
            )
        ],
    )
    mesh = generate_mesh(project, catalog, max_element_length=1.0)
    r_lin = linear.solve(project, mesh, catalog).load_case_results["LC_TIP"]
    r_ast = aster.solve(project, mesh, catalog).load_case_results["LC_TIP"]

    assert r_ast.displacements["N2"].uz == pytest.approx(r_lin.displacements["N2"].uz, rel=5e-3)
    assert r_ast.support_reactions["SUP1"].fz == pytest.approx(
        r_lin.support_reactions["SUP1"].fz, rel=5e-3
    )


@pytest.mark.code_aster
def test_cross_verify_restrained_thermal() -> None:
    aster = _require_aster_worker()
    linear = LinearBeamSolver()
    catalog = CatalogStore.default()

    project = PipingProject(
        id="cv_thermal",
        name="Cross-verify restrained thermal",
        ref_temperature_c=20.0,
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
        supports=[Support.fixed_point("SUP1", "N1"), Support.fixed_point("SUP2", "N2")],
        load_cases=[ThermalLoadCase(id="LC_T", name="Thermal", operating_temperature_c=120.0)],
    )
    mesh = generate_mesh(project, catalog, max_element_length=1.0)
    r_lin = linear.solve(project, mesh, catalog).load_case_results["LC_T"]
    r_ast = aster.solve(project, mesh, catalog).load_case_results["LC_T"]

    assert r_ast.support_reactions["SUP1"].fx == pytest.approx(
        r_lin.support_reactions["SUP1"].fx, rel=5e-3
    )


@pytest.mark.code_aster
def test_live_modal_and_ec8_spectrum() -> None:
    aster = _require_aster_worker()
    linear = LinearBeamSolver()
    catalog = CatalogStore.default()

    project = PipingProject(
        id="cv_modal",
        name="Cross-verify modal + EC8 spectrum",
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
        supports=[Support.fixed_point("SUP1", "N1")],
        load_cases=[
            SeismicSpectrumLoadCase(
                id="LC_SPEC",
                name="EC8",
                a_g_mps2=1.6,
                soil_class="B",
                damping_ratio=0.05,
                behavior_q=1.5,
                n_modes=6,
                combination_rule="CQC",
                directions=(1.0, 1.0, 0.3),
            )
        ],
    )
    mesh = generate_mesh(project, catalog, max_element_length=0.5)
    res_lin = linear.solve(project, mesh, catalog)
    res_ast = aster.solve(project, mesh, catalog)

    assert len(res_ast.modal_results) >= 2
    assert res_ast.modal_results[0].frequency_hz == pytest.approx(
        res_lin.modal_results[0].frequency_hz, rel=0.03
    )
    assert res_ast.load_case_results["LC_SPEC"].max_displacement_m > 0.0


@pytest.mark.code_aster
def test_live_nonlinear_unilateral_liftoff() -> None:
    aster = _require_aster_worker()
    catalog = CatalogStore.default()

    project = PipingProject(
        id="cv_liftoff",
        name="Unilateral lift-off",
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
        supports=[
            Support.fixed_point("FIX1", "N1"),
            Support(
                id="UNI1",
                node_id="N2",
                support_type="Sliding",
                restraints=DofRestraints(uz=DofSpec(kind="unilateral", direction="-")),
                friction_mu=0.0,
            ),
        ],
        load_cases=[
            PointLoadCase(
                id="LC_DOWN",
                name="Downward rests on support",
                loads=[NodalLoad(node_id="N2", force=(0.0, 0.0, -3000.0))],
            ),
            PointLoadCase(
                id="LC_UP",
                name="Upward lifts off",
                loads=[NodalLoad(node_id="N2", force=(0.0, 0.0, 3000.0))],
            ),
        ],
    )
    mesh = generate_mesh(project, catalog, max_element_length=1.0)
    res = aster.solve(project, mesh, catalog)
    assert res.nonlinear_used is True

    # Under downward load, pipe rests on unilateral support (uz ~ 0)
    r_down = res.load_case_results["LC_DOWN"]
    assert abs(r_down.displacements["N2"].uz) < 5e-4

    # Under upward load, pipe lifts off freely (uz > 1 mm)
    r_up = res.load_case_results["LC_UP"]
    assert r_up.displacements["N2"].uz > 1e-3


@pytest.mark.code_aster
def test_live_nonlinear_coulomb_friction() -> None:
    aster = _require_aster_worker()
    catalog = CatalogStore.default()

    project = PipingProject(
        id="cv_friction",
        name="Coulomb friction sliding support",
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
        supports=[
            Support.fixed_point("FIX1", "N1"),
            Support(
                id="SLD_MU",
                node_id="N2",
                support_type="Sliding",
                restraints=DofRestraints(uz=DofSpec(kind="unilateral", direction="-")),
                friction_mu=0.30,
            ),
        ],
        load_cases=[
            GravityLoadCase(id="LC_G", name="Gravity"),
            PointLoadCase(
                id="LC_PUSH",
                name="Down + Axial",
                loads=[NodalLoad(node_id="N2", force=(2000.0, 0.0, -3000.0))],
            ),
        ],
    )
    mesh = generate_mesh(project, catalog, max_element_length=1.0)
    res = aster.solve(project, mesh, catalog)
    assert res.nonlinear_used is True
    assert res.load_case_results["LC_PUSH"].max_displacement_m > 0.0


@pytest.mark.code_aster
def test_live_nonlinear_buried_soil_springs() -> None:
    aster = _require_aster_worker()
    catalog = CatalogStore.default()

    project = PipingProject(
        id="cv_soil",
        name="Buried KMR soil springs",
        nodes=[
            Node(id="N1", coords=(0.0, 0.0, 0.0)),
            Node(id="N_MID", coords=(3.0, 0.0, 0.0)),
            Node(id="N2", coords=(6.0, 0.0, 0.0)),
        ],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N_MID",
                section_id="KMR_DN150_S1",
                material_id="P235GH",
                fluid_id="water",
                soil_profile_id="sand_medium",
            ),
            StraightPipeSegment(
                id="S2",
                start_node_id="N_MID",
                end_node_id="N2",
                section_id="KMR_DN150_S1",
                material_id="P235GH",
                fluid_id="water",
                soil_profile_id="sand_medium",
            ),
        ],
        supports=[Support.fixed_point("FIX1", "N1"), Support.fixed_point("FIX2", "N2")],
        load_cases=[
            ThermalLoadCase(id="LC_T", name="Thermal", operating_temperature_c=110.0),
            PointLoadCase(
                id="LC_LAT",
                name="Lateral push",
                loads=[NodalLoad(node_id="N_MID", force=(0.0, 5000.0, 0.0))],
            ),
        ],
    )
    mesh = generate_mesh(project, catalog, max_element_length=1.5)
    res = aster.solve(project, mesh, catalog)
    assert res.nonlinear_used is True
    assert abs(res.load_case_results["LC_T"].support_reactions["FIX1"].fx) > 0.0


@pytest.mark.code_aster
def test_live_water_hammer_and_startup_shutdown() -> None:
    aster = _require_aster_worker()
    linear = LinearBeamSolver()
    catalog = CatalogStore.default()

    project = PipingProject(
        id="cv_transient",
        name="Cross-verify water hammer + startup/shutdown",
        ref_temperature_c=20.0,
        nodes=[
            Node(id="N1", coords=(0.0, 0.0, 0.0)),
            Node(id="N2", coords=(3.0, 0.0, 0.0)),
            Node(id="N3", coords=(3.0, 2.5, 0.0)),
        ],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
                fluid_id="water",
            ),
            StraightPipeSegment(
                id="S2",
                start_node_id="N2",
                end_node_id="N3",
                section_id="EN10220_DN100",
                material_id="P235GH",
                fluid_id="water",
            ),
        ],
        supports=[Support.fixed_point("FIX1", "N1"), Support.fixed_point("FIX2", "N3")],
        load_cases=[
            WaterHammerLoadCase(
                id="LC_WH",
                name="Water hammer",
                surge_pressure_pa=4.0e5,
                daf=1.5,
            ),
            StartupShutdownLoadCase(
                id="LC_START",
                name="Startup",
                mode="startup",
                t_min_c=20.0,
                t_max_c=140.0,
                n_cycles=1000,
            ),
            StartupShutdownLoadCase(
                id="LC_SHUT",
                name="Shutdown",
                mode="shutdown",
                t_min_c=20.0,
                t_max_c=140.0,
                n_cycles=1000,
            ),
        ],
    )
    mesh = generate_mesh(project, catalog, max_element_length=1.0)
    res_lin = linear.solve(project, mesh, catalog)
    res_ast = aster.solve(project, mesh, catalog)

    # Water hammer bend displacement and reactions match linear solver < 1%
    wh_lin = res_lin.load_case_results["LC_WH"]
    wh_ast = res_ast.load_case_results["LC_WH"]
    assert wh_ast.displacements["N2"].ux == pytest.approx(wh_lin.displacements["N2"].ux, rel=0.01)
    assert wh_ast.displacements["N2"].uy == pytest.approx(wh_lin.displacements["N2"].uy, rel=0.01)
    assert wh_ast.support_reactions["FIX1"].fx == pytest.approx(
        wh_lin.support_reactions["FIX1"].fx, rel=0.01
    )

    # Startup and shutdown reactions match linear solver < 1% and have opposite signs
    st_lin = res_lin.load_case_results["LC_START"]
    st_ast = res_ast.load_case_results["LC_START"]
    sd_lin = res_lin.load_case_results["LC_SHUT"]
    sd_ast = res_ast.load_case_results["LC_SHUT"]
    assert st_ast.support_reactions["FIX1"].fx == pytest.approx(
        st_lin.support_reactions["FIX1"].fx, rel=0.01
    )
    assert sd_ast.support_reactions["FIX1"].fx == pytest.approx(
        sd_lin.support_reactions["FIX1"].fx, rel=0.01
    )
    assert st_ast.support_reactions["FIX1"].fx * sd_ast.support_reactions["FIX1"].fx < 0.0


@pytest.mark.code_aster
def test_live_district_heating_kmr_and_liftoff_examples() -> None:
    aster = _require_aster_worker()
    catalog = CatalogStore.default()

    for ex_id in ("district_heating_kmr", "plant_nonlinear_liftoff"):
        project = EXAMPLE_PROJECTS[ex_id]
        mesh = generate_mesh(project, catalog, max_element_length=0.5, bend_subdivisions=8)
        res = aster.solve(project, mesh, catalog)
        assert res.nonlinear_used is True
        assert set(res.load_case_results.keys()) == {lc.id for lc in project.load_cases}
        for lc_res in res.load_case_results.values():
            assert math.isfinite(lc_res.max_displacement_m)


@pytest.mark.code_aster
def test_live_tga_trapeze_rack_code_aster() -> None:
    aster = _require_aster_worker()
    linear = LinearBeamSolver()
    catalog = CatalogStore.default()
    project = EXAMPLE_PROJECTS["tga_trapeze_rack"]
    mesh = generate_mesh(project, catalog, max_element_length=0.5, bend_subdivisions=8)

    res_lin = linear.solve(project, mesh, catalog)
    res_ast = aster.solve(project, mesh, catalog)

    assert set(res_ast.load_case_results.keys()) == {lc.id for lc in project.load_cases}
    assert len(res_ast.modal_results) >= 2
    assert res_ast.modal_results[0].frequency_hz == pytest.approx(
        res_lin.modal_results[0].frequency_hz, rel=0.05
    )

    # Verify total gravity vertical reaction matches linear solver < 1%
    tot_fz_lin = sum(r.fz for r in res_lin.load_case_results["LC_G"].support_reactions.values())
    tot_fz_ast = sum(r.fz for r in res_ast.load_case_results["LC_G"].support_reactions.values())
    assert tot_fz_ast == pytest.approx(tot_fz_lin, rel=0.01)


@pytest.mark.code_aster
def test_live_crane_runway_3t_code_aster() -> None:
    aster = _require_aster_worker()
    linear = LinearBeamSolver()
    catalog = CatalogStore.default()
    project = EXAMPLE_PROJECTS["crane_runway_3t"]
    mesh = generate_mesh(project, catalog, max_element_length=0.5, bend_subdivisions=8)

    res_lin = linear.solve(project, mesh, catalog)
    res_ast = aster.solve(project, mesh, catalog)

    assert set(res_ast.load_case_results.keys()) == {lc.id for lc in project.load_cases}

    # Mid-span hoist vertical deflection matches linear solver < 1.5%
    uz_lin = res_lin.load_case_results["LC_HOIST_MID"].displacements["N_B2"].uz
    uz_ast = res_ast.load_case_results["LC_HOIST_MID"].displacements["N_B2"].uz
    assert uz_ast == pytest.approx(uz_lin, rel=0.015)

    # Governing end-approach left anchor vertical reaction matches < 1.5%
    fz_lin = res_lin.load_case_results["LC_HOIST_END"].support_reactions["ANC_L"].fz
    fz_ast = res_ast.load_case_results["LC_HOIST_END"].support_reactions["ANC_L"].fz
    assert fz_ast == pytest.approx(fz_lin, rel=0.015)


@pytest.mark.code_aster
def test_live_wind_snow_and_compensator_code_aster() -> None:
    aster = _require_aster_worker()
    linear = LinearBeamSolver()
    catalog = CatalogStore.default()

    # 1. Rooftop chiller frame (Wind + Snow via FORCE_POUTRE)
    roof = EXAMPLE_PROJECTS["rooftop_chiller_frame"]
    m_roof = generate_mesh(roof, catalog, max_element_length=0.5, bend_subdivisions=8)
    r_roof_lin = linear.solve(roof, m_roof, catalog)
    r_roof_ast = aster.solve(roof, m_roof, catalog)

    sum_fz_lin = sum(
        r.fz for r in r_roof_lin.load_case_results["LC_SNOW"].support_reactions.values()
    )
    sum_fz_ast = sum(
        r.fz for r in r_roof_ast.load_case_results["LC_SNOW"].support_reactions.values()
    )
    assert sum_fz_ast == pytest.approx(sum_fz_lin, rel=0.015)

    sum_fx_lin = sum(
        r.fx for r in r_roof_lin.load_case_results["LC_WIND_X"].support_reactions.values()
    )
    sum_fx_ast = sum(
        r.fx for r in r_roof_ast.load_case_results["LC_WIND_X"].support_reactions.values()
    )
    assert sum_fx_ast == pytest.approx(sum_fx_lin, rel=0.015)

    # 2. Chiller header with axial bellows compensator (pressure thrust + thermal relief)
    hdr = EXAMPLE_PROJECTS["chiller_compensator_header"]
    m_hdr = generate_mesh(hdr, catalog, max_element_length=0.5, bend_subdivisions=8)
    r_hdr_lin = linear.solve(hdr, m_hdr, catalog)
    r_hdr_ast = aster.solve(hdr, m_hdr, catalog)

    p1_lin = r_hdr_lin.load_case_results["LC_P"].support_reactions["FIX_1"].fx
    p1_ast = r_hdr_ast.load_case_results["LC_P"].support_reactions["FIX_1"].fx
    assert p1_ast == pytest.approx(p1_lin, rel=0.015)

    t1_lin = r_hdr_lin.load_case_results["LC_T"].support_reactions["FIX_1"].fx
    t1_ast = r_hdr_ast.load_case_results["LC_T"].support_reactions["FIX_1"].fx
    assert t1_ast == pytest.approx(t1_lin, rel=0.02)
