"""Canonical solver result models. All units SI."""

from __future__ import annotations

from pydantic import BaseModel, Field


class NodalDisplacement(BaseModel):
    """Global 6-DOF displacement [m, rad] at a node."""

    ux: float
    uy: float
    uz: float
    rx: float
    ry: float
    rz: float


class ElementEndForces(BaseModel):
    """Internal forces [N] and moments [Nm] in local element axes at an element end.

    Sign convention (engineering):
    - N: axial force (tension > 0, compression < 0)
    - Vy, Vz: shear forces in local y and z directions
    - T: torsional moment about local x axis
    - My, Mz: bending moments about local y and z axes
    """

    N: float
    Vy: float
    Vz: float
    T: float
    My: float
    Mz: float


class ElementInternalForces(BaseModel):
    """Internal force pair at both ends (i, j) of a beam element."""

    element_id: str
    segment_id: str
    node_i: str
    node_j: str
    end_i: ElementEndForces
    end_j: ElementEndForces


class SupportReaction(BaseModel):
    """Global support reaction force [N] and moment [Nm] exerted by support on pipe."""

    support_id: str
    node_id: str
    fx: float
    fy: float
    fz: float
    mx: float
    my: float
    mz: float


class LoadCaseResult(BaseModel):
    """Computed response for a single load case or linear combination."""

    load_case_id: str
    displacements: dict[str, NodalDisplacement]
    element_forces: list[ElementInternalForces]
    support_reactions: dict[str, SupportReaction]
    max_displacement_m: float


class ModeInfo(BaseModel):
    """Eigenmode summary from modal analysis."""

    mode_number: int
    frequency_hz: float
    period_s: float
    mass_eff_x_pct: float = 0.0
    mass_eff_y_pct: float = 0.0
    mass_eff_z_pct: float = 0.0


class BucklingModeInfo(BaseModel):
    """Linear eigenvalue buckling mode (K_E * phi = -lambda * K_G(N) * phi)."""

    mode_number: int
    load_case_id: str
    load_factor: float
    critical_force_n: float
    max_compression_n: float
    mode_shape: dict[str, tuple[float, float, float]] = Field(default_factory=dict)


class ResultSet(BaseModel):
    """Complete result bundle returned by any SolverBackend."""

    solver_name: str
    project_id: str
    load_case_results: dict[str, LoadCaseResult]
    combination_results: dict[str, LoadCaseResult] = Field(default_factory=dict)
    modal_results: list[ModeInfo] = Field(default_factory=list)
    buckling_results: dict[str, list[BucklingModeInfo]] = Field(default_factory=dict)
    nonlinear_used: bool = False
    warnings: list[str] = Field(default_factory=list)
