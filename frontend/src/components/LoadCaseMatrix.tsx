import { useMemo, useState } from "react";
import type { AnalysisResponse, PipingProject } from "../types";
import { computeAnchorLoad } from "../utils/anchorForces";
import { compactBlockedDofs } from "../utils/supportPresets";

type MatrixMetric = "f_tot" | "fz" | "v_h" | "m_tot" | "n_bolt" | "util";

interface LoadCaseMatrixProps {
  analysis: AnalysisResponse;
  project: PipingProject;
  activeLoadCaseId: string;
  selectedSupportId: string | null;
  boltSpacingMm?: number;
  onSelectCell: (supportId: string, loadCaseId: string) => void;
}

const METRIC_OPTIONS: { id: MatrixMetric; label: string; unit: string }[] = [
  { id: "f_tot", label: "|F| [kN]", unit: "kN" },
  { id: "fz", label: "Fz [kN]", unit: "kN" },
  { id: "v_h", label: "V_h [kN]", unit: "kN" },
  { id: "m_tot", label: "|M| [kNm]", unit: "kNm" },
  { id: "n_bolt", label: "N_Dübel [kN]", unit: "kN" },
  { id: "util", label: "η [%]", unit: "%" },
];

export function LoadCaseMatrix({
  analysis,
  project,
  activeLoadCaseId,
  selectedSupportId,
  boltSpacingMm = 160,
  onSelectCell,
}: LoadCaseMatrixProps) {
  const [metric, setMetric] = useState<MatrixMetric>("f_tot");

  const matrixData = useMemo(() => {
    const lcList = project.load_cases;
    let globalMaxAbs = 0;

    const rows = analysis.mesh.supports.map((sup) => {
      const cells = lcList.map((lc) => {
        const isEnv = lc.kind === "seismic_spectrum";
        const reac = analysis.results.load_case_results[lc.id]?.support_reactions[sup.support_id];
        if (!reac) {
          return {
            lcId: lc.id,
            isEnv,
            hasData: false,
            value: 0,
            absVal: 0,
            utilRatio: null as number | null,
            fTotKn: 0,
          };
        }
        const anc = computeAnchorLoad(
          reac,
          sup.support_type,
          boltSpacingMm,
          isEnv,
          sup.support_id
        );
        let utilRatio: number | null = null;
        if (sup.allowable_force_n) {
          const [ax, ay, az] = sup.allowable_force_n;
          const ux = ax > 0 ? Math.abs(reac.fx) / ax : 0;
          const uy = ay > 0 ? Math.abs(reac.fy) / ay : 0;
          const uz = az > 0 ? Math.abs(reac.fz) / az : 0;
          utilRatio = Math.max(ux, uy, uz);
        }

        let value = 0;
        if (metric === "f_tot") value = anc.fTotalN / 1e3;
        else if (metric === "fz") value = anc.fz / 1e3;
        else if (metric === "v_h") value = anc.vHorizN / 1e3;
        else if (metric === "m_tot") value = anc.mTotalNm / 1e3;
        else if (metric === "n_bolt") value = anc.boltTensionMaxN / 1e3;
        else if (metric === "util") value = utilRatio !== null ? utilRatio * 100 : 0;

        const absVal = Math.abs(value);
        if (metric !== "util" || utilRatio !== null) {
          globalMaxAbs = Math.max(globalMaxAbs, absVal);
        }

        return {
          lcId: lc.id,
          isEnv,
          hasData: true,
          value,
          absVal,
          utilRatio,
          fTotKn: anc.fTotalN / 1e3,
        };
      });

      let govLcId = "";
      let govAbs = -1;
      for (const c of cells) {
        if (c.hasData && c.absVal > govAbs) {
          govAbs = c.absVal;
          govLcId = c.lcId;
        }
      }
      const envCell = cells.find((c) => c.lcId === govLcId);

      return {
        sup,
        blocked: compactBlockedDofs(sup.restraints),
        cells,
        govLcId,
        envVal: envCell?.value ?? 0,
        envHasData: envCell?.hasData ?? false,
        envIsEnv: envCell?.isEnv ?? false,
      };
    });

    const footerSums = lcList.map((lc) => {
      let sumAnchor = 0;
      for (const row of rows) {
        const c = row.cells.find((x) => x.lcId === lc.id);
        if (c?.hasData) sumAnchor += c.fTotKn;
      }
      const extVec = analysis.applied_loads?.[lc.id]?.total_applied_force_n;
      const sumExt = extVec ? Math.hypot(extVec[0], extVec[1], extVec[2]) / 1e3 : 0;
      return { lcId: lc.id, sumAnchor, sumExt };
    });

    return { lcList, rows, footerSums, globalMaxAbs };
  }, [analysis, project.load_cases, metric, boltSpacingMm]);

  const cellHeatClass = (absVal: number, utilRatio: number | null): string => {
    if (metric === "util") {
      if (utilRatio === null) return "";
      if (utilRatio > 1.0) return "matrix-heat-fail";
      if (utilRatio >= 0.75) return "matrix-heat-high";
      if (utilRatio >= 0.35) return "matrix-heat-med";
      return "matrix-heat-low";
    }
    if (utilRatio !== null && utilRatio > 1.0) return "matrix-heat-fail";
    const max = Math.max(matrixData.globalMaxAbs, 1e-6);
    const ratio = absVal / max;
    if (ratio >= 0.75) return "matrix-heat-high";
    if (ratio >= 0.35) return "matrix-heat-med";
    if (ratio >= 0.05) return "matrix-heat-low";
    return "";
  };

  const formatCellVal = (val: number, isEnv: boolean, hasData: boolean, utilRatio: number | null) => {
    if (!hasData) return "—";
    if (metric === "util") return utilRatio !== null ? `${val.toFixed(1)} %` : "—";
    const pm = isEnv ? "±" : "";
    return `${pm}${val.toFixed(2)}`;
  };

  return (
    <div>
      <div className="tab-controls">
        <div className="segmented-group" role="group" aria-label="Matrix-Kennwert">
          {METRIC_OPTIONS.map((opt) => (
            <button
              key={opt.id}
              type="button"
              className={`seg-btn ${metric === opt.id ? "active" : ""}`}
              onClick={() => setMetric(opt.id)}
            >
              {opt.label}
            </button>
          ))}
        </div>
        <span style={{ fontSize: 11, color: "var(--muted)" }}>
          Ankerlast Rohr → Bauwerk (−R) · ★ = maßgebender Lastfall · Klick wählt Lager &amp; LF
        </span>
      </div>

      <table className="matrix-table">
        <thead>
          <tr>
            <th>Lager (Typ / Randbedingungen)</th>
            {matrixData.lcList.map((lc) => (
              <th
                key={lc.id}
                title={`${lc.name} (${lc.kind})`}
                className={lc.id === activeLoadCaseId ? "matrix-col-active" : ""}
              >
                {lc.id}
              </th>
            ))}
            <th>Hüllkurve (Max)</th>
          </tr>
        </thead>
        <tbody>
          {matrixData.rows.map((row) => (
            <tr
              key={row.sup.support_id}
              className={selectedSupportId === row.sup.support_id ? "row-selected" : ""}
            >
              <td className="matrix-sup-col">
                <strong>{row.sup.support_id}</strong>{" "}
                <span className="matrix-sup-meta">
                  {row.sup.support_type} · {row.blocked}
                </span>
              </td>
              {row.cells.map((cell) => {
                const isGov = cell.hasData && cell.lcId === row.govLcId && cell.absVal > 1e-3;
                const isActive =
                  cell.lcId === activeLoadCaseId && selectedSupportId === row.sup.support_id;
                return (
                  <td
                    key={cell.lcId}
                    className={`matrix-cell ${cellHeatClass(cell.absVal, cell.utilRatio)} ${
                      isGov ? "matrix-gov" : ""
                    } ${cell.lcId === activeLoadCaseId ? "matrix-col-active" : ""} ${
                      isActive ? "matrix-cell-active" : ""
                    }`}
                    title={`${row.sup.support_id} @ ${cell.lcId} — Klick zur Auswahl`}
                    onClick={() => onSelectCell(row.sup.support_id, cell.lcId)}
                  >
                    {formatCellVal(cell.value, cell.isEnv, cell.hasData, cell.utilRatio)}
                    {isGov ? " ★" : ""}
                  </td>
                );
              })}
              <td className="matrix-env-col">
                {row.envHasData
                  ? `${row.envIsEnv ? "±" : ""}${row.envVal.toFixed(metric === "util" ? 1 : 2)}${
                      metric === "util" ? " %" : ""
                    }`
                  : "—"}
              </td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="matrix-foot-row">
            <td>Σ |F_Anker| [kN]</td>
            {matrixData.footerSums.map((s) => (
              <td key={`anc_${s.lcId}`}>{s.sumAnchor.toFixed(2)}</td>
            ))}
            <td>—</td>
          </tr>
          <tr className="matrix-foot-row">
            <td>Σ |F_ext| [kN]</td>
            {matrixData.footerSums.map((s) => (
              <td key={`ext_${s.lcId}`}>{s.sumExt.toFixed(2)}</td>
            ))}
            <td>—</td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}
