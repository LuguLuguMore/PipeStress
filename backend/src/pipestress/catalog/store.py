"""CatalogStore backed by versioned YAML seeds, optional overlays, and SQLite export."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import yaml

from .models import Fluid, Insulation, Material, PipeSection, SoilProfile

SEEDS_DIR = Path(__file__).resolve().parent / "seeds"


class CatalogStore:
    """In-memory catalog repository loaded from YAML seeds and optional user overlays."""

    def __init__(self) -> None:
        self._sections: dict[str, PipeSection] = {}
        self._materials: dict[str, Material] = {}
        self._fluids: dict[str, Fluid] = {}
        self._insulations: dict[str, Insulation] = {}
        self._soil_profiles: dict[str, SoilProfile] = {}

    @classmethod
    def default(cls) -> CatalogStore:
        """Load the bundled standard catalog seed files."""
        store = cls()
        store.load_directory(SEEDS_DIR)
        return store

    def load_directory(self, directory: Path) -> None:
        """Load any present catalog YAML files from a directory (merging/overriding by id)."""
        mapping = (
            ("pipe_sections.yaml", "sections", PipeSection, self._sections),
            ("materials.yaml", "materials", Material, self._materials),
            ("fluids.yaml", "fluids", Fluid, self._fluids),
            ("insulations.yaml", "insulations", Insulation, self._insulations),
            ("soil_profiles.yaml", "soil_profiles", SoilProfile, self._soil_profiles),
        )
        for filename, key, model_cls, target in mapping:
            path = directory / filename
            if not path.is_file():
                continue
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            for entry in raw.get(key, []):
                obj = model_cls.model_validate(entry)
                target[obj.id] = obj

    def load_overlay(self, path: Path) -> None:
        """Load a user/company overlay YAML file or directory."""
        if path.is_dir():
            self.load_directory(path)
            return
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for entry in raw.get("sections", []):
            sec = PipeSection.model_validate(entry)
            self._sections[sec.id] = sec
        for entry in raw.get("materials", []):
            mat = Material.model_validate(entry)
            self._materials[mat.id] = mat
        for entry in raw.get("fluids", []):
            fld = Fluid.model_validate(entry)
            self._fluids[fld.id] = fld
        for entry in raw.get("insulations", []):
            ins = Insulation.model_validate(entry)
            self._insulations[ins.id] = ins
        for entry in raw.get("soil_profiles", []):
            soil = SoilProfile.model_validate(entry)
            self._soil_profiles[soil.id] = soil

    def get_section(self, section_id: str) -> PipeSection:
        if section_id not in self._sections:
            raise KeyError(f"Unknown pipe section id: '{section_id}'.")
        return self._sections[section_id]

    def get_material(self, material_id: str) -> Material:
        if material_id not in self._materials:
            raise KeyError(f"Unknown material id: '{material_id}'.")
        return self._materials[material_id]

    def get_fluid(self, fluid_id: str) -> Fluid:
        if fluid_id not in self._fluids:
            raise KeyError(f"Unknown fluid id: '{fluid_id}'.")
        return self._fluids[fluid_id]

    def get_insulation(self, insulation_id: str) -> Insulation:
        if insulation_id not in self._insulations:
            raise KeyError(f"Unknown insulation id: '{insulation_id}'.")
        return self._insulations[insulation_id]

    def get_soil_profile(self, soil_id: str) -> SoilProfile:
        if soil_id not in self._soil_profiles:
            raise KeyError(f"Unknown soil profile id: '{soil_id}'.")
        return self._soil_profiles[soil_id]

    def list_sections(self) -> list[PipeSection]:
        return list(self._sections.values())

    def list_materials(self) -> list[Material]:
        return list(self._materials.values())

    def list_fluids(self) -> list[Fluid]:
        return list(self._fluids.values())

    def list_insulations(self) -> list[Insulation]:
        return list(self._insulations.values())

    def list_soil_profiles(self) -> list[SoilProfile]:
        return list(self._soil_profiles.values())

    def export_sqlite(self, db_path: Path) -> Path:
        """Compile the current catalog contents into an indexed SQLite database."""
        db_path.parent.mkdir(parents=True, exist_ok=True)
        if db_path.exists():
            db_path.unlink()

        conn = sqlite3.connect(str(db_path))
        try:
            cur = conn.cursor()
            cur.executescript(
                """
                CREATE TABLE pipe_sections (
                    id TEXT PRIMARY KEY,
                    standard TEXT NOT NULL,
                    nominal_size TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    outer_diameter_m REAL NOT NULL,
                    wall_thickness_m REAL NOT NULL,
                    casing_outer_diameter_m REAL
                );
                CREATE TABLE materials (
                    id TEXT PRIMARY KEY,
                    standard TEXT NOT NULL,
                    description TEXT NOT NULL,
                    density_kg_m3 REAL NOT NULL,
                    poisson REAL NOT NULL,
                    data_json TEXT NOT NULL
                );
                CREATE TABLE fluids (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    phase TEXT NOT NULL,
                    data_json TEXT NOT NULL
                );
                CREATE TABLE insulations (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    thickness_m REAL NOT NULL,
                    density_kg_m3 REAL NOT NULL,
                    cladding_mass_kg_m2 REAL NOT NULL
                );
                CREATE TABLE soil_profiles (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    unit_weight_n_m3 REAL NOT NULL,
                    friction_angle_deg REAL NOT NULL,
                    friction_mu REAL NOT NULL,
                    subgrade_modulus_pa_m REAL NOT NULL
                );
                """
            )
            for s in self._sections.values():
                cur.execute(
                    "INSERT INTO pipe_sections VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        s.id,
                        s.standard,
                        s.nominal_size,
                        s.domain,
                        s.outer_diameter_m,
                        s.wall_thickness_m,
                        s.casing_outer_diameter_m,
                    ),
                )
            for m in self._materials.values():
                cur.execute(
                    "INSERT INTO materials VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        m.id,
                        m.standard,
                        m.description,
                        m.density_kg_m3,
                        m.poisson,
                        json.dumps(m.model_dump()),
                    ),
                )
            for f in self._fluids.values():
                cur.execute(
                    "INSERT INTO fluids VALUES (?, ?, ?, ?)",
                    (f.id, f.name, f.phase, json.dumps(f.model_dump())),
                )
            for ins in self._insulations.values():
                cur.execute(
                    "INSERT INTO insulations VALUES (?, ?, ?, ?, ?)",
                    (
                        ins.id,
                        ins.name,
                        ins.thickness_m,
                        ins.density_kg_m3,
                        ins.cladding_mass_kg_m2,
                    ),
                )
            for sp in self._soil_profiles.values():
                cur.execute(
                    "INSERT INTO soil_profiles VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        sp.id,
                        sp.name,
                        sp.unit_weight_n_m3,
                        sp.friction_angle_deg,
                        sp.friction_mu,
                        sp.subgrade_modulus_pa_m,
                    ),
                )
            conn.commit()
        finally:
            conn.close()
        return db_path
