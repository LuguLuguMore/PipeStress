"""Pydantic models for Phase 4 support, span, nozzle-load, and girder-profile optimization."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from pipestress.model import PipingProject, SupportType

OptimizationGoal = Literal["balanced", "min_supports", "min_nozzle_loads", "min_weight"]


class OptimizationConfig(BaseModel):
    """Configuration options controlling the two-stage optimizer."""

    goal: OptimizationGoal = "balanced"
    target_utilization: float = Field(default=0.90, gt=0.1, le=1.0)
    max_span_m: float | None = Field(default=None, gt=0.2)
    bend_exclusion_m: float = Field(default=0.45, ge=0.0)
    allowed_support_types: list[SupportType] = Field(
        default_factory=lambda: ["Sliding", "Guide", "SpringHanger", "RodHanger", "AxialStop"]
    )
    locked_support_ids: list[str] = Field(default_factory=list)
    optimize_profiles: bool = True
    max_iterations: int = Field(default=48, ge=4, le=200)
    top_k: int = Field(default=3, ge=1, le=10)
    verify_with_code_aster: bool = False
    seed: int = 42


class SpanInfo(BaseModel):
    """Maximum free span verification for one horizontal straight pipe segment."""

    segment_id: str
    length_m: float
    allowable_span_m: float
    actual_max_span_m: float
    ok: bool


class CandidateMetrics(BaseModel):
    """Evaluation summary of a single optimization candidate."""

    total_supports: int
    mutable_supports: int
    support_cost: float
    steel_mass_kg: float
    max_utilization: float
    overall_status: Literal["PASS", "FAIL"]
    max_span_m: float
    allowable_span_m: float
    span_violations: int
    nozzle_max_force_kn: float
    nozzle_max_moment_knm: float
    nozzle_utilization: float
    max_displacement_mm: float
    objective_score: float
    verified_by: Literal["linear", "code_aster"] = "linear"


class OptimizationVariant(BaseModel):
    """Ranked feasible/near-feasible design returned to the API/UI."""

    rank: int
    label: str
    summary: str
    metrics: CandidateMetrics
    project: PipingProject
    profile_changes: dict[str, str] = Field(default_factory=dict)


class OptimizationIterationPoint(BaseModel):
    """Convergence history point from the heuristic + Simulated Annealing search."""

    iteration: int
    best_score: float
    current_score: float
    max_util: float
    n_supports: int


class OptimizationReport(BaseModel):
    """Full response payload of POST /optimize."""

    baseline: CandidateMetrics
    best: CandidateMetrics
    variants: list[OptimizationVariant]
    span_table: list[SpanInfo]
    history: list[OptimizationIterationPoint]
    evaluations: int
    elapsed_s: float
    notes: list[str] = Field(default_factory=list)
