"""Engineering heuristics for Phase 4 support placement, spans, and profile downsizing."""

from __future__ import annotations

import math
from dataclasses import dataclass

from pipestress.catalog import CatalogStore
from pipestress.codes.common import extract_operating_conditions
from pipestress.model import (
    Axis,
    BendSegment,
    CompensatorSegment,
    DofRestraints,
    DofSpec,
    PipingProject,
    Segment,
    StraightPipeSegment,
    Support,
    SupportType,
)

from .models import OptimizationConfig, SpanInfo

G_STD = 9.80665

SUPPORT_TYPE_COSTS: dict[SupportType, float] = {
    "RodHanger": 0.85,
    "Sliding": 1.0,
    "Guide": 1.35,
    "AxialStop": 1.45,
    "SpringHanger": 2.40,
    "ConstantHanger": 3.50,
    "Snubber": 3.00,
    "FixedPoint": 2.80,
}

SPRING_STIFFNESS_CHOICES: tuple[float, ...] = (
    12_000.0,
    20_000.0,
    30_000.0,
    45_000.0,
    70_000.0,
    110_000.0,
)


@dataclass(frozen=True)
class CandidateSlot:
    """Parametric candidate position along a straight pipe segment."""

    segment_id: str
    s: float
    length_m: float
    axial_axis: Axis
    near_riser_or_nozzle: bool


def _segment_length_and_axis(
    seg: Segment,
    node_coords: dict[str, tuple[float, float, float]],
) -> tuple[float, float, Axis]:
    p1 = node_coords[seg.start_node_id]
    p2 = node_coords[seg.end_node_id]
    dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
    length = math.sqrt(dx * dx + dy * dy + dz * dz)
    horiz_ratio = math.hypot(dx, dy) / max(length, 1e-12)
    adx, ady, adz = abs(dx), abs(dy), abs(dz)
    if adx >= ady and adx >= adz:
        axis: Axis = "x"
    elif ady >= adx and ady >= adz:
        axis = "y"
    else:
        axis = "z"
    return length, horiz_ratio, axis


def _segment_line_weight_n_per_m(
    seg: Segment,
    catalog: CatalogStore,
    t_op_c: float,
) -> float:
    sec = catalog.get_section(seg.section_id)
    mat = catalog.get_material(seg.material_id)
    m_total = sec.area_m2 * mat.density_kg_m3
    if seg.fluid_id is not None:
        fld = catalog.get_fluid(seg.fluid_id)
        m_total += sec.inner_area_m2 * fld.density_at(t_op_c)
    if seg.insulation_id is not None:
        ins = catalog.get_insulation(seg.insulation_id)
        r_i = sec.outer_radius_m
        r_o = r_i + ins.thickness_m
        a_ins = math.pi * (r_o * r_o - r_i * r_i)
        m_total += a_ins * ins.density_kg_m3
        m_total += 2.0 * math.pi * r_o * ins.cladding_mass_kg_m2
    return max(m_total * G_STD, 1.0)


def compute_allowable_span_m(
    seg: Segment,
    catalog: CatalogStore,
    t_op_c: float,
    max_span_override: float | None = None,
) -> float:
    """Compute allowable horizontal straight-pipe span from L/250 sag and gravity stress."""
    sec = catalog.get_section(seg.section_id)
    mat = catalog.get_material(seg.material_id)
    q = _segment_line_weight_n_per_m(seg, catalog, t_op_c)
    e_mod = max(mat.E_at(t_op_c), 1e6)
    f_h = max(mat.f_allow_at(t_op_c), 1e5)

    # Continuous-beam sag (|uz| <= L/250): w = q L^4 / (185 E I) => L = (185 E I / (250 q))^(1/3)
    l_def = ((185.0 * e_mod * sec.Iy_m4) / (250.0 * q)) ** (1.0 / 3.0)
    # Bending stress limit: sigma = q L^2 / (10 W) <= 0.5 f_h => L = sqrt(5 f_h W / q)
    l_str = math.sqrt((5.0 * f_h * sec.Wy_m3) / q)

    span = max(0.8, min(8.0, l_def, l_str))
    if max_span_override is not None:
        span = min(span, max_span_override)
    return round(span, 3)


def detect_nozzle_support_ids(project: PipingProject) -> set[str]:
    """Identify equipment nozzle supports that must stay locked and are force-monitored."""
    node_roles = {n.id: n.role for n in project.nodes}
    nozzles: set[str] = set()
    for sup in project.supports:
        sid_up = sup.id.upper()
        if (
            sup.allowable_moment_nm is not None
            or sid_up.startswith("NOZ_")
            or sid_up.startswith("FIX_NOZ")
            or (sup.node_id is not None and node_roles.get(sup.node_id) == "nozzle")
        ):
            nozzles.add(sup.id)
    return nozzles


def detect_locked_support_ids(
    project: PipingProject,
    config: OptimizationConfig,
) -> set[str]:
    """Determine supports that the optimizer is forbidden to remove or move."""
    locked: set[str] = set(config.locked_support_ids)
    locked.update(detect_nozzle_support_ids(project))

    fixed_ids: list[str] = []
    for sup in project.supports:
        if sup.locked or sup.id.upper().startswith("ANC_"):
            locked.add(sup.id)
        if sup.support_type == "FixedPoint":
            fixed_ids.append(sup.id)

    # Protect FixedPoints when there are <= 2 to preserve static determinacy
    if len(fixed_ids) <= 2:
        locked.update(fixed_ids)

    return locked


def _node_has_vertical_or_nozzle(project: PipingProject, node_id: str) -> bool:
    node = next((n for n in project.nodes if n.id == node_id), None)
    if node is not None and node.role == "nozzle":
        return True
    node_coords = {n.id: n.coords for n in project.nodes}
    for seg in project.segments:
        if node_id not in (seg.start_node_id, seg.end_node_id):
            continue
        p1 = node_coords[seg.start_node_id]
        p2 = node_coords[seg.end_node_id]
        dz = abs(p2[2] - p1[2])
        length = math.sqrt((p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2 + dz * dz)
        if length > 1e-6 and dz / length > 0.7:
            return True
    return False


def compute_span_metrics(
    project: PipingProject,
    catalog: CatalogStore,
    config: OptimizationConfig,
) -> tuple[list[SpanInfo], float, float, int]:
    """Compute free-span metrics across all horizontal straight non-buried pipe segments."""
    t_op, _ = extract_operating_conditions(project)
    node_coords = {n.id: n.coords for n in project.nodes}

    node_supports: dict[str, list[Support]] = {}
    seg_supports: dict[str, list[float]] = {}
    for sup in project.supports:
        if sup.restraints.uz.kind == "free":
            continue
        if sup.node_id is not None:
            node_supports.setdefault(sup.node_id, []).append(sup)
        elif sup.segment_id is not None and sup.s is not None:
            seg_supports.setdefault(sup.segment_id, []).append(sup.s)

    span_table: list[SpanInfo] = []
    worst_actual = 0.0
    worst_allow = config.max_span_m or 8.0
    violations = 0

    for seg in project.segments:
        if not isinstance(seg, StraightPipeSegment) or seg.soil_profile_id is not None:
            continue
        sec = catalog.get_section(seg.section_id)
        if sec.profile_shape != "pipe":
            continue
        length, horiz_ratio, _ = _segment_length_and_axis(seg, node_coords)
        if length < 0.5 or horiz_ratio < 0.5:
            continue

        allow_span = compute_allowable_span_m(seg, catalog, t_op, config.max_span_m)
        s_pts = sorted(set([0.0, 1.0, *seg_supports.get(seg.id, [])]))
        max_gap = max((s_pts[i + 1] - s_pts[i]) * length for i in range(len(s_pts) - 1))

        # Only mark OK if end nodes or interior supports hold gravity well enough
        ok = max_gap <= allow_span + 1e-6
        if not ok:
            violations += 1
        worst_actual = max(worst_actual, max_gap)
        worst_allow = min(worst_allow, allow_span)
        span_table.append(
            SpanInfo(
                segment_id=seg.id,
                length_m=round(length, 3),
                allowable_span_m=round(allow_span, 3),
                actual_max_span_m=round(max_gap, 3),
                ok=ok,
            )
        )

    if not span_table:
        worst_allow = config.max_span_m or 0.0
    return span_table, round(worst_actual, 3), round(worst_allow, 3), violations


def generate_candidate_slots(
    project: PipingProject,
    catalog: CatalogStore,
    config: OptimizationConfig,
) -> list[CandidateSlot]:
    """Generate parametric support candidate slots respecting bend/compensator exclusions."""
    node_coords = {n.id: n.coords for n in project.nodes}
    flex_nodes: set[str] = set()
    for seg in project.segments:
        if isinstance(seg, (BendSegment, CompensatorSegment)):
            flex_nodes.add(seg.start_node_id)
            flex_nodes.add(seg.end_node_id)

    slots: list[CandidateSlot] = []
    for seg in project.segments:
        if not isinstance(seg, StraightPipeSegment) or seg.soil_profile_id is not None:
            continue
        sec = catalog.get_section(seg.section_id)
        if sec.profile_shape != "pipe":
            continue
        length, horiz_ratio, axis = _segment_length_and_axis(seg, node_coords)
        if length < 0.8 or horiz_ratio < 0.5:
            continue

        s_min = (
            min(0.45, config.bend_exclusion_m / length)
            if seg.start_node_id in flex_nodes
            else 0.15
        )
        s_max = (
            max(0.55, 1.0 - config.bend_exclusion_m / length)
            if seg.end_node_id in flex_nodes
            else 0.85
        )
        if s_min >= s_max - 0.04:
            continue

        n_pts = max(3, min(7, int(round(length / 0.85))))
        near_rn = _node_has_vertical_or_nozzle(
            project, seg.start_node_id
        ) or _node_has_vertical_or_nozzle(project, seg.end_node_id)

        for k in range(n_pts):
            frac = k / max(n_pts - 1, 1)
            s_val = round(s_min + frac * (s_max - s_min), 3)
            slots.append(
                CandidateSlot(
                    segment_id=seg.id,
                    s=s_val,
                    length_m=length,
                    axial_axis=axis,
                    near_riser_or_nozzle=near_rn,
                )
            )
    return slots


def make_parametric_support(
    sup_id: str,
    slot: CandidateSlot,
    support_type: SupportType,
    stiffness: float = 30_000.0,
) -> Support:
    """Instantiate a generated parametric support aligned to the pipe axis."""
    if support_type == "Sliding":
        return Support(
            id=sup_id,
            segment_id=slot.segment_id,
            s=slot.s,
            source="generated",
            support_type="Sliding",
            restraints=DofRestraints(uz=DofSpec(kind="rigid")),
        )
    if support_type == "Guide":
        kwargs = {
            f"u{ax}": DofSpec(kind="rigid") for ax in ("x", "y", "z") if ax != slot.axial_axis
        }
        return Support(
            id=sup_id,
            segment_id=slot.segment_id,
            s=slot.s,
            source="generated",
            support_type="Guide",
            restraints=DofRestraints(**kwargs),
        )
    if support_type == "AxialStop":
        kwargs = {f"u{slot.axial_axis}": DofSpec(kind="rigid")}
        return Support(
            id=sup_id,
            segment_id=slot.segment_id,
            s=slot.s,
            source="generated",
            support_type="AxialStop",
            restraints=DofRestraints(**kwargs),
        )
    if support_type == "SpringHanger":
        return Support(
            id=sup_id,
            segment_id=slot.segment_id,
            s=slot.s,
            source="generated",
            support_type="SpringHanger",
            restraints=DofRestraints(uz=DofSpec(kind="spring", stiffness=stiffness)),
        )
    if support_type == "RodHanger":
        return Support(
            id=sup_id,
            segment_id=slot.segment_id,
            s=slot.s,
            source="generated",
            support_type="RodHanger",
            restraints=DofRestraints(uz=DofSpec(kind="rigid")),
        )
    # Fallback to sliding
    return Support(
        id=sup_id,
        segment_id=slot.segment_id,
        s=slot.s,
        source="generated",
        support_type="Sliding",
        restraints=DofRestraints(uz=DofSpec(kind="rigid")),
    )


def build_heuristic_seed_supports(
    project: PipingProject,
    catalog: CatalogStore,
    config: OptimizationConfig,
    slots: list[CandidateSlot],
) -> list[Support]:
    """Stage 1 heuristic: keep locked supports and fill excessive free spans."""
    locked_ids = detect_locked_support_ids(project, config)
    allowed = list(config.allowed_support_types) or ["Sliding"]
    kept = [s.model_copy(deep=True) for s in project.supports if s.id in locked_ids]
    temp_proj = project.model_copy(update={"supports": kept})
    span_table, _, _, _ = compute_span_metrics(temp_proj, catalog, config)

    slots_by_seg: dict[str, list[CandidateSlot]] = {}
    for sl in slots:
        slots_by_seg.setdefault(sl.segment_id, []).append(sl)

    used_counter = 1
    existing_s: dict[str, list[float]] = {}
    for s in kept:
        if s.segment_id is not None and s.s is not None:
            existing_s.setdefault(s.segment_id, []).append(s.s)

    for info in span_table:
        if info.ok:
            continue
        seg_slots = slots_by_seg.get(info.segment_id, [])
        if not seg_slots:
            continue
        n_needed = max(1, math.ceil(info.length_m / max(info.allowable_span_m, 0.5)) - 1)
        taken = list(existing_s.get(info.segment_id, []))
        for step in range(n_needed):
            target_s = (step + 1) / (n_needed + 1)
            best_slot = min(seg_slots, key=lambda sl: abs(sl.s - target_s))
            if any(abs(best_slot.s - ts) < 0.10 for ts in taken):
                continue
            taken.append(best_slot.s)
            if best_slot.near_riser_or_nozzle and "SpringHanger" in allowed:
                s_type: SupportType = "SpringHanger"
            elif "Guide" in allowed and step % 2 == 1:
                s_type = "Guide"
            elif "Sliding" in allowed:
                s_type = "Sliding"
            else:
                s_type = allowed[0]
            kept.append(
                make_parametric_support(
                    f"OPT_{used_counter}",
                    best_slot,
                    s_type,
                    stiffness=30_000.0,
                )
            )
            used_counter += 1

    return kept


def get_profile_downsize_candidates(section_id: str, catalog: CatalogStore) -> list[str]:
    """Return same-shape structural steel sections (i_beam/box) with area <= current."""
    cur = catalog.get_section(section_id)
    if cur.profile_shape not in ("i_beam", "box"):
        return []
    matches = [
        sec
        for sec in catalog.list_sections()
        if sec.profile_shape == cur.profile_shape and sec.area_m2 <= cur.area_m2 + 1e-9
    ]
    matches.sort(key=lambda s: s.area_m2)
    return [m.id for m in matches]


def compute_steel_mass_kg(project: PipingProject, catalog: CatalogStore) -> float:
    """Compute total bare metal mass [kg] of all pipe and structural beam segments."""
    node_coords = {n.id: n.coords for n in project.nodes}
    total = 0.0
    for seg in project.segments:
        sec = catalog.get_section(seg.section_id)
        mat = catalog.get_material(seg.material_id)
        if isinstance(seg, BendSegment):
            p1 = node_coords[seg.start_node_id]
            p2 = node_coords[seg.end_node_id]
            chord = math.sqrt(sum((p2[i] - p1[i]) ** 2 for i in range(3)))
            sin_half = min(1.0, chord / (2.0 * max(seg.radius, 1e-6)))
            length = 2.0 * seg.radius * math.asin(sin_half)
        else:
            length, _, _ = _segment_length_and_axis(seg, node_coords)
        total += sec.area_m2 * mat.density_kg_m3 * length
    return round(total, 2)


def compute_support_cost(supports: list[Support], locked_ids: set[str]) -> float:
    """Total weighted support cost across mutable (non-locked) supports."""
    return round(
        sum(
            SUPPORT_TYPE_COSTS.get(s.support_type, 1.0)
            for s in supports
            if s.id not in locked_ids
        ),
        3,
    )
