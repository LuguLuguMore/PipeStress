"""Common solver backend protocol."""

from __future__ import annotations

from typing import Protocol

from pipestress.catalog import CatalogStore
from pipestress.meshing import FEMesh
from pipestress.model import PipingProject, ResultSet


class SolverBackend(Protocol):
    """Unified interface for all piping structural solvers."""

    name: str

    def solve(
        self,
        project: PipingProject,
        mesh: FEMesh,
        catalog: CatalogStore,
    ) -> ResultSet: ...
