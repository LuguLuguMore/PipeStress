"""Catalog Pydantic models with derived geometric properties and interpolation helpers."""

from __future__ import annotations

import math
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field, model_validator


def _interpolate_curve(curve: list[tuple[float, float]], temp_c: float) -> float:
    """Piecewise linear interpolation over sorted (temp_c, value) points, clamped at ends."""
    sorted_pts = sorted(curve, key=lambda p: p[0])
    temps = [p[0] for p in sorted_pts]
    vals = [p[1] for p in sorted_pts]
    return float(np.interp(temp_c, temps, vals))


class PipeSection(BaseModel):
    """Standard circular pipe cross-section in SI meters."""

    id: str
    standard: str
    nominal_size: str
    domain: Literal["plant", "hvac", "district_heating"] = "plant"
    outer_diameter_m: float = Field(gt=0.0)
    wall_thickness_m: float = Field(gt=0.0)
    casing_outer_diameter_m: float | None = Field(default=None, gt=0.0)

    @model_validator(mode="after")
    def _validate_wall(self) -> PipeSection:
        if 2.0 * self.wall_thickness_m >= self.outer_diameter_m:
            raise ValueError(
                f"PipeSection '{self.id}': 2 * wall_thickness_m must be < outer_diameter_m."
            )
        return self

    @property
    def outer_radius_m(self) -> float:
        return self.outer_diameter_m / 2.0

    @property
    def inner_diameter_m(self) -> float:
        return self.outer_diameter_m - 2.0 * self.wall_thickness_m

    @property
    def inner_radius_m(self) -> float:
        return self.inner_diameter_m / 2.0

    @property
    def mean_radius_m(self) -> float:
        return (self.outer_diameter_m - self.wall_thickness_m) / 2.0

    @property
    def area_m2(self) -> float:
        return math.pi * (self.outer_radius_m**2 - self.inner_radius_m**2)

    @property
    def inner_area_m2(self) -> float:
        return math.pi * self.inner_radius_m**2

    @property
    def I_m4(self) -> float:  # noqa: N802
        return (math.pi / 4.0) * (self.outer_radius_m**4 - self.inner_radius_m**4)

    @property
    def J_m4(self) -> float:  # noqa: N802
        return 2.0 * self.I_m4

    @property
    def W_m3(self) -> float:  # noqa: N802
        return self.I_m4 / self.outer_radius_m

    def shear_factor(self, poisson: float = 0.3) -> float:
        """Cowper's Timoshenko shear correction factor for a hollow circular section."""
        m = self.inner_radius_m / self.outer_radius_m
        m2 = m * m
        one_plus_m2_sq = (1.0 + m2) ** 2
        num = 6.0 * (1.0 + poisson) * one_plus_m2_sq
        den = (7.0 + 6.0 * poisson) * one_plus_m2_sq + (20.0 + 12.0 * poisson) * m2
        return num / den


class Material(BaseModel):
    """Piping material with temperature-dependent mechanical curves (SI units)."""

    id: str
    standard: str
    description: str = ""
    density_kg_m3: float = Field(gt=0.0)
    poisson: float = Field(gt=0.0, lt=0.5)
    e_curve: list[tuple[float, float]] = Field(min_length=1)
    alpha_curve: list[tuple[float, float]] = Field(min_length=1)
    rp02_curve: list[tuple[float, float]] = Field(min_length=1)
    f_allow_curve: list[tuple[float, float]] = Field(min_length=1)

    def E_at(self, temp_c: float) -> float:  # noqa: N802
        return _interpolate_curve(self.e_curve, temp_c)

    def alpha_at(self, temp_c: float) -> float:
        return _interpolate_curve(self.alpha_curve, temp_c)

    def rp02_at(self, temp_c: float) -> float:
        return _interpolate_curve(self.rp02_curve, temp_c)

    def f_allow_at(self, temp_c: float) -> float:
        return _interpolate_curve(self.f_allow_curve, temp_c)

    def G_at(self, temp_c: float) -> float:  # noqa: N802
        return self.E_at(temp_c) / (2.0 * (1.0 + self.poisson))


class Fluid(BaseModel):
    """Conveyed fluid with temperature-dependent density [kg/m3]."""

    id: str
    name: str
    phase: Literal["liquid", "gas"] = "liquid"
    density_curve: list[tuple[float, float]] = Field(min_length=1)

    def density_at(self, temp_c: float) -> float:
        return _interpolate_curve(self.density_curve, temp_c)


class Insulation(BaseModel):
    """Pipe thermal insulation and optional sheet-metal cladding."""

    id: str
    name: str
    thickness_m: float = Field(gt=0.0)
    density_kg_m3: float = Field(ge=0.0)
    cladding_mass_kg_m2: float = Field(default=0.0, ge=0.0)


class SoilProfile(BaseModel):
    """Soil parameter set for buried district heating pipes (EN 13941)."""

    id: str
    name: str
    unit_weight_n_m3: float = Field(gt=0.0)
    friction_angle_deg: float = Field(gt=0.0, lt=90.0)
    friction_mu: float = Field(ge=0.0)
    subgrade_modulus_pa_m: float = Field(gt=0.0)
