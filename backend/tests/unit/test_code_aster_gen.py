"""Unit tests for code_aster job generation and IMPR_TABLE CSV parsing."""

from __future__ import annotations

from pathlib import Path

import pytest

from pipestress.catalog import CatalogStore
from pipestress.meshing import generate_mesh
from pipestress.model import (
    GravityLoadCase,
    NodalLoad,
    Node,
    PipingProject,
    PointLoadCase,
    StraightPipeSegment,
    Support,
    ThermalLoadCase,
)
from pipestress.solvers import CodeAsterGenerator, CodeAsterResultParser


def test_code_aster_job_generation(tmp_path: Path) -> None:
    catalog = CatalogStore.default()
    project = PipingProject(
        id="aster_gen",
        name="Generator test",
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
            Support.spring_hanger("SUP2", "N2", stiffness=50000.0),
        ],
        load_cases=[
            GravityLoadCase(id="LC_G", name="Gravity"),
            ThermalLoadCase(id="LC_T", name="Thermal", operating_temperature_c=150.0),
            PointLoadCase(
                id="LC_P",
                name="Tip load",
                loads=[NodalLoad(node_id="N2", force=(0.0, 0.0, -1000.0))],
            ),
        ],
    )
    mesh = generate_mesh(project, catalog, max_element_length=1.0)
    gen = CodeAsterGenerator()
    files = gen.generate_job(project, mesh, catalog, tmp_path / "job1", job_id="job1")

    assert files.mesh_json_path.is_file()
    assert files.comm_path.is_file()
    assert files.export_path.is_file()

    comm = files.comm_path.read_text(encoding="utf-8")
    assert "POU_D_T" in comm
    assert "DIS_TR" in comm
    assert "MECA_STATIQUE" in comm
    assert "TEMP" in comm
    assert "IMPR_TABLE" in comm
    assert "PESANTEUR" in comm
    assert "FORCE_NODALE" in comm


def test_code_aster_csv_result_parser(tmp_path: Path) -> None:
    catalog = CatalogStore.default()
    project = PipingProject(
        id="parse_test",
        name="CSV parse",
        nodes=[Node(id="N1", coords=(0.0, 0.0, 0.0)), Node(id="N2", coords=(1.0, 0.0, 0.0))],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
            )
        ],
        supports=[Support.fixed_point("SUP1", "N1")],
        load_cases=[
            PointLoadCase(
                id="LC1",
                name="Tip load",
                loads=[NodalLoad(node_id="N2", force=(0.0, 0.0, -1000.0))],
            )
        ],
    )
    mesh = generate_mesh(project, catalog, max_element_length=2.0)

    (tmp_path / "depl_LC1.csv").write_text(
        """#
#ASTER 16.5.0
#
INTITULE,RESU,NOM_CHAM,NUME_ORDRE,INST,NOEUD,DX,DY,DZ,DRX,DRY,DRZ
DEPL,res_0,DEPL,1,0.0,N1,0.0,0.0,0.0,0.0,0.0,0.0
DEPL,res_0,DEPL,1,0.0,N2,0.0,0.0,-0.00125,0.0,0.00187,0.0
""",
        encoding="utf-8",
    )
    (tmp_path / "reac_LC1.csv").write_text(
        """#
INTITULE,RESU,NOM_CHAM,NUME_ORDRE,INST,NOEUD,DX,DY,DZ,DRX,DRY,DRZ
REAC,res_0,REAC_NODA,1,0.0,N1,0.0,0.0,1000.0,0.0,-1000.0,0.0
""",
        encoding="utf-8",
    )
    (tmp_path / "efge_LC1.csv").write_text(
        """#
INTITULE,RESU,NOM_CHAM,NUME_ORDRE,INST,MAILLE,NOEUD,N,VY,VZ,MT,MFY,MFZ
EFGE,res_0,EFGE_ELNO,1,0.0,M1,N1,0.0,0.0,-1000.0,0.0,-1000.0,0.0
EFGE,res_0,EFGE_ELNO,1,0.0,M1,N2,0.0,0.0,-1000.0,0.0,0.0,0.0
""",
        encoding="utf-8",
    )

    parser = CodeAsterResultParser()
    result = parser.parse_results(tmp_path, project, mesh)
    assert result.solver_name == "code_aster"
    lc_res = result.load_case_results["LC1"]
    assert lc_res.displacements["N2"].uz == pytest.approx(-0.00125)
    assert lc_res.support_reactions["SUP1"].fz == pytest.approx(1000.0)
    assert lc_res.support_reactions["SUP1"].my == pytest.approx(-1000.0)
    assert lc_res.element_forces[0].end_i.My == pytest.approx(-1000.0)
