"""Unit tests for the piping catalog store, derived properties, and interpolation."""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path

import pytest

from pipestress.catalog import CatalogStore


def test_default_catalog_contains_all_domains() -> None:
    store = CatalogStore.default()
    sections = store.list_sections()
    assert len(sections) >= 20
    domains = {s.domain for s in sections}
    assert domains == {"plant", "hvac", "district_heating"}

    # Check representative entries across all 3 domains
    assert store.get_section("EN10220_DN100").outer_diameter_m == pytest.approx(0.1143)
    assert store.get_section("KMR_DN100_S1").casing_outer_diameter_m == pytest.approx(0.200)
    assert store.get_section("PE100_SDR11_d160").wall_thickness_m == pytest.approx(0.0146)
    assert store.get_section("PE100_SDR17_d160").wall_thickness_m == pytest.approx(0.0095)
    assert store.get_section("CU_28x1.5").standard == "EN 1057"

    assert store.get_material("P235GH").density_kg_m3 == pytest.approx(7850.0)
    assert store.get_material("1.4301").standard == "EN 10216-5"
    assert store.get_material("PE100").E_at(20.0) == pytest.approx(1000.0e6)
    assert store.get_material("PE100_LONGTERM").E_at(20.0) == pytest.approx(240.0e6)
    assert store.get_material("PE100").alpha_at(20.0) == pytest.approx(1.8e-4)
    assert store.get_fluid("water").density_at(20.0) == pytest.approx(998.2)
    assert store.get_fluid("brine_glycol_25").density_at(10.0) == pytest.approx(1035.0)
    assert store.get_fluid("brine_glycol_25").density_at(5.0) == pytest.approx(1037.0)
    assert store.get_insulation("mineral_wool_60").thickness_m == pytest.approx(0.060)
    assert store.get_soil_profile("sand_medium").friction_mu == pytest.approx(0.45)


def test_pipe_section_geometric_properties() -> None:
    store = CatalogStore.default()
    sec = store.get_section("EN10220_DN100")
    r_o = 0.1143 / 2.0
    r_i = (0.1143 - 2.0 * 0.0036) / 2.0

    expected_a = math.pi * (r_o**2 - r_i**2)
    expected_i = (math.pi / 4.0) * (r_o**4 - r_i**4)
    expected_j = 2.0 * expected_i
    expected_w = expected_i / r_o

    assert sec.inner_diameter_m == pytest.approx(0.1143 - 0.0072)
    assert sec.area_m2 == pytest.approx(expected_a, rel=1e-12)
    assert sec.I_m4 == pytest.approx(expected_i, rel=1e-12)
    assert sec.J_m4 == pytest.approx(expected_j, rel=1e-12)
    assert sec.W_m3 == pytest.approx(expected_w, rel=1e-12)

    kappa = sec.shear_factor(0.30)
    # Thin-walled hollow pipe Cowper factor should be slightly above 0.5
    assert 0.50 < kappa < 0.60


def test_material_temperature_interpolation() -> None:
    store = CatalogStore.default()
    mat = store.get_material("P235GH")

    # Exact breakpoints
    assert mat.E_at(20.0) == pytest.approx(212.0e9)
    assert mat.E_at(200.0) == pytest.approx(199.0e9)

    # Midpoint interpolation between 100 °C (207 GPa) and 200 °C (199 GPa)
    assert mat.E_at(150.0) == pytest.approx(203.0e9)
    assert mat.alpha_at(150.0) == pytest.approx(11.9e-6)

    # Clamped outside defined curve range
    assert mat.E_at(-50.0) == pytest.approx(212.0e9)
    assert mat.E_at(600.0) == pytest.approx(184.0e9)


def test_overlay_and_sqlite_export(tmp_path: Path) -> None:
    overlay_path = tmp_path / "custom.yaml"
    overlay_path.write_text(
        """
sections:
  - id: CUSTOM_PIPE_1
    standard: COMPANY
    nominal_size: DN123
    domain: plant
    outer_diameter_m: 0.140
    wall_thickness_m: 0.005
""",
        encoding="utf-8",
    )

    store = CatalogStore.default()
    store.load_overlay(overlay_path)
    assert store.get_section("CUSTOM_PIPE_1").outer_diameter_m == pytest.approx(0.140)

    db_path = tmp_path / "catalog.sqlite3"
    store.export_sqlite(db_path)
    assert db_path.is_file()

    conn = sqlite3.connect(str(db_path))
    try:
        count = conn.execute("SELECT COUNT(*) FROM pipe_sections").fetchone()[0]
        assert count == len(store.list_sections())
        row = conn.execute(
            "SELECT outer_diameter_m FROM pipe_sections WHERE id = 'CUSTOM_PIPE_1'"
        ).fetchone()
        assert row[0] == pytest.approx(0.140)
    finally:
        conn.close()
