"""Hovgaard 3D pipe bend benchmark (NUREG/CR-1677 Vol. 1 / code_aster SSLL101A).

Reference values from code_aster SSLL101A `SOURCE_EXTERNE` (STAT3: dT = 472.22 K):
- Node T11 displacements [m]: ux = -0.006308, uy = +0.001542, uz = +0.001931
- Anchor T1 forces [N]: |Fx| = 2791, |Fy| = 7613, |Fz| = 7431
- Anchor T15 forces [N]: |Fx| = 2791, |Fy| = 7613, |Fz| = 7433
- Anchor T15 moments [Nm]: |Mx| = 7052, |My| = 10460, |Mz| = 8862
"""

from __future__ import annotations

import pytest

from pipestress.api.examples import EXAMPLE_PROJECTS
from pipestress.catalog import CatalogStore
from pipestress.meshing import generate_mesh
from pipestress.solvers import CodeAsterSolver, LinearBeamSolver

CATALOG = CatalogStore.default()
LINEAR = LinearBeamSolver()

# Official external reference magnitudes (SI units)
REF_T11_DISP = (-0.006308, 0.001542, 0.001931)
REF_T1_F_MAG = (2791.0, 7613.0, 7431.0)
REF_T15_F_MAG = (2791.0, 7613.0, 7433.0)
REF_T15_M_MAG = (7052.0, 10460.0, 8862.0)


def _assert_hovgaard_matches_reference(lc_res) -> None:
    d_t11 = lc_res.displacements["T11"]
    assert d_t11.ux == pytest.approx(REF_T11_DISP[0], rel=0.015)
    assert d_t11.uy == pytest.approx(REF_T11_DISP[1], rel=0.015)
    assert d_t11.uz == pytest.approx(REF_T11_DISP[2], rel=0.015)

    r_t1 = lc_res.support_reactions["FIX_T1"]
    assert abs(r_t1.fx) == pytest.approx(REF_T1_F_MAG[0], rel=0.015)
    assert abs(r_t1.fy) == pytest.approx(REF_T1_F_MAG[1], rel=0.015)
    assert abs(r_t1.fz) == pytest.approx(REF_T1_F_MAG[2], rel=0.015)

    r_t15 = lc_res.support_reactions["FIX_T15"]
    assert abs(r_t15.fx) == pytest.approx(REF_T15_F_MAG[0], rel=0.015)
    assert abs(r_t15.fy) == pytest.approx(REF_T15_F_MAG[1], rel=0.015)
    assert abs(r_t15.fz) == pytest.approx(REF_T15_F_MAG[2], rel=0.015)
    assert abs(r_t15.mx) == pytest.approx(REF_T15_M_MAG[0], rel=0.015)
    assert abs(r_t15.my) == pytest.approx(REF_T15_M_MAG[1], rel=0.015)
    assert abs(r_t15.mz) == pytest.approx(REF_T15_M_MAG[2], rel=0.015)


def test_hovgaard_3d_thermal_linear_vs_nureg_reference() -> None:
    project = EXAMPLE_PROJECTS["benchmark_hovgaard_3d"]
    mesh = generate_mesh(project, CATALOG, max_element_length=0.25, bend_subdivisions=20)
    res = LINEAR.solve(project, mesh, CATALOG).load_case_results["LC_T"]
    _assert_hovgaard_matches_reference(res)


@pytest.mark.code_aster
def test_hovgaard_3d_thermal_code_aster_vs_nureg_reference() -> None:
    aster = CodeAsterSolver()
    if not aster.is_available():
        pytest.skip(f"Docker aster-worker not reachable at {aster.worker_url}")

    project = EXAMPLE_PROJECTS["benchmark_hovgaard_3d"]
    mesh = generate_mesh(project, CATALOG, max_element_length=0.25, bend_subdivisions=20)
    res = aster.solve(project, mesh, CATALOG).load_case_results["LC_T"]
    _assert_hovgaard_matches_reference(res)
