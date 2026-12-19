"""Unit tests for canonical model validation and 3D FE meshing."""

from __future__ import annotations

import math

import numpy as np
import pytest
from pydantic import ValidationError

from pipestress.catalog import CatalogStore
from pipestress.meshing import compute_bend_factors, generate_mesh
from pipestress.model import (
    BendSegment,
    Node,
    PipingProject,
    StraightPipeSegment,
    Support,
)


def test_model_rejects_duplicate_and_dangling_references() -> None:
    with pytest.raises(ValidationError, match="Duplicate node id"):
        PipingProject(
            id="p1",
            name="dup nodes",
            nodes=[Node(id="N1", coords=(0, 0, 0)), Node(id="N1", coords=(1, 0, 0))],
            segments=[],
        )

    with pytest.raises(ValidationError, match="unknown end_node_id"):
        PipingProject(
            id="p2",
            name="bad seg",
            nodes=[Node(id="N1", coords=(0, 0, 0))],
            segments=[
                StraightPipeSegment(
                    id="S1",
                    start_node_id="N1",
                    end_node_id="N_MISSING",
                    section_id="EN10220_DN100",
                    material_id="P235GH",
                )
            ],
        )

    with pytest.raises(ValidationError, match="either tangent_coords or center_coords"):
        BendSegment(
            id="B1",
            start_node_id="N1",
            end_node_id="N2",
            section_id="EN10220_DN100",
            material_id="P235GH",
            radius=0.15,
        )


def test_straight_pipe_subdivision_and_parametric_support() -> None:
    catalog = CatalogStore.default()
    project = PipingProject(
        id="p_sub",
        name="Subdivision",
        nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(2.0, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
            )
        ],
        supports=[
            Support.fixed_point("SUP1", "N1"),
            Support(
                id="SUP_MID",
                segment_id="S1",
                s=0.4,
                support_type="Sliding",
            ),
        ],
    )

    mesh = generate_mesh(project, catalog, max_element_length=0.5)
    assert all(e.length <= 0.5 + 1e-9 for e in mesh.elements)
    total_len = sum(e.length for e in mesh.elements)
    assert total_len == pytest.approx(2.0, rel=1e-12)

    mid_sup = next(s for s in mesh.supports if s.support_id == "SUP_MID")
    mid_coords = mesh.nodes[mid_sup.node_index].coords
    assert mid_coords[0] == pytest.approx(0.8, abs=1e-9)
    assert mid_coords[1] == pytest.approx(0.0, abs=1e-9)
    assert mid_coords[2] == pytest.approx(0.0, abs=1e-9)


def test_bend_90deg_arc_geometry_and_factors() -> None:
    catalog = CatalogStore.default()
    sec = catalog.get_section("EN10220_DN100")
    radius = 0.1524  # standard 1.5D DN100 bend

    expected_h = (sec.wall_thickness_m * radius) / (sec.mean_radius_m**2)
    expected_k = max(1.0, 1.65 / expected_h)
    expected_sif = max(1.0, 0.9 / (expected_h ** (2.0 / 3.0)))

    k, sif = compute_bend_factors(sec, radius)
    assert k == pytest.approx(expected_k, rel=1e-12)
    assert sif == pytest.approx(expected_sif, rel=1e-12)
    assert k > 1.0
    assert sif > 1.0

    # 90° bend in X-Y plane: start (1, 0, 0), tangent (1+R, 0, 0), end (1+R, R, 0), center (1, R, 0)
    project = PipingProject(
        id="p_bend",
        name="90 deg bend",
        nodes=[
            Node(id="N1", coords=(1.0, 0.0, 0.0)),
            Node(id="N2", coords=(1.0 + radius, radius, 0.0)),
        ],
        segments=[
            BendSegment(
                id="B1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
                radius=radius,
                tangent_coords=(1.0 + radius, 0.0, 0.0),
            )
        ],
    )

    mesh = generate_mesh(project, catalog, bend_subdivisions=16)
    center = np.array([1.0, radius, 0.0])
    assert len(mesh.elements) == 16

    for node in mesh.nodes:
        dist = float(np.linalg.norm(np.array(node.coords) - center))
        assert dist == pytest.approx(radius, rel=1e-9)

    chord_sum = sum(e.length for e in mesh.elements)
    expected_arc = 0.5 * math.pi * radius
    assert chord_sum == pytest.approx(expected_arc, rel=2e-3)
    assert all(e.flexibility_factor == pytest.approx(k) for e in mesh.elements)
    assert all(e.sif == pytest.approx(sif) for e in mesh.elements)
