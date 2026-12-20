"""Canonical Pydantic models for structural code-check reports. All internal values SI."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

CheckStatus = Literal["PASS", "FAIL", "WARNING"]


class ElementCheckResult(BaseModel):
    """Single stress or deflection verification check on one FE element."""

    element_id: str
    segment_id: str
    node_i: str
    node_j: str
    check_name: str
    formula_ref: str
    stress_pa: float
    allowable_pa: float
    utilization: float
    status: CheckStatus
    sif: float = 1.0


class SupportCheckResult(BaseModel):
    """Envelope reaction check for one support across all load cases / combinations."""

    support_id: str
    node_id: str
    load_case_id: str
    fx_n: float
    fy_n: float
    fz_n: float
    mx_nm: float
    my_nm: float
    mz_nm: float
    allowable_force_n: tuple[float, float, float] | None = None
    allowable_moment_nm: tuple[float, float, float] | None = None
    utilization: float = 0.0
    status: CheckStatus = "PASS"


class CodeCheckReport(BaseModel):
    """Complete code verification summary returned by any CodeChecker."""

    design_code: str
    project_id: str
    overall_status: CheckStatus
    max_utilization: float
    governing_element_id: str | None = None
    governing_check: str | None = None
    element_checks: list[ElementCheckResult] = Field(default_factory=list)
    element_max_utilization: dict[str, float] = Field(default_factory=dict)
    support_checks: list[SupportCheckResult] = Field(default_factory=list)
    summary_by_category: dict[str, float] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)
