"""Lightweight stdlib HTTP worker executing code_aster jobs inside Docker."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

JOB_DIR_ROOT = Path(os.environ.get("ASTER_JOB_DIR", "/data/jobs")).resolve()
WORKER_PORT = int(os.environ.get("ASTER_WORKER_PORT", "8100"))
JOB_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
JOB_RUN_PATH = re.compile(r"^/jobs/([A-Za-z0-9_-]{1,128})/run$")


def _check_medcoupling() -> bool:
    try:
        import medcoupling  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        return False
    return True


def _build_med_from_json(mesh_json_path: Path, med_output_path: Path) -> None:
    """Convert a JSON mesh description into a MED file using MEDCoupling."""
    import medcoupling as mc  # type: ignore[import-not-found]

    payload: dict[str, Any] = json.loads(mesh_json_path.read_text(encoding="utf-8"))
    nodes: list[dict[str, Any]] = payload["nodes"]
    elements: list[dict[str, Any]] = payload["elements"]
    poi1_elements: list[dict[str, Any]] = payload.get("poi1_elements", [])
    node_groups: dict[str, list[int]] = payload.get("node_groups", {})
    cell_groups: dict[str, list[int]] = payload.get("cell_groups", {})

    coords_flat: list[float] = []
    for node in nodes:
        x, y, z = node["coords"]
        coords_flat.extend([float(x), float(y), float(z)])

    coords = mc.DataArrayDouble(coords_flat, len(nodes), 3)

    # 1D beam elements (NORM_SEG2)
    mesh_1d = mc.MEDCouplingUMesh("PIPE_MESH", 1)
    mesh_1d.setCoords(coords)
    mesh_1d.allocateCells(len(elements))
    for elem in elements:
        mesh_1d.insertNextCell(mc.NORM_SEG2, [int(elem["node_i"]), int(elem["node_j"])])
    mesh_1d.finishInsertingCells()

    med_file = mc.MEDFileUMesh()
    med_file.setMeshAtLevel(0, mesh_1d)

    # 0D discrete support elements (NORM_POI1)
    if poi1_elements:
        mesh_0d = mc.MEDCouplingUMesh("PIPE_MESH", 0)
        mesh_0d.setCoords(coords)
        mesh_0d.allocateCells(len(poi1_elements))
        for poi in poi1_elements:
            mesh_0d.insertNextCell(mc.NORM_POINT1, [int(poi["node_index"])])
        mesh_0d.finishInsertingCells()
        med_file.setMeshAtLevel(-1, mesh_0d)

    # Node groups (set all at once per level so MEDCoupling keeps a consistent family map)
    node_group_arrs = []
    for group_name, indices in node_groups.items():
        if not indices:
            continue
        arr = mc.DataArrayInt([int(i) for i in indices])
        arr.setName(group_name)
        node_group_arrs.append(arr)
    if node_group_arrs:
        med_file.setGroupsAtLevel(1, node_group_arrs)

    # Cell groups (1D beam groups at level 0, 0D support groups at level -1)
    poi_group_names = {poi["group_name"] for poi in poi1_elements if "group_name" in poi}
    cell_group_arrs_1d = []
    cell_group_arrs_0d = []
    for group_name, indices in cell_groups.items():
        if not indices:
            continue
        arr = mc.DataArrayInt([int(i) for i in indices])
        arr.setName(group_name)
        if group_name in poi_group_names:
            cell_group_arrs_0d.append(arr)
        else:
            cell_group_arrs_1d.append(arr)
    if cell_group_arrs_1d:
        med_file.setGroupsAtLevel(0, cell_group_arrs_1d)
    if cell_group_arrs_0d:
        med_file.setGroupsAtLevel(-1, cell_group_arrs_0d)

    med_file.write(str(med_output_path), 2)


def _run_job(job_id: str) -> tuple[int, dict[str, Any]]:
    if not JOB_ID_PATTERN.match(job_id):
        return 400, {"error": f"Invalid job_id: {job_id!r}"}

    job_dir = (JOB_DIR_ROOT / job_id).resolve()
    if JOB_DIR_ROOT not in job_dir.parents:
        return 400, {"error": "Job directory escapes configured root"}

    if not job_dir.is_dir():
        return 404, {"error": f"Job directory not found: {job_id}"}

    mesh_json = job_dir / "mesh.json"
    export_file = job_dir / "model.export"
    med_file = job_dir / "model.med"
    status_file = job_dir / "status.json"

    if not mesh_json.is_file() or not export_file.is_file():
        return 400, {"error": "Job directory must contain mesh.json and model.export"}

    start = time.monotonic()
    try:
        _build_med_from_json(mesh_json, med_file)
    except Exception as exc:
        elapsed = round(time.monotonic() - start, 3)
        result = {
            "job_id": job_id,
            "returncode": -1,
            "elapsed_s": elapsed,
            "stdout_tail": "",
            "stderr_tail": f"MED generation failed: {exc}",
        }
        status_file.write_text(json.dumps(result, indent=2), encoding="utf-8")
        return 500, result

    run_aster = shutil.which("run_aster")
    if run_aster is None:
        elapsed = round(time.monotonic() - start, 3)
        result = {
            "job_id": job_id,
            "returncode": -2,
            "elapsed_s": elapsed,
            "stdout_tail": "",
            "stderr_tail": "run_aster executable not found in PATH",
        }
        status_file.write_text(json.dumps(result, indent=2), encoding="utf-8")
        return 500, result

    proc = subprocess.run(
        [run_aster, str(export_file.name)],
        cwd=str(job_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    elapsed = round(time.monotonic() - start, 3)
    result = {
        "job_id": job_id,
        "returncode": proc.returncode,
        "elapsed_s": elapsed,
        "stdout_tail": proc.stdout[-4000:],
        "stderr_tail": proc.stderr[-4000:],
    }
    status_file.write_text(json.dumps(result, indent=2), encoding="utf-8")
    http_code = 200 if proc.returncode == 0 else 500
    return http_code, result


class WorkerHandler(BaseHTTPRequestHandler):
    """HTTP handler exposing health and job execution endpoints."""

    def _send_json(self, code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "has_run_aster": shutil.which("run_aster") is not None,
                    "has_medcoupling": _check_medcoupling(),
                },
            )
            return
        self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        match = JOB_RUN_PATH.match(self.path)
        if not match:
            self._send_json(404, {"error": "Not found"})
            return
        job_id = match.group(1)
        code, payload = _run_job(job_id)
        self._send_json(code, payload)

    def log_message(self, format: str, *args: Any) -> None:
        return


def main() -> None:
    JOB_DIR_ROOT.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("0.0.0.0", WORKER_PORT), WorkerHandler)
    print(f"aster-worker listening on 0.0.0.0:{WORKER_PORT}, job_dir={JOB_DIR_ROOT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
