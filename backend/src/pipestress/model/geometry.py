"""Canonical geometry primitives (nodes and pipe segments). All units SI."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator


class Node(BaseModel):
    """3D piping topology node with coordinates in meters."""

    id: str
    coords: tuple[float, float, float]
    role: Literal["standard", "nozzle", "tee", "support_candidate"] = "standard"


class _SegmentBase(BaseModel):
    id: str
    start_node_id: str
    end_node_id: str
    section_id: str
    material_id: str
    fluid_id: str | None = None
    insulation_id: str | None = None
    soil_profile_id: str | None = None


class StraightPipeSegment(_SegmentBase):
    """Straight pipe span between start_node_id and end_node_id."""

    kind: Literal["straight"] = "straight"


class BendSegment(_SegmentBase):
    """Circular pipe bend defined by radius and either tangent point or arc center."""

    kind: Literal["bend"] = "bend"
    radius: float = Field(gt=0.0)
    bend_type: Literal["3D", "5D", "mitre", "custom"] = "3D"
    tangent_coords: tuple[float, float, float] | None = None
    center_coords: tuple[float, float, float] | None = None
    flexibility_factor_override: float | None = Field(default=None, ge=1.0)
    sif_override: float | None = Field(default=None, ge=1.0)

    @model_validator(mode="after")
    def _require_arc_definition(self) -> BendSegment:
        if self.tangent_coords is None and self.center_coords is None:
            raise ValueError(
                f"BendSegment '{self.id}' requires either tangent_coords or center_coords."
            )
        return self


class RigidComponentSegment(_SegmentBase):
    """Valve, flange assembly, or rigid inline fitting with lumped mass."""

    kind: Literal["rigid"] = "rigid"
    mass_kg: float = Field(default=0.0, ge=0.0)
    stiffness_multiplier: float = Field(default=100.0, ge=1.0)


class CompensatorSegment(_SegmentBase):
    """Expansion joint / compensator with linear stiffness parameters."""

    kind: Literal["compensator"] = "compensator"
    axial_stiffness: float = Field(gt=0.0)
    lateral_stiffness: float = Field(gt=0.0)
    angular_stiffness: float = Field(gt=0.0)
    effective_area_m2: float = Field(default=0.0, ge=0.0)


Segment = Annotated[
    StraightPipeSegment | BendSegment | RigidComponentSegment | CompensatorSegment,
    Field(discriminator="kind"),
]
