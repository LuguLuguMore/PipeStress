"""Unit and API tests for the piping design code verification engine."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from pipestress.api import app
from pipestress.api.examples import EXAMPLE_PROJECTS
from pipestress.catalog import CatalogStore
from pipestress.codes import (
    compute_ec8_seismic_accel_g,
    evaluate_code_check,
)
from pipestress.meshing import generate_mesh
from pipestress.model import (
    GravityLoadCase,
    Node,
    PipingProject,
    PressureLoadCase,
    StraightPipeSegment,
    Support,
    ThermalLoadCase,
)
from pipestress.solvers import LinearBeamSolver

CATALOG = CatalogStore.default()
SOLVER = LinearBeamSolver()


def test_all_examples_solve_and_pass_code_check() -> None:
    assert set(EXAMPLE_PROJECTS.keys()) == {
        "plant_l_bend",
        "benchmark_hovgaard_3d",
        "anergie_pe100",
        "district_heating_kmr",
        "hvac_seismic",
        "tga_trapeze_rack",
        "crane_runway_3t",
        "pump_nozzle_skid",
        "rooftop_chiller_frame",
        "chiller_compensator_header",
        "plant_nonlinear_liftoff",
    }
    for proj_id, project in EXAMPLE_PROJECTS.items():
        mesh = generate_mesh(project, CATALOG, max_element_length=0.5, bend_subdivisions=8)
        results = SOLVER.solve(project, mesh, CATALOG)
        report = evaluate_code_check(project, mesh, results, CATALOG)
        assert report.design_code == project.design_code
        assert report.project_id == proj_id
        assert len(report.element_checks) > 0
        assert report.max_utilization > 0.0
        if proj_id != "benchmark_hovgaard_3d":
            assert report.overall_status == "PASS", (
                f"Example {proj_id} unexpectedly failed: "
                f"{report.governing_check} @ {report.governing_element_id} = "
                f"{report.max_utilization:.3f}"
            )


def test_en13480_closed_form_allowable_range() -> None:
    """Verify EN 13480-3 Eq. 12.3.4-1 expansion allowable f_A = 1.25 * f_c + 0.25 * f_h."""
    project = EXAMPLE_PROJECTS["plant_l_bend"]
    mesh = generate_mesh(project, CATALOG, max_element_length=0.5, bend_subdivisions=8)
    results = SOLVER.solve(project, mesh, CATALOG)
    report = evaluate_code_check(project, mesh, results, CATALOG)

    mat = CATALOG.get_material("P235GH")
    f_c = mat.f_allow_at(20.0)
    f_h = mat.f_allow_at(200.0)
    # plant_l_bend includes StartupShutdownLoadCase with N=15000 => f_cyc = 0.8 (Tab. 12.1.3-1)
    expected_fa = 0.8 * (1.25 * f_c + 0.25 * f_h)

    exp_checks = [c for c in report.element_checks if c.check_name == "expansion"]
    assert len(exp_checks) == len(mesh.elements)
    for c in exp_checks:
        assert c.allowable_pa == pytest.approx(expected_fa, rel=1e-9)
        assert c.utilization == pytest.approx(c.stress_pa / expected_fa, rel=1e-9)

    assert "sustained" in report.summary_by_category
    assert "occasional" in report.summary_by_category
    assert "expansion" in report.summary_by_category
    assert "combined" in report.summary_by_category


def test_en13941_von_mises_checks_present() -> None:
    project = EXAMPLE_PROJECTS["district_heating_kmr"]
    mesh = generate_mesh(project, CATALOG, max_element_length=0.5, bend_subdivisions=8)
    results = SOLVER.solve(project, mesh, CATALOG)
    report = evaluate_code_check(project, mesh, results, CATALOG)

    assert "primary" in report.summary_by_category
    assert "operating" in report.summary_by_category
    op_checks = [c for c in report.element_checks if c.check_name == "operating"]
    mat = CATALOG.get_material("P235GH")
    f_h = mat.f_allow_at(110.0)
    # district_heating_kmr includes StartupShutdownLoadCase with N=10000 => f_cyc = 0.9
    assert op_checks[0].allowable_pa == pytest.approx(2.0 * 0.9 * f_h, rel=1e-9)


def test_en12201_pe100_sdr_detection_overload_and_creep_modulus() -> None:
    def _build(section_id: str, material_id: str, pressure_pa: float) -> PipingProject:
        return PipingProject(
            id=f"pe_{section_id}_{material_id}",
            name="PE100 test",
            domain="district_heating",
            design_code="EN12201_PE100",
            ref_temperature_c=20.0,
            nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(6.0, 0.0, 0.0))],
            segments=[
                StraightPipeSegment(
                    id="S1",
                    start_node_id="N1",
                    end_node_id="N2",
                    section_id=section_id,
                    material_id=material_id,
                    fluid_id="brine_glycol_25",
                )
            ],
            supports=[Support.fixed_point("FIX1", "N1"), Support.fixed_point("FIX2", "N2")],
            load_cases=[
                GravityLoadCase(id="LC_G", name="G"),
                PressureLoadCase(id="LC_P", name="P", internal_pressure_pa=pressure_pa),
                ThermalLoadCase(id="LC_T", name="T", operating_temperature_c=5.0),
            ],
        )

    # SDR 11 normal pressure with long-term creep modulus -> PASS and notes detected
    p_lt = _build("PE100_SDR11_d160", "PE100_LONGTERM", 6.0e5)
    m_lt = generate_mesh(p_lt, CATALOG, max_element_length=1.0)
    r_lt = SOLVER.solve(p_lt, m_lt, CATALOG)
    rep_lt = evaluate_code_check(p_lt, m_lt, r_lt, CATALOG)
    assert rep_lt.overall_status == "PASS"
    assert any("SDR 11" in note for note in rep_lt.notes)
    assert any("PE100_LONGTERM" in note for note in rep_lt.notes)

    # Same geometry with short-term modulus -> higher thermal axial stress
    p_st = _build("PE100_SDR11_d160", "PE100", 6.0e5)
    m_st = generate_mesh(p_st, CATALOG, max_element_length=1.0)
    r_st = SOLVER.solve(p_st, m_st, CATALOG)
    rep_st = evaluate_code_check(p_st, m_st, r_st, CATALOG)
    assert rep_st.summary_by_category["operating_pe100"] > rep_lt.summary_by_category[
        "operating_pe100"
    ]

    # SDR 17 with excessive internal pressure (25 bar) -> FAIL
    p_fail = _build("PE100_SDR17_d160", "PE100_LONGTERM", 25.0e5)
    m_fail = generate_mesh(p_fail, CATALOG, max_element_length=1.0)
    r_fail = SOLVER.solve(p_fail, m_fail, CATALOG)
    rep_fail = evaluate_code_check(p_fail, m_fail, r_fail, CATALOG)
    assert rep_fail.overall_status == "FAIL"
    assert rep_fail.summary_by_category["hoop_pressure"] > 1.0
    assert any("SDR 17" in note for note in rep_fail.notes)


def test_ec8_seismic_helper_and_support_overload() -> None:
    # EN 1998-1 §4.3.5.2 hand calculation:
    # a_g = 1.96133 (alpha = 0.2), S = 1.0, z/H = 1.0, T_a/T_1 = 0.0, gamma_a = 1.0, q_a = 2.0
    # S_a = 0.2 * 1.0 * (3 * 2 / 2 - 0.5) = 0.2 * 2.5 = 0.5 => / 2.0 = 0.25 g
    accel = compute_ec8_seismic_accel_g(
        a_g_mps2=0.2 * 9.80665,
        soil_factor_s=1.0,
        importance_gamma_a=1.0,
        behavior_q_a=2.0,
        z_over_h=1.0,
        t_a_over_t_1=0.0,
    )
    assert accel == pytest.approx(0.25, rel=1e-9)

    # Support allowable force overload triggers FAIL
    base = EXAMPLE_PROJECTS["hvac_seismic"]
    overloaded_supports = [
        sup.model_copy(update={"allowable_force_n": (10.0, 10.0, 10.0)})
        if sup.id == "FIX_BASE"
        else sup
        for sup in base.supports
    ]
    proj = base.model_copy(update={"supports": overloaded_supports})
    mesh = generate_mesh(proj, CATALOG, max_element_length=0.5, bend_subdivisions=8)
    results = SOLVER.solve(proj, mesh, CATALOG)
    report = evaluate_code_check(proj, mesh, results, CATALOG)
    assert report.overall_status == "FAIL"
    assert report.summary_by_category["support_reactions"] > 1.0
    assert "deflection" in report.summary_by_category


def test_api_examples_and_analyze_endpoints() -> None:
    client = TestClient(app)

    resp_ex = client.get("/examples")
    assert resp_ex.status_code == 200
    examples = resp_ex.json()
    assert len(examples) == 11

    for ex in examples:
        resp_an = client.post(
            "/analyze",
            json={"project": ex["project"], "solver": "linear"},
        )
        assert resp_an.status_code == 200
        body = resp_an.json()
        assert "mesh" in body and "results" in body and "code_check" in body
        assert "element_fields" in body and "field_summaries" in body
        assert len(body["mesh"]["elements"]) > 0
        assert len(body["mesh"]["supports"]) > 0
        assert body["code_check"]["design_code"] == ex["design_code"]
        if ex["id"] != "benchmark_hovgaard_3d":
            assert body["code_check"]["overall_status"] == "PASS"


def test_analyze_applied_loads_and_static_equilibrium() -> None:
    """Verify /analyze returns applied_loads and satisfies sum(R) + sum(F_ext) = 0."""
    client = TestClient(app)
    proj = EXAMPLE_PROJECTS["plant_l_bend"].model_dump(mode="json")
    resp = client.post("/analyze", json={"project": proj, "solver": "linear"})
    assert resp.status_code == 200
    body = resp.json()
    applied = body["applied_loads"]

    for lc_id in ("LC_G", "LC_P", "LC_T", "LC_EQ", "LC_WH", "LC_SU"):
        assert lc_id in applied

    assert len(applied["LC_WH"]["nodal_loads"]) > 0
    assert any(
        el["load_kind"] == "thermal_strain" for el in applied["LC_SU"]["element_loads"]
    )

    for lc_id in ("LC_G", "LC_WH"):
        tot_ext = applied[lc_id]["total_applied_force_n"]
        reacs = body["results"]["load_case_results"][lc_id]["support_reactions"].values()
        sum_fx = sum(r["fx"] for r in reacs)
        sum_fy = sum(r["fy"] for r in reacs)
        sum_fz = sum(r["fz"] for r in reacs)
        assert sum_fx + tot_ext[0] == pytest.approx(0.0, abs=1e-2)
        assert sum_fy + tot_ext[1] == pytest.approx(0.0, abs=1e-2)
        assert sum_fz + tot_ext[2] == pytest.approx(0.0, abs=1e-2)


def test_tga_trapeze_rack_structure_and_modal() -> None:
    project = EXAMPLE_PROJECTS["tga_trapeze_rack"]
    assert len(project.supports) == 6
    mesh = generate_mesh(project, CATALOG, max_element_length=0.5, bend_subdivisions=8)
    results = SOLVER.solve(project, mesh, CATALOG)
    report = evaluate_code_check(project, mesh, results, CATALOG)
    assert report.overall_status == "PASS"
    assert len(results.modal_results) >= 4
    assert any(e.section_id.startswith("RACK_") for e in mesh.elements)


def test_crane_runway_3t_heb200_passes_and_heb160_has_higher_util() -> None:
    proj_200 = EXAMPLE_PROJECTS["crane_runway_3t"]
    mesh_200 = generate_mesh(proj_200, CATALOG, max_element_length=0.5, bend_subdivisions=8)
    res_200 = SOLVER.solve(proj_200, mesh_200, CATALOG)
    rep_200 = evaluate_code_check(proj_200, mesh_200, res_200, CATALOG)
    assert rep_200.overall_status == "PASS"
    assert "deflection" in rep_200.summary_by_category
    assert "seismic_occasional" in rep_200.summary_by_category

    # Verify HEB 200 strong/weak axis properties are distinct
    sec_200 = CATALOG.get_section("HEB_200")
    assert sec_200.profile_shape == "i_beam"
    assert sec_200.Iy_m4 > sec_200.Iz_m4

    # Downgrading main crane beam to HEB 160 increases utilization and deflection
    segs_160 = [
        s.model_copy(update={"section_id": "HEB_160"}) if s.id.startswith("CR_") else s
        for s in proj_200.segments
    ]
    proj_160 = proj_200.model_copy(update={"segments": segs_160})
    mesh_160 = generate_mesh(proj_160, CATALOG, max_element_length=0.5, bend_subdivisions=8)
    res_160 = SOLVER.solve(proj_160, mesh_160, CATALOG)
    rep_160 = evaluate_code_check(proj_160, mesh_160, res_160, CATALOG)

    uz_200 = abs(res_200.load_case_results["LC_HOIST_MID"].displacements["N_B2"].uz)
    uz_160 = abs(res_160.load_case_results["LC_HOIST_MID"].displacements["N_B2"].uz)
    assert uz_160 > uz_200
    assert rep_160.max_utilization > rep_200.max_utilization


def test_pump_nozzle_api610_moment_limits() -> None:
    proj = EXAMPLE_PROJECTS["pump_nozzle_skid"]
    mesh = generate_mesh(proj, CATALOG, max_element_length=0.5, bend_subdivisions=8)
    res = SOLVER.solve(proj, mesh, CATALOG)
    rep = evaluate_code_check(proj, mesh, res, CATALOG)
    assert rep.overall_status == "PASS"
    noz = next(sc for sc in rep.support_checks if sc.support_id == "NOZ_API610")
    assert noz.allowable_moment_nm is not None

    # Tightening moment limit triggers FAIL even when force limit stays generous
    tight_sups = [
        s.model_copy(
            update={
                "allowable_force_n": (100_000.0, 100_000.0, 100_000.0),
                "allowable_moment_nm": (100.0, 100.0, 100.0),
            }
        )
        if s.id == "NOZ_API610"
        else s
        for s in proj.supports
    ]
    rep_fail = evaluate_code_check(
        proj.model_copy(update={"supports": tight_sups}), mesh, res, CATALOG
    )
    assert rep_fail.overall_status == "FAIL"
    assert rep_fail.summary_by_category["support_reactions"] > 1.0


def test_rooftop_chiller_wind_snow_equilibrium() -> None:
    client = TestClient(app)
    proj = EXAMPLE_PROJECTS["rooftop_chiller_frame"].model_dump(mode="json")
    resp = client.post("/analyze", json={"project": proj, "solver": "linear"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["code_check"]["overall_status"] == "PASS"

    for lc_id in ("LC_SNOW", "LC_WIND_X", "LC_WIND_Y"):
        tot_ext = body["applied_loads"][lc_id]["total_applied_force_n"]
        reacs = body["results"]["load_case_results"][lc_id]["support_reactions"].values()
        assert sum(r["fx"] for r in reacs) + tot_ext[0] == pytest.approx(0.0, abs=1e-2)
        assert sum(r["fy"] for r in reacs) + tot_ext[1] == pytest.approx(0.0, abs=1e-2)
        assert sum(r["fz"] for r in reacs) + tot_ext[2] == pytest.approx(0.0, abs=1e-2)


def test_chiller_compensator_pressure_thrust_and_thermal_relief() -> None:
    proj = EXAMPLE_PROJECTS["chiller_compensator_header"]
    mesh = generate_mesh(proj, CATALOG, max_element_length=0.5, bend_subdivisions=8)
    res = SOLVER.solve(proj, mesh, CATALOG)
    rep = evaluate_code_check(proj, mesh, res, CATALOG)
    assert rep.overall_status == "PASS"

    # 16 bar * 0.0240 m^2 = 38.4 kN outward pressure thrust at each main anchor
    fx_p1 = abs(res.load_case_results["LC_P"].support_reactions["FIX_1"].fx)
    fx_p2 = abs(res.load_case_results["LC_P"].support_reactions["FIX_2"].fx)
    assert fx_p1 == pytest.approx(38_400.0, rel=0.02)
    assert fx_p2 == pytest.approx(38_400.0, rel=0.02)

    # Bellows absorbs thermal expansion (axial force << fully restrained pipe ~400 kN)
    fx_t1 = abs(res.load_case_results["LC_T"].support_reactions["FIX_1"].fx)
    assert fx_t1 < 2_500.0
