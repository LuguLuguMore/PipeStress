import type { DofRestraints, DofSpec, PipingProject, SupportConfig, SupportType } from "../types";

const FREE: DofSpec = { kind: "free" };
const RIGID: DofSpec = { kind: "rigid" };

export function detectSegmentAxialAxis(
  project: PipingProject,
  segmentId: string
): "x" | "y" | "z" {
  const seg = project.segments.find((s) => s.id === segmentId);
  if (!seg) return "x";
  const n1 = project.nodes.find((n) => n.id === seg.start_node_id);
  const n2 = project.nodes.find((n) => n.id === seg.end_node_id);
  if (!n1 || !n2) return "x";
  const dx = Math.abs(n2.coords[0] - n1.coords[0]);
  const dy = Math.abs(n2.coords[1] - n1.coords[1]);
  const dz = Math.abs(n2.coords[2] - n1.coords[2]);
  if (dy >= dx && dy >= dz) return "y";
  if (dz >= dx && dz >= dy) return "z";
  return "x";
}

export function segmentLengthMeters(project: PipingProject, segmentId: string): number {
  const seg = project.segments.find((s) => s.id === segmentId);
  if (!seg) return 0;
  const n1 = project.nodes.find((n) => n.id === seg.start_node_id);
  const n2 = project.nodes.find((n) => n.id === seg.end_node_id);
  if (!n1 || !n2) return 0;
  return Math.hypot(
    n2.coords[0] - n1.coords[0],
    n2.coords[1] - n1.coords[1],
    n2.coords[2] - n1.coords[2]
  );
}

export function buildPresetRestraints(
  supportType: SupportType,
  opts?: { axialAxis?: "x" | "y" | "z"; unilateral?: boolean; stiffnessNPerM?: number }
): DofRestraints {
  const axis = opts?.axialAxis ?? "x";
  const k = Math.max(100, opts?.stiffnessNPerM ?? 45_000);
  const base: DofRestraints = {
    ux: { ...FREE },
    uy: { ...FREE },
    uz: { ...FREE },
    rx: { ...FREE },
    ry: { ...FREE },
    rz: { ...FREE },
  };

  if (supportType === "FixedPoint") {
    return {
      ux: { ...RIGID },
      uy: { ...RIGID },
      uz: { ...RIGID },
      rx: { ...RIGID },
      ry: { ...RIGID },
      rz: { ...RIGID },
    };
  }
  if (supportType === "Sliding") {
    base.uz = opts?.unilateral ? { kind: "unilateral", direction: "-" } : { ...RIGID };
    return base;
  }
  if (supportType === "Guide") {
    if (axis !== "x") base.ux = { ...RIGID };
    if (axis !== "y") base.uy = { ...RIGID };
    if (axis !== "z") base.uz = { ...RIGID };
    return base;
  }
  if (supportType === "AxialStop") {
    if (axis === "x") base.ux = { ...RIGID };
    if (axis === "y") base.uy = { ...RIGID };
    if (axis === "z") base.uz = { ...RIGID };
    return base;
  }
  if (supportType === "SpringHanger" || supportType === "ConstantHanger") {
    base.uz = { kind: "spring", stiffness: k };
    return base;
  }
  // RodHanger / Snubber
  base.uz = { ...RIGID };
  return base;
}

export function compactBlockedDofs(restraints: DofRestraints): string {
  const out: string[] = [];
  for (const key of ["ux", "uy", "uz", "rx", "ry", "rz"] as const) {
    const sp = restraints[key];
    if (sp.kind === "free") continue;
    const lbl = key.toUpperCase();
    if (sp.kind === "rigid") out.push(lbl);
    else if (sp.kind === "spring") out.push(`${lbl}(k)`);
    else if (sp.kind === "unilateral") out.push(`${lbl}(${sp.direction ?? "−"})`);
    else if (sp.kind === "gap") out.push(`${lbl}(g)`);
  }
  return out.length > 0 ? out.join(" ") : "frei";
}

export function createNewSupport(project: PipingProject): SupportConfig {
  const existing = new Set(project.supports.map((s) => s.id));
  let idx = 1;
  while (existing.has(`SUP_${idx}`)) idx += 1;

  const straights = project.segments.filter((s) => s.kind === "straight");
  const pool = straights.length > 0 ? straights : project.segments;
  let bestSeg = pool[0];
  let bestLen = -1;
  for (const seg of pool) {
    const len = segmentLengthMeters(project, seg.id);
    if (len > bestLen) {
      bestLen = len;
      bestSeg = seg;
    }
  }

  return {
    id: `SUP_${idx}`,
    segment_id: bestSeg ? bestSeg.id : null,
    s: bestSeg ? 0.5 : null,
    node_id: bestSeg ? null : project.nodes[0]?.id ?? null,
    source: "generated",
    locked: false,
    support_type: "Sliding",
    restraints: buildPresetRestraints("Sliding"),
    friction_mu: 0,
    allowable_force_n: null,
  };
}
