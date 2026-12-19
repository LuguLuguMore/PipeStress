"""Piping design code verification engine exports and dispatcher."""

from __future__ import annotations

from pipestress.catalog import CatalogStore
from pipestress.meshing import FEMesh
from pipestress.model import PipingProject, ResultSet

from .common import CodeChecker
from .ec8_spectrum import EC8_TYPE1_SOIL_PARAMS, ec8_spectrum_freq_curve, ec8_type1_accel_mps2
from .ec8_tga import EC8TGAChecker, compute_ec8_seismic_accel_g
from .en12201_pe100 import EN12201PE100Checker
from .en13480 import EN13480Checker
from .en13941 import EN13941Checker
from .models import CheckStatus, CodeCheckReport, ElementCheckResult, SupportCheckResult

_CHECKERS: dict[str, CodeChecker] = {
    "EN13480-3": EN13480Checker(),
    "EN13941": EN13941Checker(),
    "EN12201_PE100": EN12201PE100Checker(),
    "EC8_TGA": EC8TGAChecker(),
    "ASME_B31.3": EN13480Checker(),  # fallback until dedicated ASME B31.3 module
}


def evaluate_code_check(
    project: PipingProject,
    mesh: FEMesh,
    results: ResultSet,
    catalog: CatalogStore,
) -> CodeCheckReport:
    """Dispatch code check evaluation based on project.design_code."""
    checker = _CHECKERS.get(project.design_code)
    if checker is None:
        raise ValueError(f"Unsupported design code: '{project.design_code}'.")
    return checker.evaluate(project, mesh, results, catalog)


__all__ = [
    "CheckStatus",
    "CodeCheckReport",
    "CodeChecker",
    "EC8TGAChecker",
    "EC8_TYPE1_SOIL_PARAMS",
    "EN12201PE100Checker",
    "EN13480Checker",
    "EN13941Checker",
    "ElementCheckResult",
    "SupportCheckResult",
    "compute_ec8_seismic_accel_g",
    "ec8_spectrum_freq_curve",
    "ec8_type1_accel_mps2",
    "evaluate_code_check",
]
