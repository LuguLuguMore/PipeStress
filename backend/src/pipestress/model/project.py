"""Root canonical piping project model with referential integrity validation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from .geometry import Node, Segment
from .loads import LoadCase, LoadCombination, PointLoadCase, WaterHammerLoadCase
from .supports import Support


def _check_unique_ids(items: list, label: str) -> set[str]:
    seen: set[str] = set()
    for item in items:
        if item.id in seen:
            raise ValueError(f"Duplicate {label} id: '{item.id}'.")
        seen.add(item.id)
    return seen


class PipingProject(BaseModel):
    """Canonical piping stress analysis project in strict SI base units."""

    id: str
    name: str
    domain: Literal["plant", "hvac", "district_heating"] = "plant"
    design_code: Literal[
        "EN13480-3", "EN13941", "EN12201_PE100", "EC8_TGA", "ASME_B31.3"
    ] = "EN13480-3"
    ref_temperature_c: float = 20.0
    gravity: tuple[float, float, float] = (0.0, 0.0, -9.80665)
    nodes: list[Node]
    segments: list[Segment]
    supports: list[Support] = Field(default_factory=list)
    load_cases: list[LoadCase] = Field(default_factory=list)
    load_combinations: list[LoadCombination] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_integrity(self) -> PipingProject:
        node_ids = _check_unique_ids(self.nodes, "node")
        segment_ids = _check_unique_ids(self.segments, "segment")
        _check_unique_ids(self.supports, "support")
        load_case_ids = _check_unique_ids(self.load_cases, "load_case")
        _check_unique_ids(self.load_combinations, "load_combination")

        for seg in self.segments:
            if seg.start_node_id not in node_ids:
                raise ValueError(
                    f"Segment '{seg.id}' references unknown start_node_id '{seg.start_node_id}'."
                )
            if seg.end_node_id not in node_ids:
                raise ValueError(
                    f"Segment '{seg.id}' references unknown end_node_id '{seg.end_node_id}'."
                )
            if seg.start_node_id == seg.end_node_id:
                raise ValueError(f"Segment '{seg.id}' has identical start and end node.")

        for sup in self.supports:
            if sup.node_id is not None and sup.node_id not in node_ids:
                raise ValueError(f"Support '{sup.id}' references unknown node_id '{sup.node_id}'.")
            if sup.segment_id is not None and sup.segment_id not in segment_ids:
                raise ValueError(
                    f"Support '{sup.id}' references unknown segment_id '{sup.segment_id}'."
                )

        for lc in self.load_cases:
            if isinstance(lc, PointLoadCase):
                for load in lc.loads:
                    if load.node_id not in node_ids:
                        raise ValueError(
                            f"LoadCase '{lc.id}' references unknown node_id '{load.node_id}'."
                        )
            elif isinstance(lc, WaterHammerLoadCase) and lc.target_node_ids is not None:
                for nid in lc.target_node_ids:
                    if nid not in node_ids:
                        raise ValueError(
                            f"LoadCase '{lc.id}' references unknown target_node_id '{nid}'."
                        )

        for combo in self.load_combinations:
            for lc_id in combo.factors:
                if lc_id not in load_case_ids:
                    raise ValueError(
                        f"LoadCombination '{combo.id}' references unknown load_case '{lc_id}'."
                    )

        return self
