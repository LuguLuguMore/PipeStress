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
    """Standard pipe or structural steel beam cross-section in SI meters."""

    id: str
    standard: str
    nominal_size: str
    domain: Literal["plant", "hvac", "district_heating"] = "plant"
    outer_diameter_m: float = Field(gt=0.0)
    wall_thickness_m: float = Field(gt=0.0)
    casing_outer_diameter_m: float | None = Field(default=None, gt=0.0)
    profile_shape: Literal["pipe", "box", "i_beam"] = "pipe"
    height_m: float | None = Field(default=None, gt=0.0)
    width_m: float | None = Field(default=None, gt=0.0)
    flange_thickness_m: float | None = Field(default=None, gt=0.0)
    web_thickness_m: float | None = Field(default=None, gt=0.0)

    @model_validator(mode="after")
    def _validate_wall(self) -> PipeSection:
        if self.profile_shape == "pipe" and 2.0 * self.wall_thickness_m >= self.outer_diameter_m:
            raise ValueError(
                f"PipeSection '{self.id}': 2 * wall_thickness_m must be < outer_diameter_m."
            )
        return self

    @property
    def outer_radius_m(self) -> float:
        return self.outer_diameter_m / 2.0

    @property
    def inner_diameter_m(self) -> float:
        return max(self.outer_diameter_m - 2.0 * self.wall_thickness_m, 0.0)

    @property
    def inner_radius_m(self) -> float:
        return self.inner_diameter_m / 2.0

    @property
    def mean_radius_m(self) -> float:
        return (self.outer_diameter_m - self.wall_thickness_m) / 2.0

    @property
    def _box_dims(self) -> tuple[float, float, float]:
        b = self.width_m or self.outer_diameter_m
        h = self.height_m or self.outer_diameter_m
        t = self.wall_thickness_m
        return b, h, t

    @property
    def _ibeam_dims(self) -> tuple[float, float, float, float]:
        h = self.height_m or self.outer_diameter_m
        b = self.width_m or self.outer_diameter_m
        tf = self.flange_thickness_m or self.wall_thickness_m
        tw = self.web_thickness_m or (0.6 * tf)
        return b, h, tf, tw

    @property
    def area_m2(self) -> float:
        if self.profile_shape == "box":
            b, h, t = self._box_dims
            return b * h - max(b - 2.0 * t, 0.0) * max(h - 2.0 * t, 0.0)
        if self.profile_shape == "i_beam":
            b, h, tf, tw = self._ibeam_dims
            return 2.0 * b * tf + max(h - 2.0 * tf, 0.0) * tw
        return math.pi * (self.outer_radius_m**2 - self.inner_radius_m**2)

    @property
    def inner_area_m2(self) -> float:
        if self.profile_shape != "pipe":
            return 0.0
        return math.pi * self.inner_radius_m**2

    @property
    def Iy_m4(self) -> float:  # noqa: N802
        """Strong-axis second moment of area (vertical bending in local x-z plane)."""
        if self.profile_shape == "box":
            b, h, t = self._box_dims
            bi, hi = max(b - 2.0 * t, 0.0), max(h - 2.0 * t, 0.0)
            return (b * h**3 - bi * hi**3) / 12.0
        if self.profile_shape == "i_beam":
            b, h, tf, tw = self._ibeam_dims
            hi = max(h - 2.0 * tf, 0.0)
            return (b * h**3 - (b - tw) * hi**3) / 12.0
        return (math.pi / 4.0) * (self.outer_radius_m**4 - self.inner_radius_m**4)

    @property
    def Iz_m4(self) -> float:  # noqa: N802
        """Weak-axis second moment of area (lateral bending in local x-y plane)."""
        if self.profile_shape == "box":
            b, h, t = self._box_dims
            bi, hi = max(b - 2.0 * t, 0.0), max(h - 2.0 * t, 0.0)
            return (h * b**3 - hi * bi**3) / 12.0
        if self.profile_shape == "i_beam":
            b, h, tf, tw = self._ibeam_dims
            hi = max(h - 2.0 * tf, 0.0)
            return (2.0 * tf * b**3 + hi * tw**3) / 12.0
        return self.Iy_m4

    @property
    def I_m4(self) -> float:  # noqa: N802
        return self.Iy_m4

    @property
    def J_m4(self) -> float:  # noqa: N802
        if self.profile_shape == "box":
            b, h, t = self._box_dims
            bm, hm = max(b - t, 1e-6), max(h - t, 1e-6)
            return 2.0 * t * (bm**2) * (hm**2) / (bm + hm)
        if self.profile_shape == "i_beam":
            b, h, tf, tw = self._ibeam_dims
            return (2.0 * b * tf**3 + max(h - tf, 0.0) * tw**3) / 3.0
        return 2.0 * self.Iy_m4

    @property
    def Wy_m3(self) -> float:  # noqa: N802
        if self.profile_shape in ("box", "i_beam"):
            h = self.height_m or self.outer_diameter_m
            return self.Iy_m4 / (0.5 * h)
        return self.Iy_m4 / self.outer_radius_m

    @property
    def Wz_m3(self) -> float:  # noqa: N802
        if self.profile_shape in ("box", "i_beam"):
            b = self.width_m or self.outer_diameter_m
            return self.Iz_m4 / (0.5 * b)
        return self.Wy_m3

    @property
    def W_m3(self) -> float:  # noqa: N802
        return self.Wy_m3

    def shear_factor(self, poisson: float = 0.3) -> float:
        """Timoshenko shear correction factor (Cowper for pipe, web ratio for I-beam)."""
        if self.profile_shape == "box":
            return 0.5
        if self.profile_shape == "i_beam":
            _, h, tf, tw = self._ibeam_dims
            web_area = max(h - 2.0 * tf, 0.0) * tw
            return max(0.2, web_area / max(self.area_m2, 1e-12))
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
