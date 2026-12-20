import { useEffect, useState } from "react";
import { optimizeProject } from "../api";
import type {
  OptimizationConfig,
  OptimizationGoal,
  OptimizationReport,
  PipingProject,
} from "../types";

interface OptimizerModalProps {
  open: boolean;
  project: PipingProject | null;
  asterOnline: boolean;
  onClose: () => void;
  onApplyProject: (nextProject: PipingProject) => void;
}

function defaultLockedIds(project: PipingProject | null): string[] {
  if (!project) return [];
  const nodeRoles = new Map(project.nodes.map((n) => [n.id, n.role]));
  const locked = new Set<string>();
  const fixedIds: string[] = [];
  for (const s of project.supports) {
    const up = s.id.toUpperCase();
    if (
      s.locked ||
      s.allowable_moment_nm ||
      up.startsWith("NOZ_") ||
      up.startsWith("FIX_NOZ") ||
      up.startsWith("ANC_") ||
      (s.node_id && nodeRoles.get(s.node_id) === "nozzle")
    ) {
      locked.add(s.id);
    }
    if (s.support_type === "FixedPoint") fixedIds.push(s.id);
  }
  if (fixedIds.length <= 2) {
    fixedIds.forEach((id) => locked.add(id));
  }
  return Array.from(locked);
}

export function OptimizerModal({
  open,
  project,
  asterOnline,
  onClose,
  onApplyProject,
}: OptimizerModalProps) {
  const [goal, setGoal] = useState<OptimizationGoal>("balanced");
  const [targetUtilPct, setTargetUtilPct] = useState<number>(90);
  const [maxSpanText, setMaxSpanText] = useState<string>("");
  const [bendExclM, setBendExclM] = useState<number>(0.45);
  const [optimizeProfiles, setOptimizeProfiles] = useState<boolean>(true);
  const [verifyAster, setVerifyAster] = useState<boolean>(false);
  const [lockedIds, setLockedIds] = useState<string[]>([]);

  const [busy, setBusy] = useState<boolean>(false);
  const [err, setErr] = useState<string | null>(null);
  const [report, setReport] = useState<OptimizationReport | null>(null);
  const [selectedRank, setSelectedRank] = useState<number>(1);

  useEffect(() => {
    if (open && project) {
      setLockedIds(defaultLockedIds(project));
      setReport(null);
      setErr(null);
      setSelectedRank(1);
    }
  }, [open, project]);

  if (!open || !project) return null;

  const toggleLock = (id: string) => {
    setLockedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleRun = async () => {
    setBusy(true);
    setErr(null);
    const parsedSpan = maxSpanText.trim() === "" ? null : Number(maxSpanText);
    const config: OptimizationConfig = {
      goal,
      target_utilization: Math.min(1, Math.max(0.2, targetUtilPct / 100)),
      max_span_m:
        parsedSpan !== null && Number.isFinite(parsedSpan) && parsedSpan > 0.2
          ? parsedSpan
          : null,
      bend_exclusion_m: Math.max(0, bendExclM),
      allowed_support_types: [
        "Sliding",
        "Guide",
        "SpringHanger",
        "RodHanger",
        "AxialStop",
      ],
      locked_support_ids: lockedIds,
      optimize_profiles: optimizeProfiles,
      max_iterations: 48,
      top_k: 3,
      verify_with_code_aster: verifyAster && asterOnline,
      seed: 42,
    };
    try {
      const res = await optimizeProject(project, config);
      setReport(res);
      setSelectedRank(res.variants[0]?.rank ?? 1);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const activeVariant =
    report?.variants.find((v) => v.rank === selectedRank) ?? report?.variants[0] ?? null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card modal-card-lg" onClick={(e) => e.stopPropagation()}>
        <div className="legend-header">
          <strong>Lagerungs-, Stützweiten-, Stutzenlast- &amp; Träger-Optimierung</strong>
          <button type="button" onClick={onClose}>
            Schließen
          </button>
        </div>

        <div className="opt-grid">
          <div className="opt-config">
            <div className="field">
              <label htmlFor="opt-goal">Optimierungsziel</label>
              <select
                id="opt-goal"
                value={goal}
                onChange={(e) => setGoal(e.target.value as OptimizationGoal)}
              >
                <option value="balanced">Ausgewogen (Lager + Stutzen + Masse)</option>
                <option value="min_supports">Minimale Halterungen</option>
                <option value="min_nozzle_loads">Stutzenlast minimieren</option>
                <option value="min_weight">Träger / Stahlmasse reduzieren</option>
              </select>
            </div>

            <div className="opt-row-2">
              <div className="field">
                <label htmlFor="opt-util">Ziel-Auslastung η [%]</label>
                <input
                  id="opt-util"
                  type="number"
                  min={20}
                  max={100}
                  step={5}
                  value={targetUtilPct}
                  onChange={(e) => setTargetUtilPct(Number(e.target.value) || 90)}
                />
              </div>
              <div className="field">
                <label htmlFor="opt-span">Max. Stützweite [m]</label>
                <input
                  id="opt-span"
                  type="number"
                  min={0.5}
                  step={0.25}
                  placeholder="auto (L/250)"
                  value={maxSpanText}
                  onChange={(e) => setMaxSpanText(e.target.value)}
                />
              </div>
            </div>

            <div className="field">
              <label htmlFor="opt-bend-excl">Bogen-Freihaltezone [m]</label>
              <input
                id="opt-bend-excl"
                type="number"
                min={0}
                max={2}
                step={0.05}
                value={bendExclM}
                onChange={(e) => setBendExclM(Number(e.target.value) || 0)}
              />
            </div>

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={optimizeProfiles}
                onChange={(e) => setOptimizeProfiles(e.target.checked)}
              />
              Stahlträger-Profile reduzieren (HEB/IPE/RACK)
            </label>

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={verifyAster && asterOnline}
                disabled={!asterOnline}
                onChange={(e) => setVerifyAster(e.target.checked)}
              />
              Top-Variante mit code_aster verifizieren
              {!asterOnline && <span style={{ color: "var(--muted)" }}> (offline)</span>}
            </label>

            <div className="field" style={{ marginTop: 6 }}>
              <label>Gesperrte Bestands-Lager (nicht verschieben/löschen)</label>
              <div className="opt-lock-list">
                {project.supports.map((s) => (
                  <label key={s.id} className="checkbox-row" style={{ marginBottom: 2 }}>
                    <input
                      type="checkbox"
                      checked={lockedIds.includes(s.id)}
                      onChange={() => toggleLock(s.id)}
                    />
                    <span>
                      <code>{s.id}</code> · {s.support_type}
                    </span>
                  </label>
                ))}
              </div>
            </div>

            <button
              type="button"
              className="btn-primary"
              disabled={busy}
              onClick={() => void handleRun()}
            >
              {busy ? "Optimiert…" : "Optimierung starten"}
            </button>

            {err && <div className="error-banner">{err}</div>}
          </div>

          <div className="opt-results legend-scroll">
            {!report ? (
              <div style={{ color: "var(--muted)", padding: "12px 4px" }}>
                Wähle links ein Optimierungsziel und klicke auf{" "}
                <strong>„Optimierung starten“</strong>. Stufe 1 erzeugt eine
                Heuristik-Startlösung (Stützweiten &amp; Bogen-Freizonen); Stufe 2
                prüft leichtere Trägerprofile sowie Halterungsvarianten via
                Simulated Annealing &amp; Greedy-Pruning.
              </div>
            ) : (
              <>
                <div className="opt-kpi-row">
                  <div className="opt-kpi-box">
                    <span>Halterungen</span>
                    <strong>
                      {report.baseline.total_supports} → {report.best.total_supports}
                    </strong>
                  </div>
                  <div className="opt-kpi-box">
                    <span>Max. η</span>
                    <strong className={report.best.overall_status === "FAIL" ? "txt-fail" : "txt-pass"}>
                      {(report.baseline.max_utilization * 100).toFixed(1)}% →{" "}
                      {(report.best.max_utilization * 100).toFixed(1)}%
                    </strong>
                  </div>
                  <div className="opt-kpi-box">
                    <span>Stahlmasse</span>
                    <strong>
                      {report.baseline.steel_mass_kg.toFixed(0)} →{" "}
                      {report.best.steel_mass_kg.toFixed(0)} kg
                    </strong>
                  </div>
                  <div className="opt-kpi-box">
                    <span>Max. Stutzen F</span>
                    <strong>
                      {report.baseline.nozzle_max_force_kn.toFixed(2)} →{" "}
                      {report.best.nozzle_max_force_kn.toFixed(2)} kN
                    </strong>
                  </div>
                </div>

                <div style={{ fontSize: 11, color: "var(--muted)" }}>
                  {report.evaluations} Varianten ausgewertet in {report.elapsed_s.toFixed(2)} s ·
                  Verifiziert durch <code>{report.best.verified_by}</code>
                </div>

                <div className="opt-variants">
                  {report.variants.map((v) => (
                    <div
                      key={v.rank}
                      className={`opt-variant-card ${selectedRank === v.rank ? "active" : ""}`}
                      onClick={() => setSelectedRank(v.rank)}
                    >
                      <div className="opt-variant-head">
                        <strong>
                          #{v.rank} {v.label}
                        </strong>
                        <span className={v.metrics.overall_status === "FAIL" ? "txt-fail" : "txt-pass"}>
                          {v.metrics.overall_status}
                        </span>
                      </div>
                      <div className="opt-variant-summary">{v.summary}</div>
                      {Object.keys(v.profile_changes).length > 0 && (
                        <div className="opt-variant-diffs">
                          Profile:{" "}
                          {Object.entries(v.profile_changes)
                            .slice(0, 4)
                            .map(([sid, ch]) => `${sid}: ${ch}`)
                            .join(" · ")}
                        </div>
                      )}
                    </div>
                  ))}
                </div>

                {report.span_table.length > 0 && (
                  <div className="legend-group">
                    <h3>Stützweiten (Beste Variante)</h3>
                    <table className="legend-table">
                      <thead>
                        <tr>
                          <th>Segment</th>
                          <th>Länge</th>
                          <th>Max. frei</th>
                          <th>Zulässig</th>
                          <th>Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {report.span_table.map((sp) => (
                          <tr key={sp.segment_id}>
                            <td>
                              <code>{sp.segment_id}</code>
                            </td>
                            <td>{sp.length_m.toFixed(2)} m</td>
                            <td>{sp.actual_max_span_m.toFixed(2)} m</td>
                            <td>{sp.allowable_span_m.toFixed(2)} m</td>
                            <td className={sp.ok ? "txt-pass" : "txt-fail"}>
                              {sp.ok ? "PASS" : "FAIL"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {report.notes.length > 0 && (
                  <ul className="opt-notes">
                    {report.notes.map((n, i) => (
                      <li key={i}>{n}</li>
                    ))}
                  </ul>
                )}

                <div className="modal-actions">
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={!activeVariant}
                    onClick={() => {
                      if (!activeVariant) return;
                      onApplyProject(activeVariant.project);
                      onClose();
                    }}
                  >
                    Variante #{activeVariant?.rank ?? 1} im 3D-Viewer übernehmen
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
