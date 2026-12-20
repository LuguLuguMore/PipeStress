"""Phase 4 piping support, span, nozzle-load, and girder-profile optimizer."""

from .engine import SupportOptimizer
from .heuristics import compute_allowable_span_m, compute_span_metrics
from .models import (
    CandidateMetrics,
    OptimizationConfig,
    OptimizationGoal,
    OptimizationIterationPoint,
    OptimizationReport,
    OptimizationVariant,
    SpanInfo,
)

__all__ = [
    "CandidateMetrics",
    "OptimizationConfig",
    "OptimizationGoal",
    "OptimizationIterationPoint",
    "OptimizationReport",
    "OptimizationVariant",
    "SpanInfo",
    "SupportOptimizer",
    "compute_allowable_span_m",
    "compute_span_metrics",
]
