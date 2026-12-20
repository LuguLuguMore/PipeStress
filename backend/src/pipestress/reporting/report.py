"""Self-contained HTML (print-ready A4 PDF) and Markdown engineering calculation reports."""

from __future__ import annotations

import html
import math
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from pipestress import __version__
from pipestress.catalog import CatalogStore
from pipestress.codes.common import extract_operating_conditions
from pipestress.codes.models import CodeCheckReport
from pipestress.meshing import FEMesh
from pipestress.model import DofSpec, PipingProject, ResultSet, SeismicSpectrumLoadCase


class ReportMetadata(BaseModel):
    """Optional cover/header metadata for engineering reports."""

    project_number: str = ""
    author: str = ""
    bolt_spacing_mm: float = 160.0
    generated_at: str | None = None


def _esc(val: object) -> str:
    return html.escape(str(val), quote=True)


def _format_dof(spec: DofSpec) -> str:
    if spec.kind == "rigid":
        return "starr"
    if spec.kind == "spring":
        k_kn = (spec.stiffness or 0.0) / 1e3
        return f"k={k_kn:.1f} kN/m"
    if spec.kind == "unilateral":
        return f"einseitig ({spec.direction or '-'})"
    if spec.kind == "gap":
        return f"Spalt {(spec.gap or 0.0) * 1000.0:.1f} mm"
    return "frei"


def _util_color(util: float) -> str:
    if util > 1.0:
        return "#dc2626"
    if util >= 0.75:
        return "#d97706"
    if util >= 0.4:
        return "#0284c7"
    return "#059669"


def _anchor_load_metrics(
    fx_r: float,
    fy_r: float,
    fz_r: float,
    mx_r: float,
    my_r: float,
    mz_r: float,
    support_type: str,
    bolt_spacing_mm: float,
    is_envelope: bool,
    support_id: str = "",
) -> dict[str, float | str]:
    """Convert solver reaction (+R on pipe) into load transferred to structure (-R)."""
    fx = abs(fx_r) if is_envelope else -fx_r
    fy = abs(fy_r) if is_envelope else -fy_r
    fz = abs(fz_r) if is_envelope else -fz_r
    mx = abs(mx_r) if is_envelope else -mx_r
    my = abs(my_r) if is_envelope else -my_r
    mz = abs(mz_r) if is_envelope else -mz_r

    v_h = math.hypot(fx, fy)
    f_tot = math.hypot(fx, fy, fz)
    m_tot = math.hypot(mx, my, mz)

    is_ceiling = support_type == "SpringHanger" or support_id.startswith("ANC_")
    if abs(fz) < 1.0:
        v_mode = "neutral"
    elif is_envelope:
        v_mode = "Decken-Zug" if is_ceiling else "Zug / Abheben"
    elif is_ceiling:
        v_mode = "Decken-Zug" if fz < 0.0 else "Druck"
    else:
        v_mode = "Druck" if fz < 0.0 else "Zug / Abheben"

    a_m = max(bolt_spacing_mm / 1000.0, 0.04)
    n_pull = abs(fz) if is_envelope else (-fz if is_ceiling else fz)
    n_bolt = max(0.0, n_pull / 4.0 + (abs(mx) + abs(my)) / (2.0 * a_m))
    v_bolt = v_h / 4.0 + abs(mz) / (2.0 * math.sqrt(2.0) * a_m)

    return {
        "fx": fx,
        "fy": fy,
        "fz": fz,
        "mx": mx,
        "my": my,
        "mz": mz,
        "v_h": v_h,
        "f_tot": f_tot,
        "m_tot": m_tot,
        "v_mode": v_mode,
        "n_bolt": n_bolt,
        "v_bolt": v_bolt,
    }


def _render_system_svg(
    project: PipingProject,
    mesh: FEMesh,
    code_check: CodeCheckReport,
) -> str:
    """Render an inline 2D engineering schematic auto-selecting the best projection plane."""
    if not mesh.nodes:
        return ""

    xs = [n.coords[0] for n in mesh.nodes]
    ys = [n.coords[1] for n in mesh.nodes]
    zs = [n.coords[2] for n in mesh.nodes]
    sx = max(xs) - min(xs)
    sy = max(ys) - min(ys)
    sz = max(zs) - min(zs)

    # Choose the two axes with largest span (default XY)
    spans = [("X", 0, sx), ("Y", 1, sy), ("Z", 2, sz)]
    top2 = sorted(spans, key=lambda t: t[2], reverse=True)[:2]
    top2.sort(key=lambda t: t[1])
    lbl_u, ax_u, _ = top2[0]
    lbl_v, ax_v, _ = top2[1]

    u_vals = [n.coords[ax_u] for n in mesh.nodes]
    v_vals = [n.coords[ax_v] for n in mesh.nodes]
    u_min, u_max = min(u_vals), max(u_vals)
    v_min, v_max = min(v_vals), max(v_vals)
    u_span = max(u_max - u_min, 0.5)
    v_span = max(v_max - v_min, 0.5)

    width, height, pad = 740.0, 260.0, 36.0
    scale = min((width - 2.0 * pad) / u_span, (height - 2.0 * pad) / v_span)
    u_off = (width - u_span * scale) * 0.5
    v_off = (height - v_span * scale) * 0.5

    def proj(coords: tuple[float, float, float]) -> tuple[float, float]:
        px = u_off + (coords[ax_u] - u_min) * scale
        py = height - (v_off + (coords[ax_v] - v_min) * scale)
        return px, py

    sup_map = {s.id: s for s in project.supports}
    parts: list[str] = [
        f'<svg viewBox="0 0 {width:.0f} {height:.0f}" width="100%" '
        'class="system-svg" xmlns="http://www.w3.org/2000/svg">',
        '<rect x="0" y="0" width="740" height="260" fill="#f8fafc" '
        'stroke="#cbd5e1" stroke-width="1"/>',
    ]

    # Subtle grid
    for gx in range(40, 740, 60):
        parts.append(
            f'<line x1="{gx}" y1="0" x2="{gx}" y2="260" stroke="#e2e8f0" stroke-width="0.6"/>'
        )
    for gy in range(40, 260, 60):
        parts.append(
            f'<line x1="0" y1="{gy}" x2="740" y2="{gy}" stroke="#e2e8f0" stroke-width="0.6"/>'
        )

    # Elements colored by utilization
    for elem in mesh.elements:
        x1, y1 = proj(mesh.nodes[elem.node_i].coords)
        x2, y2 = proj(mesh.nodes[elem.node_j].coords)
        util = code_check.element_max_utilization.get(elem.id, 0.0)
        color = _util_color(util)
        parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{color}" stroke-width="4.5" stroke-linecap="round"/>'
        )

    # Supports
    for ms in mesh.supports:
        px, py = proj(mesh.nodes[ms.node_index].coords)
        s_type = sup_map[ms.support_id].support_type if ms.support_id in sup_map else "FixedPoint"
        if s_type == "FixedPoint":
            parts.append(
                f'<rect x="{px - 6:.1f}" y="{py - 6:.1f}" width="12" height="12" '
                'fill="#dc2626" stroke="#7f1d1d" stroke-width="1.2"/>'
            )
        elif s_type == "SpringHanger":
            parts.append(
                f'<polygon points="{px:.1f},{py - 9:.1f} {px - 7:.1f},{py + 3:.1f} '
                f'{px + 7:.1f},{py + 3:.1f}" fill="#16a34a" stroke="#14532d" stroke-width="1"/>'
            )
        else:
            parts.append(
                f'<circle cx="{px:.1f}" cy="{py:.1f}" r="6" '
                'fill="#0284c7" stroke="#0c4a6e" stroke-width="1.2"/>'
            )
        parts.append(
            f'<text x="{px + 8:.1f}" y="{py + 13:.1f}" font-size="9.5" '
            f'font-family="monospace" fill="#92400e" font-weight="700">{_esc(ms.support_id)}</text>'
        )

    # Topology nodes
    for node in mesh.nodes:
        if node.source_node_id is None:
            continue
        px, py = proj(node.coords)
        parts.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.2" fill="#0f172a"/>'
            f'<text x="{px + 6:.1f}" y="{py - 6:.1f}" font-size="10" '
            f'font-family="monospace" fill="#0f172a" font-weight="700">{_esc(node.id)}</text>'
        )

    parts.append(
        f'<text x="12" y="18" font-size="10" font-family="sans-serif" fill="#475569" '
        f'font-weight="700">Projektion: {lbl_u}–{lbl_v}-Ebene '
        f'(Farbe = Auslastung η)</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)


def _gather_report_context(
    project: PipingProject,
    mesh: FEMesh,
    results: ResultSet,
    code_check: CodeCheckReport,
    catalog: CatalogStore,
    applied_loads: dict[str, Any],
    field_summaries: dict[str, Any],
    metadata: ReportMetadata,
) -> dict[str, Any]:
    t_op, p_max = extract_operating_conditions(project)
    timestamp = metadata.generated_at or datetime.now().strftime("%d.%m.%Y %H:%M")

    sec_ids = sorted({s.section_id for s in project.segments})
    mat_ids = sorted({s.material_id for s in project.segments})
    fluid_ids = sorted({s.fluid_id for s in project.segments if s.fluid_id})
    ins_ids = sorted({s.insulation_id for s in project.segments if s.insulation_id})
    soil_ids = sorted({s.soil_profile_id for s in project.segments if s.soil_profile_id})

    sup_map = {s.id: s for s in project.supports}
    lc_kind_map = {lc.id: lc.kind for lc in project.load_cases}

    # Envelope anchor rows with 4-bolt estimation
    envelope_rows: list[dict[str, Any]] = []
    for sc in code_check.support_checks:
        s_type = sup_map[sc.support_id].support_type if sc.support_id in sup_map else "FixedPoint"
        is_env = lc_kind_map.get(sc.load_case_id) == "seismic_spectrum"
        metrics = _anchor_load_metrics(
            sc.fx_n,
            sc.fy_n,
            sc.fz_n,
            sc.mx_nm,
            sc.my_nm,
            sc.mz_nm,
            s_type,
            metadata.bolt_spacing_mm,
            is_env,
            sc.support_id,
        )
        envelope_rows.append(
            {
                "support_id": sc.support_id,
                "support_type": s_type,
                "node_id": sc.node_id,
                "load_case_id": sc.load_case_id,
                "is_env": is_env,
                "util": sc.utilization,
                "has_allow": sc.allowable_force_n is not None,
                "status": sc.status,
                **metrics,
            }
        )

    # Per-load-case anchor detail rows
    detail_rows: list[dict[str, Any]] = []
    for lc in project.load_cases:
        lc_res = results.load_case_results.get(lc.id)
        if lc_res is None:
            continue
        is_env = isinstance(lc, SeismicSpectrumLoadCase)
        for ms in mesh.supports:
            reac = lc_res.support_reactions.get(ms.support_id)
            if reac is None:
                continue
            s_type = (
                sup_map[ms.support_id].support_type if ms.support_id in sup_map else "FixedPoint"
            )
            metrics = _anchor_load_metrics(
                reac.fx,
                reac.fy,
                reac.fz,
                reac.mx,
                reac.my,
                reac.mz,
                s_type,
                metadata.bolt_spacing_mm,
                is_env,
                ms.support_id,
            )
            detail_rows.append(
                {
                    "lc_id": lc.id,
                    "support_id": ms.support_id,
                    "support_type": s_type,
                    "is_env": is_env,
                    **metrics,
                }
            )

    # Compact Lastfall-Matrix: support x load_case (|F_anchor| in kN)
    lc_ids = [lc.id for lc in project.load_cases]
    matrix_rows: list[dict[str, Any]] = []
    for ms in mesh.supports:
        s_type = sup_map[ms.support_id].support_type if ms.support_id in sup_map else "FixedPoint"
        blocked_dofs = " ".join(
            k.upper()
            for k in ("ux", "uy", "uz", "rx", "ry", "rz")
            if getattr(ms.restraints, k).kind != "free"
        ) or "frei"
        per_lc: dict[str, tuple[float, bool, bool]] = {}
        max_kn = -1.0
        gov_lc = ""
        for lc in project.load_cases:
            lc_res = results.load_case_results.get(lc.id)
            reac = lc_res.support_reactions.get(ms.support_id) if lc_res else None
            if reac is None:
                continue
            is_env = isinstance(lc, SeismicSpectrumLoadCase)
            f_kn = math.hypot(reac.fx, reac.fy, reac.fz) / 1e3
            per_lc[lc.id] = (f_kn, is_env, False)
            if f_kn > max_kn:
                max_kn = f_kn
                gov_lc = lc.id
        if gov_lc and max_kn > 1e-3:
            f_val, is_e, _ = per_lc[gov_lc]
            per_lc[gov_lc] = (f_val, is_e, True)
        matrix_rows.append(
            {
                "support_id": ms.support_id,
                "support_type": s_type,
                "blocked_dofs": blocked_dofs,
                "per_lc": per_lc,
                "max_kn": max(0.0, max_kn),
            }
        )

    top_checks = sorted(code_check.element_checks, key=lambda c: c.utilization, reverse=True)[:20]

    return {
        "t_op": t_op,
        "p_max": p_max,
        "timestamp": timestamp,
        "sec_ids": sec_ids,
        "lc_ids": lc_ids,
        "matrix_rows": matrix_rows,
        "mat_ids": mat_ids,
        "fluid_ids": fluid_ids,
        "ins_ids": ins_ids,
        "soil_ids": soil_ids,
        "sup_map": sup_map,
        "envelope_rows": envelope_rows,
        "detail_rows": detail_rows,
        "top_checks": top_checks,
        "applied_loads": applied_loads,
        "field_summaries": field_summaries,
        "catalog": catalog,
    }


def _get_field(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def render_html_report(
    project: PipingProject,
    mesh: FEMesh,
    results: ResultSet,
    code_check: CodeCheckReport,
    catalog: CatalogStore,
    applied_loads: dict[str, Any],
    field_summaries: dict[str, Any],
    metadata: ReportMetadata | None = None,
) -> str:
    """Render a self-contained print-ready A4 HTML engineering calculation report."""
    meta = metadata or ReportMetadata()
    ctx = _gather_report_context(
        project, mesh, results, code_check, catalog, applied_loads, field_summaries, meta
    )
    svg = _render_system_svg(project, mesh, code_check)
    is_pass = code_check.overall_status != "FAIL"
    verdict_cls = "verdict-pass" if is_pass else "verdict-fail"
    verdict_txt = "NACHWEIS ERFÜLLT (PASS)" if is_pass else "NICHT ERFÜLLT (FAIL)"
    solver_lbl = results.solver_name + (" · STAT_NON_LINE" if results.nonlinear_used else "")

    sec_rows_html = ""
    for sid in ctx["sec_ids"]:
        s = catalog.get_section(sid)
        sec_rows_html += (
            f"<tr><td>{_esc(s.id)}</td><td>{_esc(s.standard)}</td>"
            f"<td>{_esc(s.nominal_size)}</td>"
            f"<td>{s.outer_diameter_m * 1000:.1f} × {s.wall_thickness_m * 1000:.2f} mm</td>"
            f"<td>{s.area_m2 * 1e4:.2f} cm²</td></tr>"
        )

    mat_rows_html = ""
    for mid in ctx["mat_ids"]:
        m = catalog.get_material(mid)
        t_ref = project.ref_temperature_c
        t_op = ctx["t_op"]
        mat_rows_html += (
            f"<tr><td>{_esc(m.id)}</td><td>{_esc(m.standard)}</td>"
            f"<td>{m.E_at(t_ref) / 1e9:.1f} / {m.E_at(t_op) / 1e9:.1f} GPa</td>"
            f"<td>{m.alpha_at(t_op) * 1e6:.2f} ×10⁻⁶/K</td>"
            f"<td>{m.f_allow_at(t_ref) / 1e6:.1f} / {m.f_allow_at(t_op) / 1e6:.1f} MPa</td></tr>"
        )

    extra_meta_parts: list[str] = []
    if ctx["fluid_ids"]:
        extra_meta_parts.append(f"Medien: {', '.join(_esc(x) for x in ctx['fluid_ids'])}")
    if ctx["ins_ids"]:
        extra_meta_parts.append(f"Dämmung: {', '.join(_esc(x) for x in ctx['ins_ids'])}")
    if ctx["soil_ids"]:
        extra_meta_parts.append(f"Bodenprofile: {', '.join(_esc(x) for x in ctx['soil_ids'])}")

    sup_rows_html = ""
    for ms in mesh.supports:
        sup = ctx["sup_map"].get(ms.support_id)
        s_type = sup.support_type if sup else "FixedPoint"
        allow_str = (
            " / ".join(f"{v / 1e3:.1f}" for v in sup.allowable_force_n) + " kN"
            if sup and sup.allowable_force_n
            else "—"
        )
        c = mesh.nodes[ms.node_index].coords
        dof_str = ", ".join(
            f"{k}={_format_dof(getattr(ms.restraints, k))}"
            for k in ("ux", "uy", "uz", "rx", "ry", "rz")
        )
        sup_rows_html += (
            f"<tr><td>{_esc(ms.support_id)}</td><td>{_esc(s_type)}</td>"
            f"<td>{_esc(ms.node_id)}</td>"
            f"<td>({c[0]:.2f}, {c[1]:.2f}, {c[2]:.2f})</td>"
            f"<td class='small'>{_esc(dof_str)}</td>"
            f"<td>{ms.friction_mu:.2f}</td><td>{_esc(allow_str)}</td></tr>"
        )

    lc_rows_html = ""
    for lc in project.load_cases:
        app_lc = applied_loads.get(lc.id)
        summary = _get_field(app_lc, "summary", lc.name) if app_lc else lc.name
        lc_rows_html += (
            f"<tr><td>{_esc(lc.id)}</td><td>{_esc(lc.name)}</td>"
            f"<td>{_esc(lc.kind)}</td><td>{_esc(summary)}</td></tr>"
        )

    cat_bars_html = ""
    for cat, eta in code_check.summary_by_category.items():
        pct = min(eta * 100.0, 100.0)
        color = "#dc2626" if eta > 1.0 else ("#d97706" if eta >= 0.75 else "#059669")
        cat_bars_html += (
            f'<div class="cat-row"><div class="cat-head"><span>{_esc(cat)}</span>'
            f'<strong>{eta * 100:.1f} %</strong></div>'
            f'<div class="track"><div class="fill" '
            f'style="width:{pct:.1f}%;background:{color}"></div></div></div>'
        )

    notes_html = "".join(f"<li>{_esc(n)}</li>" for n in code_check.notes)

    check_rows_html = ""
    for c in ctx["top_checks"]:
        if c.check_name == "deflection":
            val_s = f"{c.stress_pa * 1000:.2f} mm"
            all_s = f"{c.allowable_pa * 1000:.2f} mm"
        else:
            val_s = f"{c.stress_pa / 1e6:.2f} MPa"
            all_s = f"{c.allowable_pa / 1e6:.2f} MPa"
        st_cls = "txt-fail" if c.status == "FAIL" else "txt-pass"
        check_rows_html += (
            f"<tr><td>{_esc(c.element_id)}</td><td>{_esc(c.segment_id)}</td>"
            f"<td>{_esc(c.check_name)}</td><td class='small'>{_esc(c.formula_ref)}</td>"
            f"<td>{c.sif:.2f}</td><td>{val_s}</td><td>{all_s}</td>"
            f"<td>{c.utilization * 100:.1f} %</td>"
            f"<td class='{st_cls}'>{_esc(c.status)}</td></tr>"
        )

    summary_rows_html = ""
    for lc in project.load_cases:
        fs = field_summaries.get(lc.id)
        if fs is None:
            continue
        summary_rows_html += (
            f"<tr><td>{_esc(lc.id)}</td>"
            f"<td>{_get_field(fs, 'max_von_mises_mpa', 0.0):.2f} MPa</td>"
            f"<td>{_get_field(fs, 'max_displacement_mm', 0.0):.2f} mm "
            f"({_esc(_get_field(fs, 'max_displacement_node_id', '-'))})</td>"
            f"<td>{_get_field(fs, 'max_bending_moment_knm', 0.0):.2f} kNm</td>"
            f"<td>{_get_field(fs, 'max_axial_force_kn', 0.0):.2f} kN</td>"
            f"<td>{_get_field(fs, 'max_support_force_kn', 0.0):.2f} kN</td></tr>"
        )

    env_rows_html = ""
    for r in ctx["envelope_rows"]:
        pm = "±" if r["is_env"] else ""
        st_cls = "txt-fail" if r["status"] == "FAIL" else "txt-pass"
        eta_s = f"{r['util'] * 100:.1f} %" if r["has_allow"] else "—"
        env_rows_html += (
            f"<tr><td>{_esc(r['support_id'])}</td><td>{_esc(r['support_type'])}</td>"
            f"<td>{_esc(r['node_id'])}</td><td>{_esc(r['load_case_id'])}</td>"
            f"<td>{pm}{r['fx'] / 1e3:.2f}</td><td>{pm}{r['fy'] / 1e3:.2f}</td>"
            f"<td>{pm}{r['fz'] / 1e3:.2f}</td><td>{pm}{r['f_tot'] / 1e3:.2f}</td>"
            f"<td>{pm}{r['m_tot'] / 1e3:.2f}</td><td>{r['n_bolt'] / 1e3:.2f}</td>"
            f"<td>{r['v_bolt'] / 1e3:.2f}</td><td>{eta_s}</td>"
            f"<td class='{st_cls}'>{_esc(r['status'])}</td></tr>"
        )

    matrix_head_html = "".join(f"<th>{_esc(lc_id)}</th>" for lc_id in ctx["lc_ids"])
    matrix_body_html = ""
    for mr in ctx["matrix_rows"]:
        cells = ""
        for lc_id in ctx["lc_ids"]:
            entry = mr["per_lc"].get(lc_id)
            if entry is None:
                cells += "<td>—</td>"
            else:
                f_kn, is_env, is_gov = entry
                pm = "±" if is_env else ""
                if is_gov:
                    cells += f"<td><strong>{pm}{f_kn:.2f} ★</strong></td>"
                else:
                    cells += f"<td>{pm}{f_kn:.2f}</td>"
        matrix_body_html += (
            f"<tr><td><strong>{_esc(mr['support_id'])}</strong> "
            f"<span class='small'>({_esc(mr['support_type'])} · "
            f"{_esc(mr['blocked_dofs'])})</span></td>"
            f"{cells}<td><strong>{mr['max_kn']:.2f}</strong></td></tr>"
        )

    detail_rows_html = ""
    for r in ctx["detail_rows"]:
        pm = "±" if r["is_env"] else ""
        detail_rows_html += (
            f"<tr><td>{_esc(r['lc_id'])}</td><td>{_esc(r['support_id'])}</td>"
            f"<td>{pm}{r['fx'] / 1e3:.2f}</td><td>{pm}{r['fy'] / 1e3:.2f}</td>"
            f"<td>{pm}{r['fz'] / 1e3:.2f}</td><td>{pm}{r['f_tot'] / 1e3:.2f}</td>"
            f"<td>{pm}{r['m_tot'] / 1e3:.2f}</td></tr>"
        )

    modal_section = ""
    if results.modal_results:
        m_rows = "".join(
            f"<tr><td>{m.mode_number}</td><td>{m.frequency_hz:.2f} Hz</td>"
            f"<td>{m.period_s:.3f} s</td><td>{m.mass_eff_x_pct:.1f} %</td>"
            f"<td>{m.mass_eff_y_pct:.1f} %</td><td>{m.mass_eff_z_pct:.1f} %</td></tr>"
            for m in results.modal_results
        )
        modal_section = (
            "<section><h2>8. Modalanalyse (Eigenfrequenzen &amp; effektive Massen)</h2>"
            "<table><thead><tr><th>Mode</th><th>Frequenz</th><th>Periode</th>"
            "<th>Eff. Masse X</th><th>Eff. Masse Y</th><th>Eff. Masse Z</th></tr></thead>"
            f"<tbody>{m_rows}</tbody></table></section>"
        )

    warn_section = ""
    if results.warnings:
        w_items = "".join(f"<li>{_esc(w)}</li>" for w in results.warnings)
        warn_section = (
            f"<section><h2>Solver-Warnungen</h2><ul class='notes'>{w_items}</ul></section>"
        )

    return f"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="UTF-8"/>
<title>Prüfbericht — {_esc(project.name)}</title>
<style>
  @page {{ size: A4; margin: 14mm; }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Segoe UI", "Inter", system-ui, -apple-system, sans-serif;
    color: #0f172a;
    background: #ffffff;
    margin: 0;
    padding: 0;
    font-size: 10.5px;
    line-height: 1.4;
  }}
  .print-bar {{
    position: sticky; top: 0; z-index: 10;
    background: #0f172a; color: #f8fafc;
    padding: 8px 18px;
    display: flex; justify-content: space-between; align-items: center;
  }}
  .print-bar button {{
    background: #0284c7; color: #fff; border: none; border-radius: 4px;
    padding: 6px 14px; font-weight: 600; cursor: pointer;
  }}
  .page {{ max-width: 190mm; margin: 0 auto; padding: 14px 18px; }}
  header.report-header {{
    display: flex; justify-content: space-between; align-items: flex-start;
    border-bottom: 2px solid #0f172a; padding-bottom: 10px; margin-bottom: 14px;
  }}
  header h1 {{ margin: 0 0 4px 0; font-size: 18px; }}
  .subtitle {{ color: #475569; font-size: 11px; }}
  .verdict {{
    padding: 8px 14px; border-radius: 6px; font-weight: 800;
    font-size: 12px; letter-spacing: 0.04em; text-align: center;
  }}
  .verdict-pass {{ background: #dcfce7; color: #166534; border: 1.5px solid #16a34a; }}
  .verdict-fail {{ background: #fee2e2; color: #991b1b; border: 1.5px solid #dc2626; }}
  .meta-grid {{
    display: grid; grid-template-columns: repeat(4, 1fr);
    gap: 6px 12px; background: #f8fafc; border: 1px solid #cbd5e1;
    border-radius: 5px; padding: 8px 10px; margin-bottom: 14px; font-size: 10px;
  }}
  .meta-grid strong {{ display: block; color: #475569; font-size: 9px; text-transform: uppercase; }}
  section {{ margin-bottom: 14px; page-break-inside: avoid; }}
  h2 {{
    font-size: 12px; text-transform: uppercase; letter-spacing: 0.05em;
    color: #0f172a; border-bottom: 1px solid #94a3b8;
    padding-bottom: 3px; margin: 12px 0 6px 0;
  }}
  .system-svg {{ display: block; border-radius: 4px; margin-bottom: 8px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 9.5px; margin-bottom: 8px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 3px 6px; text-align: left; }}
  th {{ background: #f1f5f9; font-weight: 700; color: #334155; }}
  td.small {{ font-size: 8.5px; color: #475569; }}
  .txt-pass {{ color: #15803d; font-weight: 700; }}
  .txt-fail {{ color: #b91c1c; font-weight: 700; }}
  .cat-row {{ margin-bottom: 5px; }}
  .cat-head {{ display: flex; justify-content: space-between; font-size: 10px; }}
  .track {{ height: 7px; background: #e2e8f0; border-radius: 3px; overflow: hidden; }}
  .fill {{ height: 100%; }}
  ul.notes {{ margin: 4px 0 8px 18px; padding: 0; color: #334155; font-size: 9.5px; }}
  .disclaimer {{ font-size: 9px; color: #64748b; font-style: italic; margin-top: 2px; }}
  footer {{
    border-top: 1px solid #cbd5e1; padding-top: 6px; margin-top: 16px;
    font-size: 9px; color: #64748b; display: flex; justify-content: space-between;
  }}
  @media print {{
    .print-bar {{ display: none; }}
    .page {{ padding: 0; max-width: none; }}
  }}
</style>
</head>
<body>
<div class="print-bar">
  <span><strong>PipeStress Studio</strong> — Statischer Prüfbericht</span>
  <button type="button" onclick="window.print()">Als PDF drucken</button>
</div>
<div class="page">
  <header class="report-header">
    <div>
      <h1>Rohrstatik-Prüfbericht</h1>
      <div class="subtitle">{_esc(project.name)} ({_esc(project.id)})</div>
    </div>
    <div class="verdict {verdict_cls}">{verdict_txt}<br/>
      <span style="font-size:10px;font-weight:600">
        max. η = {code_check.max_utilization * 100:.1f} %
      </span>
    </div>
  </header>

  <div class="meta-grid">
    <div><strong>Projekt-Nr.</strong>{_esc(meta.project_number or "—")}</div>
    <div><strong>Bearbeiter</strong>{_esc(meta.author or "—")}</div>
    <div><strong>Datum</strong>{_esc(ctx["timestamp"])}</div>
    <div><strong>Regelwerk / Domäne</strong>
      {_esc(project.design_code)} · {_esc(project.domain)}</div>
    <div><strong>Solver</strong>{_esc(solver_lbl)}</div>
    <div><strong>Knoten / Elemente</strong>{len(mesh.nodes)} / {len(mesh.elements)}</div>
    <div><strong>T_ref / T_op / P_max</strong>
      {project.ref_temperature_c:.0f} / {ctx["t_op"]:.0f} °C · {ctx["p_max"] / 1e5:.1f} bar</div>
    <div><strong>Maßgebender Nachweis</strong>
      {_esc(code_check.governing_element_id or "—")}
      ({_esc(code_check.governing_check or "—")})</div>
  </div>

  <section>
    <h2>1. Systemskizze</h2>
    {svg}
  </section>

  <section>
    <h2>2. Querschnitte &amp; Werkstoffe</h2>
    <table>
      <thead><tr>
        <th>Profil-ID</th><th>Norm</th><th>Nennweite</th><th>D_a × t</th><th>A</th>
      </tr></thead>
      <tbody>{sec_rows_html}</tbody>
    </table>
    <table>
      <thead><tr>
        <th>Werkstoff</th><th>Norm</th><th>E (T_ref / T_op)</th>
        <th>α (T_op)</th><th>f_zul (T_ref / T_op)</th>
      </tr></thead>
      <tbody>{mat_rows_html}</tbody>
    </table>
    <div class="disclaimer">{" · ".join(extra_meta_parts)}</div>
  </section>

  <section>
    <h2>3. Randbedingungen &amp; Lagerungskonzept</h2>
    <table>
      <thead><tr>
        <th>Lager</th><th>Typ</th><th>Knoten</th><th>Koord. [m]</th>
        <th>Freiheitsgrade</th><th>μ</th><th>Zul. Kräfte</th>
      </tr></thead>
      <tbody>{sup_rows_html}</tbody>
    </table>
  </section>

  <section>
    <h2>4. Lastfälle &amp; Einwirkungen</h2>
    <table>
      <thead><tr>
        <th>ID</th><th>Bezeichnung</th><th>Typ</th><th>Einwirkung / Zusammenfassung</th>
      </tr></thead>
      <tbody>{lc_rows_html}</tbody>
    </table>
  </section>

  <section>
    <h2>5. Normnachweis ({_esc(code_check.design_code)})</h2>
    {cat_bars_html}
    <ul class="notes">{notes_html}</ul>
    <table>
      <thead><tr>
        <th>Element</th><th>Segment</th><th>Nachweis</th><th>Formel</th>
        <th>SIF</th><th>Wert</th><th>Zulässig</th><th>η</th><th>Status</th>
      </tr></thead>
      <tbody>{check_rows_html}</tbody>
    </table>
  </section>

  <section>
    <h2>6. Ergebnisübersicht je Lastfall</h2>
    <table>
      <thead><tr>
        <th>Lastfall</th><th>Max. σ_vM</th><th>Max. |u| (Knoten)</th>
        <th>Max. M_b</th><th>Max. |N|</th><th>Max. |F_Lager|</th>
      </tr></thead>
      <tbody>{summary_rows_html}</tbody>
    </table>
  </section>

  <section>
    <h2>7. Resultierende Lager- &amp; Ankerkräfte (Rohr → Bauwerk, −R)</h2>
    <h3>Lastfall-Matrix (|F_Anker| [kN], ★ = maßgebend)</h3>
    <table>
      <thead><tr>
        <th>Lager (Typ · DOFs)</th>{matrix_head_html}<th>Max [kN]</th>
      </tr></thead>
      <tbody>{matrix_body_html}</tbody>
    </table>
    <table>
      <thead><tr>
        <th>Lager</th><th>Typ</th><th>Knoten</th><th>Maßg. LF</th>
        <th>Fx [kN]</th><th>Fy [kN]</th><th>Fz [kN]</th>
        <th>|F| [kN]</th><th>|M| [kNm]</th>
        <th>N_Dübel [kN]</th><th>V_Dübel [kN]</th><th>η</th><th>Status</th>
      </tr></thead>
      <tbody>{env_rows_html}</tbody>
    </table>
    <div class="disclaimer">
      4-Dübel-Ankerplatten-Abschätzung für Lochabstand a = {meta.bolt_spacing_mm:.0f} mm
      (starre Platte, ohne EN 1992-4 Betonversagen).
      Vorzeichenkonvention: F_Anker = −R_Rohr (Druck auf Sockel negativ in Z;
      Hänger-Zug auf Decke positiv als N_Dübel).
    </div>
    <table>
      <thead><tr>
        <th>LF</th><th>Lager</th><th>Fx [kN]</th><th>Fy [kN]</th>
        <th>Fz [kN]</th><th>|F| [kN]</th><th>|M| [kNm]</th>
      </tr></thead>
      <tbody>{detail_rows_html}</tbody>
    </table>
  </section>

  {modal_section}
  {warn_section}

  <footer>
    <span>Erstellt mit PipeStress Studio v{_esc(__version__)}</span>
    <span>Regelwerk: {_esc(code_check.design_code)} · Solver: {_esc(solver_lbl)}</span>
  </footer>
</div>
</body>
</html>
"""


def render_markdown_report(
    project: PipingProject,
    mesh: FEMesh,
    results: ResultSet,
    code_check: CodeCheckReport,
    catalog: CatalogStore,
    applied_loads: dict[str, Any],
    field_summaries: dict[str, Any],
    metadata: ReportMetadata | None = None,
) -> str:
    """Render a clean Markdown engineering calculation report."""
    meta = metadata or ReportMetadata()
    ctx = _gather_report_context(
        project, mesh, results, code_check, catalog, applied_loads, field_summaries, meta
    )
    verdict = (
        "NACHWEIS ERFÜLLT (PASS)"
        if code_check.overall_status != "FAIL"
        else "NICHT ERFÜLLT (FAIL)"
    )
    solver_lbl = results.solver_name + (" · STAT_NON_LINE" if results.nonlinear_used else "")

    lines: list[str] = [
        f"# Rohrstatik-Prüfbericht — {project.name}",
        "",
        f"- **Ergebnis:** {verdict} (max. η = **{code_check.max_utilization * 100:.1f} %**)",
        f"- **Projekt-ID / Nr.:** `{project.id}` / {meta.project_number or '—'}",
        f"- **Bearbeiter:** {meta.author or '—'}",
        f"- **Datum:** {ctx['timestamp']}",
        f"- **Regelwerk / Domäne:** `{project.design_code}` / `{project.domain}`",
        f"- **Solver:** `{solver_lbl}`",
        (
            f"- **Modell:** {len(mesh.nodes)} Knoten, {len(mesh.elements)} Elemente, "
            f"{len(mesh.supports)} Lager"
        ),
        (
            f"- **T_ref / T_op / P_max:** {project.ref_temperature_c:.0f} / "
            f"{ctx['t_op']:.0f} °C · {ctx['p_max'] / 1e5:.1f} bar"
        ),
        "",
        "## 1. Querschnitte & Werkstoffe",
        "",
        "| Profil-ID | Norm | Nennweite | D_a × t [mm] | A [cm²] |",
        "| --- | --- | --- | --- | --- |",
    ]
    for sid in ctx["sec_ids"]:
        s = catalog.get_section(sid)
        lines.append(
            f"| {s.id} | {s.standard} | {s.nominal_size} | "
            f"{s.outer_diameter_m * 1000:.1f} × {s.wall_thickness_m * 1000:.2f} | "
            f"{s.area_m2 * 1e4:.2f} |"
        )

    lines.extend(
        [
            "",
            "| Werkstoff | Norm | E (T_ref / T_op) [GPa] | α [×10⁻⁶/K] "
            "| f_zul (T_ref / T_op) [MPa] |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for mid in ctx["mat_ids"]:
        m = catalog.get_material(mid)
        lines.append(
            f"| {m.id} | {m.standard} | {m.E_at(project.ref_temperature_c) / 1e9:.1f} / "
            f"{m.E_at(ctx['t_op']) / 1e9:.1f} | {m.alpha_at(ctx['t_op']) * 1e6:.2f} | "
            f"{m.f_allow_at(project.ref_temperature_c) / 1e6:.1f} / "
            f"{m.f_allow_at(ctx['t_op']) / 1e6:.1f} |"
        )

    lines.extend(
        [
            "",
            "## 2. Randbedingungen & Lagerungskonzept",
            "",
            "| Lager | Typ | Knoten | μ | Zul. Kräfte |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for ms in mesh.supports:
        sup = ctx["sup_map"].get(ms.support_id)
        s_type = sup.support_type if sup else "FixedPoint"
        allow_str = (
            " / ".join(f"{v / 1e3:.1f}" for v in sup.allowable_force_n) + " kN"
            if sup and sup.allowable_force_n
            else "—"
        )
        lines.append(
            f"| {ms.support_id} | {s_type} | {ms.node_id} | {ms.friction_mu:.2f} | {allow_str} |"
        )

    lines.extend(
        [
            "",
            "## 3. Lastfälle & Einwirkungen",
            "",
            "| ID | Bezeichnung | Typ | Zusammenfassung |",
            "| --- | --- | --- | --- |",
        ]
    )
    for lc in project.load_cases:
        app_lc = applied_loads.get(lc.id)
        summary = _get_field(app_lc, "summary", lc.name) if app_lc else lc.name
        lines.append(f"| {lc.id} | {lc.name} | {lc.kind} | {summary} |")

    lines.extend(
        [
            "",
            f"## 4. Normnachweis ({code_check.design_code})",
            "",
            "| Kategorie | Max. Auslastung η |",
            "| --- | --- |",
        ]
    )
    for cat, eta in code_check.summary_by_category.items():
        lines.append(f"| {cat} | {eta * 100:.1f} % |")

    if code_check.notes:
        lines.append("")
        for n in code_check.notes:
            lines.append(f"- {n}")

    lines.extend(
        [
            "",
            "| Element | Nachweis | Formel | Wert | Zulässig | η | Status |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for c in ctx["top_checks"]:
        if c.check_name == "deflection":
            val_s = f"{c.stress_pa * 1000:.2f} mm"
            all_s = f"{c.allowable_pa * 1000:.2f} mm"
        else:
            val_s = f"{c.stress_pa / 1e6:.2f} MPa"
            all_s = f"{c.allowable_pa / 1e6:.2f} MPa"
        lines.append(
            f"| {c.element_id} | {c.check_name} | {c.formula_ref} | "
            f"{val_s} | {all_s} | {c.utilization * 100:.1f} % | {c.status} |"
        )

    lines.extend(
        [
            "",
            "## 5. Resultierende Lager- & Ankerkräfte (Rohr → Bauwerk, −R)",
            "",
            "### Lastfall-Matrix (|F_Anker| [kN], ★ = maßgebend)",
            "",
            "| Lager (Typ · DOFs) | " + " | ".join(ctx["lc_ids"]) + " | Max [kN] |",
            "| --- | " + " | ".join("---" for _ in ctx["lc_ids"]) + " | --- |",
        ]
    )
    for mr in ctx["matrix_rows"]:
        vals = []
        for lc_id in ctx["lc_ids"]:
            entry = mr["per_lc"].get(lc_id)
            if entry is None:
                vals.append("—")
            else:
                f_kn, is_env, is_gov = entry
                pm = "±" if is_env else ""
                vals.append(f"**{pm}{f_kn:.2f} ★**" if is_gov else f"{pm}{f_kn:.2f}")
        lines.append(
            f"| {mr['support_id']} ({mr['support_type']} · {mr['blocked_dofs']}) | "
            + " | ".join(vals)
            + f" | **{mr['max_kn']:.2f}** |"
        )

    lines.extend(
        [
            "",
            f"> 4-Dübel-Abschätzung für Lochabstand a = {meta.bolt_spacing_mm:.0f} mm "
            "(starre Platte, ohne EN 1992-4 Betonversagen).",
            "",
            "| Lager | Typ | Maßg. LF | Fx [kN] | Fy [kN] | Fz [kN] | |F| [kN] "
            "| |M| [kNm] | N_Dübel [kN] | V_Dübel [kN] | Status |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for r in ctx["envelope_rows"]:
        pm = "±" if r["is_env"] else ""
        lines.append(
            f"| {r['support_id']} | {r['support_type']} | {r['load_case_id']} | "
            f"{pm}{r['fx'] / 1e3:.2f} | {pm}{r['fy'] / 1e3:.2f} | {pm}{r['fz'] / 1e3:.2f} | "
            f"{pm}{r['f_tot'] / 1e3:.2f} | {pm}{r['m_tot'] / 1e3:.2f} | "
            f"{r['n_bolt'] / 1e3:.2f} | {r['v_bolt'] / 1e3:.2f} | {r['status']} |"
        )

    if results.modal_results:
        lines.extend(
            [
                "",
                "## 6. Modalanalyse",
                "",
                "| Mode | Frequenz [Hz] | Periode [s] | Eff. Masse X [%] "
                "| Eff. Masse Y [%] | Eff. Masse Z [%] |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for m in results.modal_results:
            lines.append(
                f"| {m.mode_number} | {m.frequency_hz:.2f} | {m.period_s:.3f} | "
                f"{m.mass_eff_x_pct:.1f} | {m.mass_eff_y_pct:.1f} | {m.mass_eff_z_pct:.1f} |"
            )

    lines.extend(["", f"---\n*Erstellt mit PipeStress Studio v{__version__}*"])
    return "\n".join(lines) + "\n"
