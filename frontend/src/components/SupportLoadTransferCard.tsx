import { useState } from "react";
import type {
  DofSpec,
  LoadCase,
  MeshSupportDTO,
  PipingProject,
  SupportCheckResult,
  SupportConfig,
  SupportReaction,
  SupportType,
} from "../types";
import { computeAnchorLoad, type AnchorLoadResult } from "../utils/anchorForces";
import {
  buildPresetRestraints,
  detectSegmentAxialAxis,
  segmentLengthMeters,
} from "../utils/supportPresets";

interface SupportLoadTransferCardProps {
  support: MeshSupportDTO;
  project?: PipingProject | null;
  supportConfig?: SupportConfig | null;
  canDelete?: boolean;
  onUpdateSupport?: (updated: SupportConfig) => void;
  onDeleteSupport?: (supportId: string) => void;
  activeLoadCaseId: string;
  activeLoadCaseKind: string;
  activeReaction: SupportReaction | null;
  envCheck: SupportCheckResult | null;
  allLcRows: {
    lcId: string;
    lcName: string;
    lcKind: string;
    r: SupportReaction | undefined;
  }[];
  loadCases: LoadCase[];
  onSelectLoadCase: (lcId: string) => void;
  onClose: () => void;
}

function formatDofSpec(spec: DofSpec): string {
  if (spec.kind === "rigid") return "starr";
  if (spec.kind === "spring") return `k=${((spec.stiffness ?? 0) / 1e3).toFixed(1)} kN/m`;
  if (spec.kind === "unilateral") return `einseitig (${spec.direction ?? "-"})`;
  if (spec.kind === "gap") return `Spalt ${((spec.gap ?? 0) * 1000).toFixed(1)} mm`;
  return "frei";
}

function SupportSchematicSvg({
  support,
  anchor,
}: {
  support: MeshSupportDTO;
  anchor: AnchorLoadResult | null;
}) {
  const isHanger = support.support_type === "SpringHanger";
  const isSliding = support.support_type === "Sliding";
  const isGuide = support.support_type === "Guide";
  const isFixed = !isHanger && !isSliding && !isGuide;

  const pm = anchor?.isEnvelope ? "±" : "";
  const fzKn = anchor ? anchor.fz / 1e3 : 0;
  const vhKn = anchor ? anchor.vHorizN / 1e3 : 0;
  const mKnm = anchor ? anchor.mTotalNm / 1e3 : 0;
  const hasFreeHoriz =
    support.restraints.ux.kind === "free" || support.restraints.uy.kind === "free";
  const hasVertLoad = anchor != null && Math.abs(fzKn) >= 0.01;
  const hasHorizLoad = anchor != null && vhKn >= 0.01;
  const hasMoment = anchor != null && mKnm >= 0.01;

  // Vertical arrow points in direction of load transferred to building structure
  const downArrow = anchor ? (anchor.isEnvelope ? !isHanger : fzKn < 0) : !isHanger;

  return (
    <div className="anchor-svg-box">
      <svg viewBox="0 0 310 140" width="100%" height="140" aria-label="Lastabtrag-Schema">
        <defs>
          <marker
            id="lt-red"
            viewBox="0 0 10 10"
            refX="8"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#dc2626" />
          </marker>
          <marker
            id="lt-blue"
            viewBox="0 0 10 10"
            refX="8"
            refY="5"
            markerWidth="5"
            markerHeight="5"
            orient="auto-start-reverse"
          >
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#0284c7" />
          </marker>
        </defs>

        {isHanger ? (
          <>
            {/* Ceiling steel beam */}
            <rect x="65" y="10" width="180" height="12" rx="2" fill="#475569" />
            <rect x="132" y="22" width="46" height="6" fill="#334155" />
            {/* Rod + helical spring */}
            <line x1="155" y1="28" x2="155" y2="44" stroke="#64748b" strokeWidth="3" />
            <path
              d="M 155 44 L 145 50 L 165 56 L 145 62 L 165 68 L 155 74"
              fill="none"
              stroke="#16a34a"
              strokeWidth="2.5"
              strokeLinejoin="round"
            />
            <line x1="155" y1="74" x2="155" y2="86" stroke="#64748b" strokeWidth="3" />
            {/* Pipe */}
            <rect
              x="70"
              y="88"
              width="170"
              height="26"
              rx="4"
              fill="#94a3b8"
              stroke="#334155"
              strokeWidth="1.5"
            />
            <rect x="147" y="84" width="16" height="34" rx="2" fill="#15803d" opacity="0.9" />
            {/* Load arrow upward into ceiling */}
            {hasVertLoad && (
              <>
                <line
                  x1="196"
                  y1={downArrow ? 36 : 84}
                  x2="196"
                  y2={downArrow ? 84 : 26}
                  stroke="#dc2626"
                  strokeWidth="2.8"
                  markerEnd="url(#lt-red)"
                />
                <text x="204" y="56" fontSize="10.5" fontWeight="700" fill="#dc2626">
                  {pm}
                  {Math.abs(fzKn).toFixed(2)} kN
                </text>
                <text x="204" y="69" fontSize="9" fill="var(--muted)">
                  {downArrow ? "Druck" : "Hänger-Zug"}
                </text>
              </>
            )}
            <text x="14" y="20" fontSize="9" fontWeight="600" fill="var(--muted)">
              Decke / Träger
            </text>
          </>
        ) : (
          <>
            {/* Concrete / steel foundation */}
            <rect x="85" y="114" width="140" height="18" rx="2" fill="#64748b" opacity="0.55" />
            <line x1="75" y1="114" x2="235" y2="114" stroke="#334155" strokeWidth="1.5" />
            <text x="16" y="128" fontSize="9" fontWeight="600" fill="var(--muted)">
              Bauwerk / Sockel
            </text>

            {/* Support body */}
            {isFixed && (
              <>
                <rect x="115" y="106" width="80" height="8" rx="1" fill="#b91c1c" />
                <rect x="142" y="80" width="26" height="26" fill="#991b1b" />
                {/* 4 anchor bolts indicated as 2 front + 2 rear */}
                <line x1="125" y1="103" x2="125" y2="123" stroke="#1e293b" strokeWidth="3" />
                <line x1="185" y1="103" x2="185" y2="123" stroke="#1e293b" strokeWidth="3" />
                <line x1="134" y1="104" x2="134" y2="120" stroke="#475569" strokeWidth="2" />
                <line x1="176" y1="104" x2="176" y2="120" stroke="#475569" strokeWidth="2" />
              </>
            )}
            {isSliding && (
              <>
                <rect x="130" y="96" width="50" height="5" fill="#0284c7" />
                <rect x="148" y="80" width="14" height="16" fill="#0284c7" />
                <circle cx="140" cy="107" r="5" fill="#334155" />
                <circle cx="170" cy="107" r="5" fill="#334155" />
              </>
            )}
            {isGuide && (
              <>
                <rect x="122" y="106" width="66" height="8" fill="#15803d" />
                <rect x="122" y="54" width="12" height="52" rx="1" fill="#16a34a" />
                <rect x="176" y="54" width="12" height="52" rx="1" fill="#16a34a" />
              </>
            )}

            {/* Pipe */}
            <rect
              x="70"
              y="54"
              width="170"
              height="26"
              rx="4"
              fill="#94a3b8"
              stroke="#334155"
              strokeWidth="1.5"
            />
            {isFixed && <rect x="145" y="50" width="20" height="34" rx="2" fill="#dc2626" />}

            {/* Free thermal movement cue */}
            {hasFreeHoriz && (
              <>
                <line
                  x1="28"
                  y1="67"
                  x2="64"
                  y2="67"
                  stroke="#0284c7"
                  strokeWidth="2"
                  strokeDasharray="4 2"
                  markerStart="url(#lt-blue)"
                  markerEnd="url(#lt-blue)"
                />
                <text x="16" y="55" fontSize="8.5" fontWeight="600" fill="#0284c7">
                  Gleitfrei
                </text>
              </>
            )}

            {/* Vertical force arrow (Pipe -> Support -> Foundation) */}
            {hasVertLoad && (
              <>
                <line
                  x1="155"
                  y1={downArrow ? 16 : 52}
                  x2="155"
                  y2={downArrow ? 50 : 18}
                  stroke="#dc2626"
                  strokeWidth="2.8"
                  markerEnd="url(#lt-red)"
                />
                <text x="164" y="29" fontSize="10.5" fontWeight="700" fill="#dc2626">
                  Fz: {pm}
                  {Math.abs(fzKn).toFixed(2)} kN
                </text>
                <text x="164" y="42" fontSize="9" fill="var(--muted)">
                  {downArrow ? "Druck → Sockel" : "Zug / Abheben"}
                </text>
              </>
            )}

            {/* Horizontal shear arrow */}
            {hasHorizLoad && (
              <>
                <line
                  x1="210"
                  y1="96"
                  x2="258"
                  y2="96"
                  stroke="#dc2626"
                  strokeWidth="2.6"
                  markerEnd="url(#lt-red)"
                />
                <text x="212" y="111" fontSize="9.5" fontWeight="700" fill="#dc2626">
                  V_h: {pm}
                  {vhKn.toFixed(2)} kN
                </text>
              </>
            )}

            {/* Moment arc */}
            {hasMoment && (
              <>
                <path
                  d="M 108 100 A 18 18 0 0 1 124 84"
                  fill="none"
                  stroke="#dc2626"
                  strokeWidth="2"
                  markerEnd="url(#lt-red)"
                />
                <text x="16" y="96" fontSize="9.5" fontWeight="700" fill="#dc2626">
                  |M|: {pm}
                  {mKnm.toFixed(2)} kNm
                </text>
              </>
            )}
          </>
        )}
      </svg>
    </div>
  );
}

export function SupportLoadTransferCard({
  support,
  project,
  supportConfig,
  canDelete = false,
  onUpdateSupport,
  onDeleteSupport,
  activeLoadCaseId,
  activeLoadCaseKind,
  activeReaction,
  envCheck,
  allLcRows,
  onSelectLoadCase,
  onClose,
}: SupportLoadTransferCardProps) {
  const [boltSpacingMm, setBoltSpacingMm] = useState<number>(160);
  const isEnv = activeLoadCaseKind === "seismic_spectrum";

  const anchor = activeReaction
    ? computeAnchorLoad(
        activeReaction,
        support.support_type,
        boltSpacingMm,
        isEnv,
        support.support_id
      )
    : null;

  const pm = isEnv ? "±" : "";
  const isBlocked = (s: DofSpec) => s.kind !== "free";
  const canEdit = Boolean(project && supportConfig && onUpdateSupport);
  const isSegmentAttached = Boolean(supportConfig?.segment_id != null);
  const segLen =
    project && supportConfig?.segment_id
      ? segmentLengthMeters(project, supportConfig.segment_id)
      : 0;
  const activeAxialAxis: "x" | "y" | "z" = (() => {
    if (!supportConfig) return "x";
    if (supportConfig.support_type === "Guide") {
      if (supportConfig.restraints.ux.kind === "free") return "x";
      if (supportConfig.restraints.uy.kind === "free") return "y";
      return "z";
    }
    if (supportConfig.support_type === "AxialStop") {
      if (supportConfig.restraints.ux.kind !== "free") return "x";
      if (supportConfig.restraints.uy.kind !== "free") return "y";
      return "z";
    }
    if (project && supportConfig.segment_id) {
      return detectSegmentAxialAxis(project, supportConfig.segment_id);
    }
    return "x";
  })();

  const handleToggleDof = (dof: "ux" | "uy" | "uz" | "rx" | "ry" | "rz") => {
    if (!supportConfig || !onUpdateSupport) return;
    const cur = supportConfig.restraints[dof];
    const nextSpec: DofSpec = cur.kind === "free" ? { kind: "rigid" } : { kind: "free" };
    onUpdateSupport({
      ...supportConfig,
      restraints: {
        ...supportConfig.restraints,
        [dof]: nextSpec,
      },
    });
  };

  const handleTypeChange = (nextType: SupportType) => {
    if (!project || !supportConfig || !onUpdateSupport) return;
    const axis = supportConfig.segment_id
      ? detectSegmentAxialAxis(project, supportConfig.segment_id)
      : activeAxialAxis;
    onUpdateSupport({
      ...supportConfig,
      support_type: nextType,
      restraints: buildPresetRestraints(nextType, {
        axialAxis: axis,
        unilateral: supportConfig.restraints.uz.kind === "unilateral",
        stiffnessNPerM: supportConfig.restraints.uz.stiffness ?? 45_000,
      }),
    });
  };

  const handleAttachmentSwitch = (mode: "segment" | "node") => {
    if (!project || !supportConfig || !onUpdateSupport) return;
    if (mode === "segment") {
      const targetNode = supportConfig.node_id;
      const touchingSeg =
        project.segments.find(
          (s) => s.start_node_id === targetNode || s.end_node_id === targetNode
        ) ?? project.segments[0];
      if (!touchingSeg) return;
      onUpdateSupport({
        ...supportConfig,
        node_id: null,
        segment_id: touchingSeg.id,
        s: 0.5,
      });
    } else {
      const seg = project.segments.find((s) => s.id === supportConfig.segment_id);
      const targetNodeId = seg?.start_node_id ?? project.nodes[0]?.id;
      if (!targetNodeId) return;
      onUpdateSupport({
        ...supportConfig,
        segment_id: null,
        s: null,
        node_id: targetNodeId,
      });
    }
  };

  return (
    <div className="inspect-card inspect-card-wide">
      <div className="inspect-header">
        <strong>
          Lager {support.support_id} · {support.support_type}
        </strong>
        <button type="button" onClick={onClose}>
          ×
        </button>
      </div>

      <div className="inspect-meta">
        Knoten: {support.node_id} · ({support.coords.map((v) => v.toFixed(2)).join(", ")}) m · μ ={" "}
        {support.friction_mu.toFixed(2)}
      </div>

      <div className="dof-grid">
        {(["ux", "uy", "uz", "rx", "ry", "rz"] as const).map((dof) => {
          const spec = support.restraints[dof];
          const blocked = isBlocked(spec);
          return (
            <button
              key={dof}
              type="button"
              disabled={!canEdit}
              title={canEdit ? `${dof} umschalten (frei ↔ starr)` : undefined}
              className={`dof-chip dof-chip-btn ${blocked ? "dof-chip-blocked" : ""}`}
              onClick={() => handleToggleDof(dof)}
            >
              <span>{dof}:</span> <strong>{formatDofSpec(spec)}</strong>
            </button>
          );
        })}
      </div>

      {canEdit && project && supportConfig && onUpdateSupport && (
        <div className="inspect-block support-editor-block">
          <div className="inspect-subtitle-row">
            <span className="inspect-subtitle">Lager bearbeiten (Live)</span>
            {onDeleteSupport && (
              <button
                type="button"
                className="btn-danger-outline"
                disabled={!canDelete}
                title={
                  canDelete
                    ? "Dieses Lager entfernen"
                    : "Mindestens ein Lager muss im Modell bleiben"
                }
                onClick={() => onDeleteSupport(supportConfig.id)}
              >
                Löschen
              </button>
            )}
          </div>

          <div className="editor-grid">
            <div className="field" style={{ marginBottom: 4 }}>
              <label htmlFor="sup-type-sel">Lagertyp</label>
              <select
                id="sup-type-sel"
                value={supportConfig.support_type}
                onChange={(e) => handleTypeChange(e.target.value as SupportType)}
              >
                <option value="FixedPoint">Festpunkt (FixedPoint)</option>
                <option value="Sliding">Gleitlager (Sliding)</option>
                <option value="Guide">Führung (Guide)</option>
                <option value="AxialStop">Axialanschlag (AxialStop)</option>
                <option value="SpringHanger">Federhänger (SpringHanger)</option>
                <option value="RodHanger">Stab-Hänger (RodHanger)</option>
              </select>
            </div>

            <div className="field" style={{ marginBottom: 4 }}>
              <label>Befestigung</label>
              <div className="segmented-group" style={{ width: "100%" }}>
                <button
                  type="button"
                  style={{ flex: 1 }}
                  className={`seg-btn ${isSegmentAttached ? "active" : ""}`}
                  onClick={() => handleAttachmentSwitch("segment")}
                >
                  Segment
                </button>
                <button
                  type="button"
                  style={{ flex: 1 }}
                  className={`seg-btn ${!isSegmentAttached ? "active" : ""}`}
                  onClick={() => handleAttachmentSwitch("node")}
                >
                  Knoten
                </button>
              </div>
            </div>
          </div>

          {isSegmentAttached ? (
            <div className="editor-attach-row">
              <select
                value={supportConfig.segment_id ?? ""}
                onChange={(e) =>
                  onUpdateSupport({
                    ...supportConfig,
                    node_id: null,
                    segment_id: e.target.value,
                    s: supportConfig.s ?? 0.5,
                  })
                }
              >
                {project.segments.map((seg) => (
                  <option key={seg.id} value={seg.id}>
                    {seg.id} ({seg.start_node_id} → {seg.end_node_id})
                  </option>
                ))}
              </select>
              <div className="field" style={{ marginBottom: 2 }}>
                <label>
                  <span>Position s</span>
                  <span>
                    {((supportConfig.s ?? 0.5) * 100).toFixed(0)} % (
                    {((supportConfig.s ?? 0.5) * segLen).toFixed(2)} m)
                  </span>
                </label>
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.05}
                  value={supportConfig.s ?? 0.5}
                  onChange={(e) =>
                    onUpdateSupport({
                      ...supportConfig,
                      node_id: null,
                      s: Number(e.target.value),
                    })
                  }
                />
              </div>
            </div>
          ) : (
            <div className="field" style={{ marginBottom: 4 }}>
              <label htmlFor="sup-node-sel">Zielknoten</label>
              <select
                id="sup-node-sel"
                value={supportConfig.node_id ?? ""}
                onChange={(e) =>
                  onUpdateSupport({
                    ...supportConfig,
                    segment_id: null,
                    s: null,
                    node_id: e.target.value,
                  })
                }
              >
                {project.nodes.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.id} ({n.coords.map((v) => v.toFixed(1)).join(", ")}) m
                  </option>
                ))}
              </select>
            </div>
          )}

          {(supportConfig.support_type === "Guide" ||
            supportConfig.support_type === "AxialStop") && (
            <div className="editor-inline-row">
              <span>Rohrachse:</span>
              <div className="segmented-group">
                {(["x", "y", "z"] as const).map((ax) => (
                  <button
                    key={ax}
                    type="button"
                    className={`seg-btn ${activeAxialAxis === ax ? "active" : ""}`}
                    onClick={() =>
                      onUpdateSupport({
                        ...supportConfig,
                        restraints: buildPresetRestraints(supportConfig.support_type, {
                          axialAxis: ax,
                        }),
                      })
                    }
                  >
                    {ax.toUpperCase()}
                  </button>
                ))}
              </div>
            </div>
          )}

          {supportConfig.support_type === "Sliding" && (
            <div className="editor-inline-row" style={{ flexWrap: "wrap", gap: 8 }}>
              <label className="checkbox-row" style={{ marginBottom: 0, fontSize: 11 }}>
                <input
                  type="checkbox"
                  checked={supportConfig.restraints.uz.kind === "unilateral"}
                  onChange={(e) =>
                    onUpdateSupport({
                      ...supportConfig,
                      restraints: {
                        ...supportConfig.restraints,
                        uz: e.target.checked
                          ? { kind: "unilateral", direction: "-" }
                          : { kind: "rigid" },
                      },
                    })
                  }
                />
                Einseitig (Abheben)
              </label>
              <label className="bolt-input-label">
                μ:
                <input
                  type="number"
                  min={0}
                  max={1.5}
                  step={0.05}
                  value={supportConfig.friction_mu ?? 0}
                  onChange={(e) =>
                    onUpdateSupport({
                      ...supportConfig,
                      friction_mu: Math.max(0, Number(e.target.value) || 0),
                    })
                  }
                />
              </label>
            </div>
          )}

          {(supportConfig.support_type === "SpringHanger" ||
            supportConfig.support_type === "ConstantHanger") && (
            <div className="editor-inline-row">
              <span>Steifigkeit k [kN/m]:</span>
              <input
                type="number"
                min={1}
                step={5}
                style={{ width: 82 }}
                value={((supportConfig.restraints.uz.stiffness ?? 45_000) / 1e3).toFixed(0)}
                onChange={(e) => {
                  const kNPerM = Math.max(0.1, Number(e.target.value) || 45);
                  onUpdateSupport({
                    ...supportConfig,
                    restraints: {
                      ...supportConfig.restraints,
                      uz: { kind: "spring", stiffness: kNPerM * 1e3 },
                    },
                  });
                }}
              />
            </div>
          )}
        </div>
      )}

      <SupportSchematicSvg support={support} anchor={anchor} />

      {anchor && (
        <div className="inspect-block">
          <div className="inspect-subtitle-row">
            <span className="inspect-subtitle">
              Ankerlast Rohr → Bauwerk ({activeLoadCaseId})
            </span>
            {anchor.verticalMode !== "neutral" && (
              <span
                className={
                  anchor.verticalMode === "tension"
                    ? "anchor-badge anchor-badge-tension"
                    : "anchor-badge anchor-badge-compression"
                }
              >
                {support.support_type === "SpringHanger" && anchor.verticalMode === "tension"
                  ? "Hänger-Zug"
                  : anchor.verticalMode === "tension"
                  ? "Zug / Abheben"
                  : "Druck"}
              </span>
            )}
          </div>
          <div className="force-grid">
            <span>
              Fx: {pm}
              {(anchor.fx / 1e3).toFixed(2)} kN
            </span>
            <span>
              Fy: {pm}
              {(anchor.fy / 1e3).toFixed(2)} kN
            </span>
            <span>
              Fz: {pm}
              {(anchor.fz / 1e3).toFixed(2)} kN
            </span>
            <span>
              Mx: {pm}
              {(anchor.mx / 1e3).toFixed(2)} kNm
            </span>
            <span>
              My: {pm}
              {(anchor.my / 1e3).toFixed(2)} kNm
            </span>
            <span>
              Mz: {pm}
              {(anchor.mz / 1e3).toFixed(2)} kNm
            </span>
          </div>
          <div className="force-totals">
            |F| ={" "}
            <strong>
              {pm}
              {(anchor.fTotalN / 1e3).toFixed(2)} kN
            </strong>{" "}
            · V_h ={" "}
            <strong>
              {pm}
              {(anchor.vHorizN / 1e3).toFixed(2)} kN
            </strong>{" "}
            · |M| ={" "}
            <strong>
              {pm}
              {(anchor.mTotalNm / 1e3).toFixed(2)} kNm
            </strong>
          </div>
        </div>
      )}

      {anchor && (
        <div className="inspect-block">
          <div className="inspect-subtitle-row">
            <span className="inspect-subtitle">4-Dübel-Abschätzung (Ankerplatte)</span>
            <label className="bolt-input-label">
              a:
              <input
                type="number"
                min={60}
                max={600}
                step={10}
                value={boltSpacingMm}
                onChange={(e) => setBoltSpacingMm(Math.max(40, Number(e.target.value) || 160))}
              />
              mm
            </label>
          </div>
          <div className="force-grid" style={{ gridTemplateColumns: "1fr 1fr" }}>
            <span>
              N_Dübel,max:{" "}
              <strong>{(anchor.boltTensionMaxN / 1e3).toFixed(2)} kN</strong>
            </span>
            <span>
              V_Dübel,max:{" "}
              <strong>{(anchor.boltShearMaxN / 1e3).toFixed(2)} kN</strong>
            </span>
          </div>
          <div className="anchor-disclaimer">
            Richtwert für starre 4-Dübel-Platte (ohne EN 1992-4 Betonversagen).
          </div>
        </div>
      )}

      {(envCheck?.allowable_force_n || envCheck?.allowable_moment_nm) && (
        <div className="inspect-block">
          <div className="inspect-check-row" style={{ borderTop: "none", flexWrap: "wrap", gap: 4 }}>
            <span>
              {envCheck.allowable_force_n && (
                <>
                  Zul. F: (
                  {envCheck.allowable_force_n.map((v) => (v / 1e3).toFixed(1)).join(" / ")}) kN
                </>
              )}
              {envCheck.allowable_moment_nm && (
                <>
                  {envCheck.allowable_force_n ? " · " : ""}Zul. M: (
                  {envCheck.allowable_moment_nm.map((v) => (v / 1e3).toFixed(1)).join(" / ")}) kNm
                </>
              )}
            </span>
            <span className={envCheck.status === "FAIL" ? "txt-fail" : "txt-pass"}>
              η = {(envCheck.utilization * 100).toFixed(1)} % ({envCheck.load_case_id})
            </span>
          </div>
          <div className="bar-track" style={{ marginTop: 3 }}>
            <div
              className="bar-fill"
              style={{
                width: `${Math.min(envCheck.utilization * 100, 100)}%`,
                background:
                  envCheck.utilization > 1.0
                    ? "var(--fail)"
                    : envCheck.utilization >= 0.75
                    ? "var(--warn)"
                    : "var(--pass)",
              }}
            />
          </div>
        </div>
      )}

      <div className="inspect-block">
        <div className="inspect-subtitle">Alle Lastfälle — Ankerlast [kN] (Klick wechselt LF)</div>
        <table className="mini-table">
          <thead>
            <tr>
              <th>LF</th>
              <th>Fx</th>
              <th>Fy</th>
              <th>Fz</th>
              <th>|F|</th>
            </tr>
          </thead>
          <tbody>
            {allLcRows.map((row) => {
              const rowEnv = row.lcKind === "seismic_spectrum";
              const a = row.r
                ? computeAnchorLoad(
                    row.r,
                    support.support_type,
                    boltSpacingMm,
                    rowEnv,
                    support.support_id
                  )
                : null;
              const rowPm = rowEnv ? "±" : "";
              return (
                <tr
                  key={row.lcId}
                  style={{ cursor: "pointer" }}
                  className={row.lcId === activeLoadCaseId ? "row-selected" : ""}
                  onClick={() => onSelectLoadCase(row.lcId)}
                >
                  <td>{row.lcId}</td>
                  <td>{a ? `${rowPm}${(a.fx / 1e3).toFixed(2)}` : "—"}</td>
                  <td>{a ? `${rowPm}${(a.fy / 1e3).toFixed(2)}` : "—"}</td>
                  <td>{a ? `${rowPm}${(a.fz / 1e3).toFixed(2)}` : "—"}</td>
                  <td>{a ? `${rowPm}${(a.fTotalN / 1e3).toFixed(2)}` : "—"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
