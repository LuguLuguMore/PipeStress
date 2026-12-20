"""Canonical piping support and 6-DOF restraint models. All units SI."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

Axis = Literal["x", "y", "z"]
SupportType = Literal[
    "FixedPoint",
    "Sliding",
    "Guide",
    "AxialStop",
    "SpringHanger",
    "ConstantHanger",
    "Snubber",
    "RodHanger",
]


class DofSpec(BaseModel):
    """Boundary condition specification for a single degree of freedom."""

    kind: Literal["free", "rigid", "spring", "gap", "unilateral"] = "free"
    stiffness: float | None = None
    gap: float | None = Field(default=None, ge=0.0)
    direction: Literal["+", "-"] | None = None

    @model_validator(mode="after")
    def _validate_spec(self) -> DofSpec:
        if self.kind == "spring" and (self.stiffness is None or self.stiffness <= 0.0):
            raise ValueError("Spring DOF requires a strictly positive stiffness [N/m or Nm/rad].")
        if self.kind == "unilateral" and self.direction not in ("+", "-"):
            raise ValueError("Unilateral DOF requires direction '+' or '-'.")
        return self


class DofRestraints(BaseModel):
    """Global 6-DOF restraint specifications (ux, uy, uz, rx, ry, rz)."""

    ux: DofSpec = Field(default_factory=DofSpec)
    uy: DofSpec = Field(default_factory=DofSpec)
    uz: DofSpec = Field(default_factory=DofSpec)
    rx: DofSpec = Field(default_factory=DofSpec)
    ry: DofSpec = Field(default_factory=DofSpec)
    rz: DofSpec = Field(default_factory=DofSpec)

    def as_tuple(self) -> tuple[DofSpec, DofSpec, DofSpec, DofSpec, DofSpec, DofSpec]:
        return (self.ux, self.uy, self.uz, self.rx, self.ry, self.rz)


class Support(BaseModel):
    """Pipe support attached to a node or parametrically along a segment."""

    id: str
    node_id: str | None = None
    segment_id: str | None = None
    s: float | None = Field(default=None, ge=0.0, le=1.0)
    source: Literal["from_model", "generated"] = "from_model"
    locked: bool = False
    support_type: SupportType = "FixedPoint"
    restraints: DofRestraints = Field(default_factory=DofRestraints)
    friction_mu: float = Field(default=0.0, ge=0.0)
    allowable_force_n: tuple[float, float, float] | None = None
    allowable_moment_nm: tuple[float, float, float] | None = None

    @model_validator(mode="after")
    def _validate_attachment(self) -> Support:
        has_node = self.node_id is not None
        has_seg = self.segment_id is not None and self.s is not None
        if has_node == has_seg:
            raise ValueError(
                f"Support '{self.id}' must specify either node_id OR (segment_id and s)."
            )
        if self.segment_id is not None and self.s is None:
            raise ValueError(f"Support '{self.id}' specifies segment_id without s.")
        if self.s is not None and self.segment_id is None:
            raise ValueError(f"Support '{self.id}' specifies s without segment_id.")
        return self

    @classmethod
    def fixed_point(
        cls,
        id: str,
        node_id: str,
        *,
        source: Literal["from_model", "generated"] = "from_model",
        locked: bool = False,
    ) -> Support:
        rigid = DofSpec(kind="rigid")
        return cls(
            id=id,
            node_id=node_id,
            source=source,
            locked=locked,
            support_type="FixedPoint",
            restraints=DofRestraints(ux=rigid, uy=rigid, uz=rigid, rx=rigid, ry=rigid, rz=rigid),
        )

    @classmethod
    def pinned(
        cls,
        id: str,
        node_id: str,
        *,
        source: Literal["from_model", "generated"] = "from_model",
        locked: bool = False,
    ) -> Support:
        rigid = DofSpec(kind="rigid")
        return cls(
            id=id,
            node_id=node_id,
            source=source,
            locked=locked,
            support_type="FixedPoint",
            restraints=DofRestraints(ux=rigid, uy=rigid, uz=rigid),
        )

    @classmethod
    def sliding(
        cls,
        id: str,
        node_id: str,
        *,
        vertical_axis: Axis = "z",
        friction_mu: float = 0.0,
        source: Literal["from_model", "generated"] = "from_model",
        locked: bool = False,
    ) -> Support:
        kwargs = {f"u{vertical_axis}": DofSpec(kind="rigid")}
        return cls(
            id=id,
            node_id=node_id,
            source=source,
            locked=locked,
            support_type="Sliding",
            restraints=DofRestraints(**kwargs),
            friction_mu=friction_mu,
        )

    @classmethod
    def guide(
        cls,
        id: str,
        node_id: str,
        *,
        axial_axis: Axis = "x",
        source: Literal["from_model", "generated"] = "from_model",
        locked: bool = False,
    ) -> Support:
        kwargs = {f"u{ax}": DofSpec(kind="rigid") for ax in ("x", "y", "z") if ax != axial_axis}
        return cls(
            id=id,
            node_id=node_id,
            source=source,
            locked=locked,
            support_type="Guide",
            restraints=DofRestraints(**kwargs),
        )

    @classmethod
    def spring_hanger(
        cls,
        id: str,
        node_id: str,
        stiffness: float,
        *,
        vertical_axis: Axis = "z",
        source: Literal["from_model", "generated"] = "from_model",
        locked: bool = False,
    ) -> Support:
        kwargs = {f"u{vertical_axis}": DofSpec(kind="spring", stiffness=stiffness)}
        return cls(
            id=id,
            node_id=node_id,
            source=source,
            locked=locked,
            support_type="SpringHanger",
            restraints=DofRestraints(**kwargs),
        )
