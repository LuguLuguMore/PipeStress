"""Unit tests for HTML (print-ready A4 PDF) and Markdown engineering report generation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from pipestress.api.app import app
from pipestress.api.examples import EXAMPLE_PROJECTS


def test_report_html_and_markdown_plant_l_bend() -> None:
    client = TestClient(app)
    proj = EXAMPLE_PROJECTS["plant_l_bend"].model_dump(mode="json")

    # On-the-fly HTML report
    resp_html = client.post(
        "/report",
        json={
            "project": proj,
            "solver": "linear",
            "format": "html",
            "project_number": "PRJ-2026-01",
            "author": "Test Ingenieur",
            "bolt_spacing_mm": 180.0,
        },
    )
    assert resp_html.status_code == 200
    assert "text/html" in resp_html.headers["content-type"]
    body = resp_html.text
    assert "<svg" in body
    assert "NACHWEIS ERFÜLLT" in body
    assert "4-Dübel" in body
    assert "Lastfall-Matrix" in body
    assert "LC_WH" in body
    assert "LC_SU" in body
    assert "PRJ-2026-01" in body
    assert "180 mm" in body

    # Precomputed results & code_check path (Markdown)
    resp_an = client.post("/analyze", json={"project": proj, "solver": "linear"})
    assert resp_an.status_code == 200
    an_data = resp_an.json()

    resp_md = client.post(
        "/report",
        json={
            "project": proj,
            "solver": "linear",
            "format": "markdown",
            "project_number": "PRJ-2026-01",
            "author": "Test Ingenieur",
            "results": an_data["results"],
            "code_check": an_data["code_check"],
        },
    )
    assert resp_md.status_code == 200
    assert "text/markdown" in resp_md.headers["content-type"]
    md = resp_md.text
    assert "# Rohrstatik-Prüfbericht" in md
    assert "NACHWEIS ERFÜLLT" in md
    assert "LC_WH" in md
    assert "LC_SU" in md
    assert "Lastfall-Matrix" in md
    assert "4-Dübel" in md


def test_report_includes_modal_section_and_escapes_html() -> None:
    client = TestClient(app)
    proj = EXAMPLE_PROJECTS["hvac_seismic"].model_dump(mode="json")

    resp = client.post(
        "/report",
        json={
            "project": proj,
            "solver": "linear",
            "format": "html",
            "project_number": "<script>alert(1)</script>",
            "author": '<b>Evil</b> & Co',
        },
    )
    assert resp.status_code == 200
    body = resp.text
    assert "Modalanalyse" in body
    assert "<script>alert(1)</script>" not in body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body
    assert "&lt;b&gt;Evil&lt;/b&gt; &amp; Co" in body
