"""Unit tests for modal analysis, EC8 Type-1 response spectrum, and nonlinear code_aster gen."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from pipestress.api.examples import EXAMPLE_PROJECTS
from pipestress.catalog import CatalogStore
from pipestress.codes import ec8_spectrum_freq_curve, ec8_type1_accel_mps2
from pipestress.meshing import generate_mesh
from pipestress.model import (
    DofRestraints,
    DofSpec,
    GravityLoadCase,
    Node,
    PipingProject,
    SeismicSpectrumLoadCase,
    StraightPipeSegment,
    Support,
)
from pipestress.solvers import CodeAsterGenerator, LinearBeamSolver

CATALOG = CatalogStore.default()
SOLVER = LinearBeamSolver()


def test_ec8_type1_spectrum_formula() -> None:
    # Soil B: S = 1.20, T_B = 0.15, T_C = 0.50, T_D = 2.0
    a_g = 2.0
    plateau = ec8_type1_accel_mps2(0.30, a_g, soil_class="B", damping_ratio=0.05, behavior_q=1.0)
    assert plateau == pytest.approx(2.5 * 1.20 * a_g, rel=1e-9)

    # With q = 2.0
    plateau_q2 = ec8_type1_accel_mps2(
        0.30, a_g, soil_class="B", damping_ratio=0.05, behavior_q=2.0
    )
    assert plateau_q2 == pytest.approx(0.5 * plateau, rel=1e-9)

    # Higher damping (10%) lowers eta = sqrt(10 / 15)
    plateau_d10 = ec8_type1_accel_mps2(
        0.30, a_g, soil_class="B", damping_ratio=0.10, behavior_q=1.0
    )
    assert plateau_d10 == pytest.approx(plateau * math.sqrt(10.0 / 15.0), rel=1e-9)

    curve = ec8_spectrum_freq_curve(a_g, soil_class="B", damping_ratio=0.05, behavior_q=1.5)
    assert len(curve) >= 40
    assert curve[0][0] == pytest.approx(0.1)
    assert curve[-1][0] == pytest.approx(100.0)
    # Frequencies must be strictly increasing
    assert all(curve[i][0] < curve[i + 1][0] for i in range(len(curve) - 1))


def test_cantilever_analytical_fundamental_frequency() -> None:
    """Euler-Bernoulli cantilever f_1 = (1.8751^2 / (2*pi*L^2)) * sqrt(E*I / (rho*A))."""
    length = 4.0
    sec = CATALOG.get_section("EN10220_DN100")
    mat = CATALOG.get_material("P235GH")
    f1_exact = (
        (1.87510407**2)
        / (2.0 * math.pi * length * length)
        * math.sqrt((mat.E_at(20.0) * sec.I_m4) / (mat.density_kg_m3 * sec.area_m2))
    )

    project = PipingProject(
        id="modal_cant",
        name="Cantilever modal",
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
        supports=[Support.fixed_point("FIX1", "N1")],
        load_cases=[
            SeismicSpectrumLoadCase(
                id="LC_SPEC",
                name="EC8",
                a_g_mps2=1.6,
                soil_class="B",
                n_modes=6,
                combination_rule="CQC",
            )
        ],
    )
    mesh = generate_mesh(project, CATALOG, max_element_length=0.5)
    res = SOLVER.solve(project, mesh, CATALOG)

    assert len(res.modal_results) >= 4
    # First bending modes (two orthogonal planes) should match analytical f1 within 2%
    assert res.modal_results[0].frequency_hz == pytest.approx(f1_exact, rel=0.02)
    assert res.load_case_results["LC_SPEC"].max_displacement_m > 0.0


def test_code_aster_generates_modal_and_nonlinear_commands(tmp_path: Path) -> None:
    gen = CodeAsterGenerator()

    # 1. Modal + EC8 spectrum
    p_modal = EXAMPLE_PROJECTS["hvac_seismic"]
    m_modal = generate_mesh(p_modal, CATALOG, max_element_length=0.5, bend_subdivisions=8)
    files_m = gen.generate_job(p_modal, m_modal, CATALOG, tmp_path / "modal", job_id="modal")
    comm_m = files_m.comm_path.read_text(encoding="utf-8")
    assert "CALC_MODES" in comm_m
    assert "COMB_SISM_MODAL" in comm_m
    assert "RECU_TABLE" in comm_m
    assert "modes_LC_SPEC.csv" in files_m.export_path.read_text(encoding="utf-8")

    # 2. Unilateral lift-off + friction (DIS_CONTACT / DIS_CHOC)
    p_nl = EXAMPLE_PROJECTS["plant_nonlinear_liftoff"]
    m_nl = generate_mesh(p_nl, CATALOG, max_element_length=0.5)
    files_nl = gen.generate_job(p_nl, m_nl, CATALOG, tmp_path / "nl", job_id="nl")
    comm_nl = files_nl.comm_path.read_text(encoding="utf-8")
    assert "STAT_NON_LINE" in comm_nl
    assert "DIS_CONTACT" in comm_nl
    assert "DIS_CHOC" in comm_nl

    # 3. Buried district heating soil springs (DIS_ECRO_CINE)
    p_soil = PipingProject(
        id="soil_gen",
        name="Soil springs",
        nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(4.0, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="KMR_DN150_S1",
                material_id="P235GH",
                fluid_id="water",
                soil_profile_id="sand_medium",
            )
        ],
        supports=[
            Support.fixed_point("FIX1", "N1"),
            Support(
                id="SLD1",
                node_id="N2",
                support_type="Sliding",
                restraints=DofRestraints(uz=DofSpec(kind="unilateral", direction="-")),
                friction_mu=0.3,
            ),
        ],
        load_cases=[GravityLoadCase(id="LC_G", name="G")],
    )
    m_soil = generate_mesh(p_soil, CATALOG, max_element_length=1.0)
    files_s = gen.generate_job(p_soil, m_soil, CATALOG, tmp_path / "soil", job_id="soil")
    comm_s = files_s.comm_path.read_text(encoding="utf-8")
    assert "DIS_ECRO_CINE" in comm_s
    assert "STAT_NON_LINE" in comm_s
