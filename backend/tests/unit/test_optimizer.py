"""Unit and API tests for Phase 4 support, span, nozzle-load, and girder-profile optimizer."""

from __future__ import annotations

from fastapi.testclient import TestClient

from pipestress.api.app import app
from pipestress.api.examples import get_example_projects
from pipestress.catalog import CatalogStore
from pipestress.model import (
    GravityLoadCase,
    Node,
    PipingProject,
    StraightPipeSegment,
    Support,
    ThermalLoadCase,
)
from pipestress.optimizer import OptimizationConfig, SupportOptimizer, compute_allowable_span_m


def _example_by_id(example_id: str) -> PipingProject:
    for ex in get_example_projects():
        if ex.id == example_id:
            return ex.project.model_copy(deep=True)
    raise KeyError(f"Example '{example_id}' not found.")


def test_allowable_span_calculation_steel_and_pe100() -> None:
    cat = CatalogStore.default()
    steel_seg = StraightPipeSegment(
        id="S_STEEL",
        start_node_id="N1",
        end_node_id="N2",
        section_id="EN10220_DN100",
        material_id="P235GH",
        fluid_id="water",
    )
    pe_seg = StraightPipeSegment(
        id="S_PE",
        start_node_id="N1",
        end_node_id="N2",
        section_id="PE100_SDR11_d110",
        material_id="PE100_LONGTERM",
        fluid_id="brine_glycol_25",
    )
    l_steel = compute_allowable_span_m(steel_seg, cat, t_op_c=80.0)
    l_pe = compute_allowable_span_m(pe_seg, cat, t_op_c=10.0)
    l_override = compute_allowable_span_m(steel_seg, cat, t_op_c=80.0, max_span_override=2.5)

    assert 3.0 <= l_steel <= 8.0
    assert 0.8 <= l_pe < l_steel
    assert l_override == 2.5


def test_optimizer_reduces_redundant_supports_and_respects_span() -> None:
    cat = CatalogStore.default()
    proj = PipingProject(
        id="redundant_run",
        name="Überlagerte Gerade DN100",
        domain="plant",
        design_code="EN13480-3",
        nodes=[Node(id="N0", coords=(0.0, 0.0, 2.0)), Node(id="N1", coords=(8.0, 0.0, 2.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N0",
                end_node_id="N1",
                section_id="EN10220_DN100",
                material_id="P235GH",
                fluid_id="water",
            )
        ],
        supports=[
            Support.fixed_point("FIX_0", "N0"),
            Support.fixed_point("FIX_1", "N1"),
            *[
                Support(
                    id=f"SLD_{i}",
                    segment_id="S1",
                    s=round(i / 6.0, 3),
                    support_type="Sliding",
                    restraints=Support.sliding("tmp", "N0").restraints,
                )
                for i in range(1, 6)
            ],
        ],
        load_cases=[
            GravityLoadCase(id="LC_G", name="Eigengewicht"),
            ThermalLoadCase(id="LC_T", name="Thermik", operating_temperature_c=60.0),
        ],
    )
    opt = SupportOptimizer()
    rep = opt.optimize(
        proj,
        cat,
        OptimizationConfig(goal="min_supports", max_span_m=4.5, max_iterations=30, seed=7),
    )

    assert rep.baseline.total_supports == 7
    assert rep.best.total_supports < rep.baseline.total_supports
    assert rep.best.overall_status == "PASS"
    assert rep.best.span_violations == 0
    assert rep.best.max_span_m <= 4.5 + 1e-6


def test_optimizer_minimizes_pump_nozzle_loads() -> None:
    cat = CatalogStore.default()
    proj = _example_by_id("pump_nozzle_skid")
    opt = SupportOptimizer()
    rep = opt.optimize(
        proj,
        cat,
        OptimizationConfig(goal="min_nozzle_loads", max_iterations=32, seed=42),
    )

    assert rep.best.overall_status == "PASS"
    assert rep.best.nozzle_max_force_kn <= rep.baseline.nozzle_max_force_kn + 0.05
    assert any(s.id == "NOZ_API610" for s in rep.variants[0].project.supports)


def test_optimizer_reduces_oversized_crane_girder_profile() -> None:
    cat = CatalogStore.default()
    proj = _example_by_id("crane_runway_3t")
    # Oversize all crane girder segments to HEB_240
    oversized_segs = [
        seg.model_copy(update={"section_id": "HEB_240"}) if seg.id.startswith("CR_") else seg
        for seg in proj.segments
    ]
    proj_big = proj.model_copy(update={"segments": oversized_segs})

    opt = SupportOptimizer()
    rep = opt.optimize(
        proj_big,
        cat,
        OptimizationConfig(goal="min_weight", optimize_profiles=True, max_iterations=12),
    )

    assert rep.best.overall_status == "PASS"
    assert rep.best.steel_mass_kg < rep.baseline.steel_mass_kg
    assert len(rep.variants[0].profile_changes) >= 1


def test_api_optimize_endpoint() -> None:
    proj = _example_by_id("plant_l_bend")
    client = TestClient(app)
    resp = client.post(
        "/optimize",
        json={
            "project": proj.model_dump(),
            "config": {"goal": "balanced", "max_iterations": 12, "top_k": 3},
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "baseline" in data
    assert "best" in data
    assert len(data["variants"]) >= 1
    assert data["evaluations"] >= 1
