"""Canonical load cases and load combinations. All units SI."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field


class NodalLoad(BaseModel):
    """Concentrated global force [N] and moment [Nm] applied at a project node."""

    node_id: str
    force: tuple[float, float, float] = (0.0, 0.0, 0.0)
    moment: tuple[float, float, float] = (0.0, 0.0, 0.0)


class GravityLoadCase(BaseModel):
    kind: Literal["gravity"] = "gravity"
    id: str
    name: str
    include_pipe: bool = True
    include_fluid: bool = True
    include_insulation: bool = True
    scale: float = 1.0


class PressureLoadCase(BaseModel):
    kind: Literal["pressure"] = "pressure"
    id: str
    name: str
    internal_pressure_pa: float = Field(ge=0.0)


class ThermalLoadCase(BaseModel):
    kind: Literal["thermal"] = "thermal"
    id: str
    name: str
    operating_temperature_c: float
    ref_temperature_c: float | None = None


class SeismicStaticLoadCase(BaseModel):
    kind: Literal["seismic_static"] = "seismic_static"
    id: str
    name: str
    accel_g: tuple[float, float, float]


class SeismicSpectrumLoadCase(BaseModel):
    """EC8 Type-1 modal response spectrum seismic load case."""

    kind: Literal["seismic_spectrum"] = "seismic_spectrum"
    id: str
    name: str
    a_g_mps2: float = Field(gt=0.0)
    soil_class: Literal["A", "B", "C", "D", "E"] = "B"
    damping_ratio: float = Field(default=0.05, gt=0.0, lt=0.5)
    behavior_q: float = Field(default=1.5, ge=1.0)
    n_modes: int = Field(default=8, ge=1, le=50)
    combination_rule: Literal["CQC", "SRSS"] = "CQC"
    directions: tuple[float, float, float] = (1.0, 1.0, 0.3)


class PointLoadCase(BaseModel):
    kind: Literal["point_load"] = "point_load"
    id: str
    name: str
    loads: list[NodalLoad] = Field(default_factory=list)


class WaterHammerLoadCase(BaseModel):
    """Water hammer (Druckstoß) surge pressure and unbalanced nodal thrust load case."""

    kind: Literal["water_hammer"] = "water_hammer"
    id: str
    name: str
    delta_velocity_mps: float = Field(default=1.5, ge=0.0)
    wave_speed_mps: float = Field(default=1100.0, gt=0.0)
    surge_pressure_pa: float | None = Field(default=None, ge=0.0)
    daf: float = Field(default=1.5, ge=1.0)
    target_node_ids: list[str] | None = None


class StartupShutdownLoadCase(BaseModel):
    """Startup / shutdown / thermal cycle (An-/Abfahren) load case."""

    kind: Literal["startup_shutdown"] = "startup_shutdown"
    id: str
    name: str
    mode: Literal["startup", "shutdown", "cycle"] = "cycle"
    t_min_c: float = 20.0
    t_max_c: float = 150.0
    p_min_pa: float = Field(default=0.0, ge=0.0)
    p_max_pa: float = Field(default=0.0, ge=0.0)
    n_cycles: int = Field(default=1000, ge=1)
    radial_temp_gradient_k: float = Field(default=0.0, ge=0.0)


class WindLoadCase(BaseModel):
    """EN 1991-1-4 distributed wind load case on exposed pipes or equipment frames."""

    kind: Literal["wind"] = "wind"
    id: str
    name: str
    dynamic_pressure_pa: float = Field(default=800.0, ge=0.0)
    drag_coeff: float = Field(default=1.2, gt=0.0)
    direction: tuple[float, float, float] = (1.0, 0.0, 0.0)
    projected_height_m: float | None = Field(default=None, gt=0.0)


class SnowLoadCase(BaseModel):
    """EN 1991-1-3 distributed snow load case on horizontal frames or roof racks."""

    kind: Literal["snow"] = "snow"
    id: str
    name: str
    snow_load_pa: float = Field(default=1500.0, ge=0.0)
    tributary_width_m: float = Field(default=1.0, gt=0.0)
    direction: tuple[float, float, float] = (0.0, 0.0, -1.0)


LoadCase = Annotated[
    GravityLoadCase
    | PressureLoadCase
    | ThermalLoadCase
    | SeismicStaticLoadCase
    | SeismicSpectrumLoadCase
    | PointLoadCase
    | WaterHammerLoadCase
    | StartupShutdownLoadCase
    | WindLoadCase
    | SnowLoadCase,
    Field(discriminator="kind"),
]


class LoadCombination(BaseModel):
    """Linear superposition of load cases with partial factors."""

    id: str
    name: str
    category: Literal["sustained", "occasional", "expansion", "operating", "fatigue"]
    factors: dict[str, float]
