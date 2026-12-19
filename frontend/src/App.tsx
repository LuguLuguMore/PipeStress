import { useCallback, useEffect, useMemo, useState } from "react";
import {
  analyzeProject,
  fetchExamples,
  fetchHealth,
  fetchMaterials,
  fetchSections,
} from "./api";
import { PipeViewport3D, type RenderStyle, type ViewMode } from "./components/PipeViewport3D";
import type {
  AnalysisResponse,
  ExampleEntry,
  Material,
  PipeSection,
  PipingProject,
  ResultField,
} from "./types";

type ResultTab = "code" | "reactions" | "displacements" | "modal";

export default function App() {
  const [examples, setExamples] = useState<ExampleEntry[]>([]);
  const [sections, setSections] = useState<PipeSection[]>([]);
  const [materials, setMaterials] = useState<Material[]>([]);
  const [asterOnline, setAsterOnline] = useState<boolean>(false);

  const [selectedExampleId, setSelectedExampleId] = useState<string>("");
  const [project, setProject] = useState<PipingProject | null>(null);
  const [solver, setSolver] = useState<"linear" | "code_aster">("linear");
  const [analysis, setAnalysis] = useState<AnalysisResponse | null>(null);
  const [activeLoadCaseId, setActiveLoadCaseId] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [resultField, setResultField] = useState<ResultField>("von_mises");
  const [viewMode, setViewMode] = useState<ViewMode>("3d");
  const [renderStyle, setRenderStyle] = useState<RenderStyle>("3d");
  const [deformationScale, setDeformationScale] = useState<number>(25);
  const [showGhost, setShowGhost] = useState<boolean>(true);
  const [showSupports, setShowSupports] = useState<boolean>(true);
  const [showSoilSprings, setShowSoilSprings] = useState<boolean>(true);
  const [showReactions, setShowReactions] = useState<boolean>(true);
  const [showNodeLabels, setShowNodeLabels] = useState<boolean>(true);
  const [showSupportLabels, setShowSupportLabels] = useState<boolean>(true);
  const [showMaxCallout, setShowMaxCallout] = useState<boolean>(true);
  const [selectedElementId, setSelectedElementId] = useState<string | null>(null);
  const [selectedSupportId, setSelectedSupportId] = useState<string | null>(null);
  const [resultTab, setResultTab] = useState<ResultTab>("code");

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  const handleSelectElement = (id: string | null) => {
    setSelectedElementId(id);
    if (id !== null) setSelectedSupportId(null);
  };

  const handleSelectSupport = (id: string | null) => {
    setSelectedSupportId(id);
    if (id !== null) setSelectedElementId(null);
  };

  const [jsonOpen, setJsonOpen] = useState<boolean>(false);
  const [jsonDraft, setJsonDraft] = useState<string>("");

  const runAnalysis = useCallback(
    async (proj: PipingProject, targetSolver: "linear" | "code_aster") => {
      setLoading(true);
      setError(null);
      try {
        const res = await analyzeProject(proj, targetSolver);
        setAnalysis(res);
        setActiveLoadCaseId((prev) => {
          if (prev && res.results.load_case_results[prev]) return prev;
          const th = proj.load_cases.find((lc) => lc.kind === "thermal");
          return th?.id ?? Object.keys(res.results.load_case_results)[0] ?? "";
        });
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      } finally {
        setLoading(false);
      }
    },
    []
  );

  // Initial load from FastAPI backend
  useEffect(() => {
    Promise.all([fetchHealth(), fetchExamples(), fetchSections(), fetchMaterials()])
      .then(([health, exList, secList, matList]) => {
        setAsterOnline(health.aster_worker_reachable);
        setExamples(exList);
        setSections(secList);
        setMaterials(matList);
        if (exList.length > 0) {
          setSelectedExampleId(exList[0].id);
          const cloned = structuredClone(exList[0].project);
          setProject(cloned);
          void runAnalysis(cloned, "linear");
        }
      })
      .catch((err) => {
        setError(
          `Backend nicht erreichbar (http://localhost:8000): ${
            err instanceof Error ? err.message : String(err)
          }`
        );
      });
  }, [runAnalysis]);

  const handleSelectExample = (exId: string) => {
    const found = examples.find((e) => e.id === exId);
    if (!found) return;
    setSelectedExampleId(exId);
    setSelectedElementId(null);
    setSelectedSupportId(null);
    const cloned = structuredClone(found.project);
    setProject(cloned);
    setActiveLoadCaseId("");
    void runAnalysis(cloned, solver);
  };

  const currentSectionId = project?.segments[0]?.section_id ?? "";
  const currentMaterialId = project?.segments[0]?.material_id ?? "";
  const currentTemp =
    project?.load_cases.find((lc) => lc.kind === "thermal")?.operating_temperature_c ?? 20;
  const currentPressureBar =
    (project?.load_cases.find((lc) => lc.kind === "pressure")?.internal_pressure_pa ?? 0) / 1e5;
  const whLoadCase = project?.load_cases.find((lc) => lc.kind === "water_hammer") ?? null;
  const suLoadCase = project?.load_cases.find((lc) => lc.kind === "startup_shutdown") ?? null;

  const updateProjectQuickParam = (updater: (draft: PipingProject) => void) => {
    if (!project) return;
    const next = structuredClone(project);
    updater(next);
    setProject(next);
    if (solver === "linear") {
      void runAnalysis(next, "linear");
    }
  };

  const topElementChecks = useMemo(() => {
    if (!analysis) return [];
    return [...analysis.code_check.element_checks]
      .sort((a, b) => b.utilization - a.utilization)
      .slice(0, 12);
  }, [analysis]);

  const activeLcResult = useMemo(() => {
    if (!analysis) return null;
    return (
      analysis.results.load_case_results[activeLoadCaseId] ??
      Object.values(analysis.results.load_case_results)[0] ??
      null
    );
  }, [analysis, activeLoadCaseId]);

  const openJsonEditor = () => {
    if (!project) return;
    setJsonDraft(JSON.stringify(project, null, 2));
    setJsonOpen(true);
  };

  const applyJsonEditor = () => {
    try {
      const parsed = JSON.parse(jsonDraft) as PipingProject;
      setProject(parsed);
      setJsonOpen(false);
      void runAnalysis(parsed, solver);
    } catch (err) {
      setError(`Ungültiges JSON: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-dot" />
          <div>
            <h1>PipeStress Studio</h1>
            <div className="brand-sub">3D Rohrstatik · EN 13480-3 · EN 13941 · PE100 · EC8</div>
          </div>
        </div>

        <div className="topbar-controls">
          <select
            value={selectedExampleId}
            onChange={(e) => handleSelectExample(e.target.value)}
            aria-label="Beispielmodell"
          >
            {examples.map((ex) => (
              <option key={ex.id} value={ex.id}>
                {ex.name}
              </option>
            ))}
          </select>

          <select
            value={solver}
            onChange={(e) => {
              const nextSolver = e.target.value as "linear" | "code_aster";
              setSolver(nextSolver);
              if (project) void runAnalysis(project, nextSolver);
            }}
            aria-label="Solver"
          >
            <option value="linear">LinearBeamSolver (Python)</option>
            <option value="code_aster">code_aster 17.4 (Docker)</option>
          </select>

          <span className="solver-pill" title="code_aster Docker-Worker Status">
            <span className={`status-led ${asterOnline ? "online" : "offline"}`} />
            code_aster: {asterOnline ? "online" : "offline"}
          </span>

          <button
            type="button"
            onClick={() => setTheme((prev) => (prev === "light" ? "dark" : "light"))}
          >
            {theme === "light" ? "Dunkel" : "CAD Hell"}
          </button>

          <button type="button" onClick={openJsonEditor} disabled={!project}>
            JSON Modell
          </button>

          <button
            type="button"
            className="btn-primary"
            disabled={!project || loading}
            onClick={() => project && void runAnalysis(project, solver)}
          >
            {loading ? "Rechnet…" : "Berechnen"}
          </button>
        </div>
      </header>

      {error && <div className="error-banner">{error}</div>}

      <div className="main-grid">
        <aside className="sidebar">
          <div className="sidebar-section">
            <h2>Lastfall &amp; Darstellung</h2>
            <div className="field">
              <label htmlFor="lc-select">Aktiver Lastfall</label>
              <select
                id="lc-select"
                value={activeLoadCaseId}
                onChange={(e) => setActiveLoadCaseId(e.target.value)}
              >
                {project?.load_cases.map((lc) => (
                  <option key={lc.id} value={lc.id}>
                    {lc.name} ({lc.id})
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="field-select">Ergebnisfeld (Plot)</label>
              <select
                id="field-select"
                value={resultField}
                onChange={(e) => setResultField(e.target.value as ResultField)}
              >
                <option value="von_mises">von Mises Spannung σ_vM [MPa]</option>
                <option value="utilization">Normauslastung η [%]</option>
                <option value="displacement">Gesamtverschiebung |u| [mm]</option>
                <option value="bending">Biegemoment M_b [kNm]</option>
                <option value="axial">Normalkraft |N| [kN]</option>
                <option value="neutral">Geometrie (Neutral)</option>
              </select>
            </div>

            <div className="field">
              <label htmlFor="def-scale">
                <span>Verformungsüberhöhung</span>
                <span>{deformationScale}×</span>
              </label>
              <input
                id="def-scale"
                type="range"
                min={0}
                max={100}
                value={deformationScale}
                onChange={(e) => setDeformationScale(Number(e.target.value))}
              />
            </div>

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={showNodeLabels}
                onChange={(e) => setShowNodeLabels(e.target.checked)}
              />
              Knoten-Labels
            </label>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={showSupportLabels}
                onChange={(e) => setShowSupportLabels(e.target.checked)}
              />
              Lager-Labels
            </label>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={showMaxCallout}
                onChange={(e) => setShowMaxCallout(e.target.checked)}
              />
              Max-Wert Callout
            </label>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={showGhost}
                onChange={(e) => setShowGhost(e.target.checked)}
              />
              Unverformte Geometrie
            </label>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={showSupports}
                onChange={(e) => setShowSupports(e.target.checked)}
              />
              Lagersymbole (3D)
            </label>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={showSoilSprings}
                onChange={(e) => setShowSoilSprings(e.target.checked)}
              />
              Bodenfedern (Fernwärme)
            </label>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={showReactions}
                onChange={(e) => setShowReactions(e.target.checked)}
              />
              Lagerreaktions-Pfeile
            </label>
          </div>

          <div className="sidebar-section">
            <h2>Schnellparameter (Live)</h2>
            <div className="field">
              <label htmlFor="sec-select">Rohrdimension</label>
              <select
                id="sec-select"
                value={currentSectionId}
                onChange={(e) => {
                  const val = e.target.value;
                  updateProjectQuickParam((d) => {
                    d.segments.forEach((s) => {
                      s.section_id = val;
                    });
                  });
                }}
              >
                {sections.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.id} ({(s.outer_diameter_m * 1000).toFixed(1)}×
                    {(s.wall_thickness_m * 1000).toFixed(1)})
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="mat-select">Werkstoff</label>
              <select
                id="mat-select"
                value={currentMaterialId}
                onChange={(e) => {
                  const val = e.target.value;
                  updateProjectQuickParam((d) => {
                    d.segments.forEach((s) => {
                      s.material_id = val;
                    });
                  });
                }}
              >
                {materials.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.id} ({m.standard})
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="temp-input">Betriebstemperatur T_op [°C]</label>
              <input
                id="temp-input"
                type="number"
                step={5}
                value={currentTemp}
                onChange={(e) => {
                  const val = Number(e.target.value);
                  updateProjectQuickParam((d) => {
                    const th = d.load_cases.find((lc) => lc.kind === "thermal");
                    if (th) th.operating_temperature_c = val;
                  });
                }}
              />
            </div>

            <div className="field">
              <label htmlFor="press-input">Innendruck p_i [bar]</label>
              <input
                id="press-input"
                type="number"
                min={0}
                step={1}
                value={currentPressureBar}
                onChange={(e) => {
                  const val = Number(e.target.value) * 1e5;
                  updateProjectQuickParam((d) => {
                    const pr = d.load_cases.find((lc) => lc.kind === "pressure");
                    if (pr) pr.internal_pressure_pa = val;
                  });
                }}
              />
            </div>

            {whLoadCase && (
              <>
                <div className="field">
                  <label htmlFor="wh-dv-input">Druckstoß Δv [m/s]</label>
                  <input
                    id="wh-dv-input"
                    type="number"
                    min={0}
                    step={0.1}
                    value={whLoadCase.delta_velocity_mps ?? 1.5}
                    onChange={(e) => {
                      const val = Math.max(0, Number(e.target.value));
                      updateProjectQuickParam((d) => {
                        const wh = d.load_cases.find((lc) => lc.kind === "water_hammer");
                        if (wh) wh.delta_velocity_mps = val;
                      });
                    }}
                  />
                </div>
                <div className="field">
                  <label htmlFor="wh-daf-input">Druckstoß DAF [-]</label>
                  <input
                    id="wh-daf-input"
                    type="number"
                    min={1}
                    step={0.1}
                    value={whLoadCase.daf ?? 1.5}
                    onChange={(e) => {
                      const val = Math.max(1, Number(e.target.value));
                      updateProjectQuickParam((d) => {
                        const wh = d.load_cases.find((lc) => lc.kind === "water_hammer");
                        if (wh) wh.daf = val;
                      });
                    }}
                  />
                </div>
                <div className="field">
                  <label htmlFor="wh-dp-input">Druckstoß Δp_surge [bar] (optional)</label>
                  <input
                    id="wh-dp-input"
                    type="number"
                    min={0}
                    step={0.5}
                    placeholder="Joukowsky"
                    value={
                      whLoadCase.surge_pressure_pa != null
                        ? whLoadCase.surge_pressure_pa / 1e5
                        : ""
                    }
                    onChange={(e) => {
                      const raw = e.target.value.trim();
                      updateProjectQuickParam((d) => {
                        const wh = d.load_cases.find((lc) => lc.kind === "water_hammer");
                        if (wh) wh.surge_pressure_pa = raw === "" ? null : Math.max(0, Number(raw)) * 1e5;
                      });
                    }}
                  />
                </div>
              </>
            )}

            {suLoadCase && (
              <>
                <div className="field">
                  <label htmlFor="su-mode-select">An-/Abfahren Modus</label>
                  <select
                    id="su-mode-select"
                    value={suLoadCase.mode ?? "cycle"}
                    onChange={(e) => {
                      const val = e.target.value as "startup" | "shutdown" | "cycle";
                      updateProjectQuickParam((d) => {
                        const su = d.load_cases.find((lc) => lc.kind === "startup_shutdown");
                        if (su) su.mode = val;
                      });
                    }}
                  >
                    <option value="cycle">Zyklus (T_min → T_max)</option>
                    <option value="startup">Anfahren (T_min → T_max)</option>
                    <option value="shutdown">Abfahren (T_max → T_min)</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="su-cyc-input">Lastwechsel N [-]</label>
                  <input
                    id="su-cyc-input"
                    type="number"
                    min={1}
                    step={1000}
                    value={suLoadCase.n_cycles ?? 1000}
                    onChange={(e) => {
                      const val = Math.max(1, Math.round(Number(e.target.value)));
                      updateProjectQuickParam((d) => {
                        const su = d.load_cases.find((lc) => lc.kind === "startup_shutdown");
                        if (su) su.n_cycles = val;
                      });
                    }}
                  />
                </div>
                <div className="field">
                  <label htmlFor="su-dt1-input">Wandgradient ΔT1 [K]</label>
                  <input
                    id="su-dt1-input"
                    type="number"
                    min={0}
                    step={5}
                    value={suLoadCase.radial_temp_gradient_k ?? 0}
                    onChange={(e) => {
                      const val = Math.max(0, Number(e.target.value));
                      updateProjectQuickParam((d) => {
                        const su = d.load_cases.find((lc) => lc.kind === "startup_shutdown");
                        if (su) su.radial_temp_gradient_k = val;
                      });
                    }}
                  />
                </div>
              </>
            )}
          </div>

          {analysis && (
            <div className="sidebar-section">
              <h2>Modellinfo</h2>
              <div style={{ color: "var(--muted)", fontSize: "11px", lineHeight: 1.6 }}>
                Norm: <strong style={{ color: "var(--text)" }}>{project?.design_code}</strong>
                <br />
                Solver:{" "}
                <strong style={{ color: "var(--text)" }}>{analysis.results.solver_name}</strong>
                <br />
                Knoten / Elemente:{" "}
                <strong style={{ color: "var(--text)" }}>
                  {analysis.mesh.nodes.length} / {analysis.mesh.elements.length}
                </strong>
                <br />
                Max. Verschiebung:{" "}
                <strong style={{ color: "var(--text)" }}>
                  {activeLcResult ? (activeLcResult.max_displacement_m * 1000).toFixed(2) : "0.00"}{" "}
                  mm
                </strong>
              </div>
            </div>
          )}
        </aside>

        <PipeViewport3D
          analysis={analysis}
          loadCases={project?.load_cases ?? []}
          activeLoadCaseId={activeLoadCaseId}
          resultField={resultField}
          viewMode={viewMode}
          renderStyle={renderStyle}
          onChangeViewMode={setViewMode}
          onChangeRenderStyle={setRenderStyle}
          theme={theme}
          deformationScale={deformationScale}
          showGhost={showGhost}
          showSupports={showSupports}
          showSoilSprings={showSoilSprings}
          showReactions={showReactions}
          showNodeLabels={showNodeLabels}
          showSupportLabels={showSupportLabels}
          showMaxCallout={showMaxCallout}
          selectedElementId={selectedElementId}
          selectedSupportId={selectedSupportId}
          onSelectElement={handleSelectElement}
          onSelectSupport={handleSelectSupport}
        />

        <section className="results-panel">
          <div className="tabs-bar">
            <div className="tabs-left">
              <button
                type="button"
                className={`tab-btn ${resultTab === "code" ? "active" : ""}`}
                onClick={() => setResultTab("code")}
              >
                Normnachweis
              </button>
              <button
                type="button"
                className={`tab-btn ${resultTab === "reactions" ? "active" : ""}`}
                onClick={() => setResultTab("reactions")}
              >
                Lagerreaktionen
              </button>
              <button
                type="button"
                className={`tab-btn ${resultTab === "displacements" ? "active" : ""}`}
                onClick={() => setResultTab("displacements")}
              >
                Verschiebungen
              </button>
              <button
                type="button"
                className={`tab-btn ${resultTab === "modal" ? "active" : ""}`}
                onClick={() => setResultTab("modal")}
              >
                Modalanalyse ({analysis?.results.modal_results.length ?? 0})
              </button>
            </div>

            {analysis && (
              <div style={{ display: "flex", alignItems: "center" }}>
                {analysis.results.nonlinear_used && (
                  <span className="nl-badge">STAT_NON_LINE</span>
                )}
                <span
                  className={`status-badge ${
                    analysis.code_check.overall_status === "FAIL" ? "fail" : "pass"
                  }`}
                >
                  {analysis.code_check.overall_status} · max η ={" "}
                  {(analysis.code_check.max_utilization * 100).toFixed(1)} % (
                  {analysis.code_check.governing_check})
                </span>
              </div>
            )}
          </div>

          <div className="results-body">
            {!analysis && <div style={{ color: "var(--muted)" }}>Lade Modell…</div>}

            {analysis && resultTab === "code" && (
              <div className="code-summary-grid">
                <div>
                  {Object.entries(analysis.code_check.summary_by_category).map(([cat, eta]) => {
                    const pct = Math.min(eta * 100, 100);
                    const color =
                      eta > 1.0
                        ? "var(--fail)"
                        : eta >= 0.75
                        ? "var(--warn)"
                        : "var(--pass)";
                    return (
                      <div key={cat} className="cat-bar">
                        <div className="cat-bar-label">
                          <span>{cat}</span>
                          <span>{(eta * 100).toFixed(1)} %</span>
                        </div>
                        <div className="bar-track">
                          <div className="bar-fill" style={{ width: `${pct}%`, background: color }} />
                        </div>
                      </div>
                    );
                  })}
                  <ul className="note-list">
                    {analysis.code_check.notes.map((n, i) => (
                      <li key={i}>{n}</li>
                    ))}
                  </ul>
                </div>

                <div>
                  <table>
                    <thead>
                      <tr>
                        <th>Element</th>
                        <th>Nachweis</th>
                        <th>Formel</th>
                        <th>Wert</th>
                        <th>Zulässig</th>
                        <th>η</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {topElementChecks.map((c, idx) => (
                        <tr
                          key={`${c.element_id}_${c.check_name}_${idx}`}
                          style={{ cursor: "pointer" }}
                          className={selectedElementId === c.element_id ? "row-selected" : ""}
                          onClick={() => handleSelectElement(c.element_id)}
                        >
                          <td>{c.element_id}</td>
                          <td>{c.check_name}</td>
                          <td style={{ color: "var(--muted)" }}>{c.formula_ref}</td>
                          <td>
                            {c.check_name === "deflection"
                              ? `${(c.stress_pa * 1000).toFixed(2)} mm`
                              : `${(c.stress_pa / 1e6).toFixed(2)} MPa`}
                          </td>
                          <td>
                            {c.check_name === "deflection"
                              ? `${(c.allowable_pa * 1000).toFixed(2)} mm`
                              : `${(c.allowable_pa / 1e6).toFixed(2)} MPa`}
                          </td>
                          <td>{(c.utilization * 100).toFixed(1)} %</td>
                          <td className={c.status === "FAIL" ? "txt-fail" : "txt-pass"}>
                            {c.status}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {analysis && resultTab === "reactions" && (
              <table>
                <thead>
                  <tr>
                    <th>Lager</th>
                    <th>Knoten</th>
                    <th>Lastfall</th>
                    <th>Fx [kN]</th>
                    <th>Fy [kN]</th>
                    <th>Fz [kN]</th>
                    <th>Mx [kNm]</th>
                    <th>My [kNm]</th>
                    <th>Mz [kNm]</th>
                    <th>η</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {analysis.code_check.support_checks.map((sc) => (
                    <tr
                      key={sc.support_id}
                      style={{ cursor: "pointer" }}
                      className={selectedSupportId === sc.support_id ? "row-selected" : ""}
                      onClick={() => handleSelectSupport(sc.support_id)}
                    >
                      <td>{sc.support_id}</td>
                      <td>{sc.node_id}</td>
                      <td>{sc.load_case_id}</td>
                      <td>{(sc.fx_n / 1e3).toFixed(2)}</td>
                      <td>{(sc.fy_n / 1e3).toFixed(2)}</td>
                      <td>{(sc.fz_n / 1e3).toFixed(2)}</td>
                      <td>{(sc.mx_nm / 1e3).toFixed(2)}</td>
                      <td>{(sc.my_nm / 1e3).toFixed(2)}</td>
                      <td>{(sc.mz_nm / 1e3).toFixed(2)}</td>
                      <td>
                        {sc.allowable_force_n ? `${(sc.utilization * 100).toFixed(1)} %` : "—"}
                      </td>
                      <td className={sc.status === "FAIL" ? "txt-fail" : "txt-pass"}>
                        {sc.status}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}

            {analysis && resultTab === "displacements" && activeLcResult && (
              <table>
                <thead>
                  <tr>
                    <th>Knoten</th>
                    <th>ux [mm]</th>
                    <th>uy [mm]</th>
                    <th>uz [mm]</th>
                    <th>|u| [mm]</th>
                    <th>rx [mrad]</th>
                    <th>ry [mrad]</th>
                    <th>rz [mrad]</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(activeLcResult.displacements).map(([nid, d]) => {
                    const mag = Math.hypot(d.ux, d.uy, d.uz);
                    return (
                      <tr key={nid}>
                        <td>{nid}</td>
                        <td>{(d.ux * 1000).toFixed(2)}</td>
                        <td>{(d.uy * 1000).toFixed(2)}</td>
                        <td>{(d.uz * 1000).toFixed(2)}</td>
                        <td>{(mag * 1000).toFixed(2)}</td>
                        <td>{(d.rx * 1000).toFixed(2)}</td>
                        <td>{(d.ry * 1000).toFixed(2)}</td>
                        <td>{(d.rz * 1000).toFixed(2)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
            {analysis && resultTab === "modal" && (
              <>
                {analysis.results.modal_results.length === 0 ? (
                  <div style={{ color: "var(--muted)" }}>
                    Kein Antwortspektrum-Lastfall (<code>seismic_spectrum</code>) im aktiven
                    Modell vorhanden.
                  </div>
                ) : (
                  <table>
                    <thead>
                      <tr>
                        <th>Mode</th>
                        <th>Frequenz [Hz]</th>
                        <th>Periode [s]</th>
                        <th>Eff. Masse X [%]</th>
                        <th>Eff. Masse Y [%]</th>
                        <th>Eff. Masse Z [%]</th>
                      </tr>
                    </thead>
                    <tbody>
                      {analysis.results.modal_results.map((m) => (
                        <tr key={m.mode_number}>
                          <td>{m.mode_number}</td>
                          <td>{m.frequency_hz.toFixed(2)}</td>
                          <td>{m.period_s.toFixed(3)}</td>
                          <td>{m.mass_eff_x_pct.toFixed(1)} %</td>
                          <td>{m.mass_eff_y_pct.toFixed(1)} %</td>
                          <td>{m.mass_eff_z_pct.toFixed(1)} %</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </>
            )}
          </div>
        </section>
      </div>

      {jsonOpen && (
        <div className="modal-backdrop" onClick={() => setJsonOpen(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <strong>Kanonisches Rohrleitungsmodell (JSON, SI-Einheiten)</strong>
            <textarea value={jsonDraft} onChange={(e) => setJsonDraft(e.target.value)} />
            <div className="modal-actions">
              <button type="button" onClick={() => setJsonOpen(false)}>
                Abbrechen
              </button>
              <button type="button" className="btn-primary" onClick={applyJsonEditor}>
                Übernehmen &amp; Berechnen
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
