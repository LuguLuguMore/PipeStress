import { useMemo, useState } from "react";

type LegendTab = "glossary" | "theory";

interface LegendEntry {
  term: string;
  meaning: string;
  unit?: string;
}

interface LegendCategory {
  title: string;
  entries: LegendEntry[];
}

const LEGEND_CATEGORIES: LegendCategory[] = [
  {
    title: "Normen, Regelwerke & Fachbegriffe",
    entries: [
      { term: "EN 13480-3", meaning: "Metallische industrielle Rohrleitungen — Anlagenbau (Sustained, Occasional, Expansion, Combined)." },
      { term: "EN 13941", meaning: "Fernwärmerohre (KMR) — von-Mises-Nachweis Primary (G+P) und Operating (G+P+T)." },
      { term: "AGFW FW 401", meaning: "Verlegung und Statik erdverlegter KMR-Fernwärmeleitungen (Bodenreibung, Vorwärmung)." },
      { term: "EN 253", meaning: "Werkmäßig gedämmte Verbundmantelrohrsysteme (KMR_DN..._S1)." },
      { term: "KMR", meaning: "Kunststoffmantelrohr (Stahl-Mediumrohr + PUR-Dämmung + PE-Mantel)." },
      { term: "EN 12201", meaning: "Kunststoffrohre aus PE100 (Kalte Fernwärme / Anergie); Barlow-Umfangsspannung." },
      { term: "DVS 2210-1", meaning: "Thermoplastische Industrierohrleitungen; von-Mises-Nachweis für PE100." },
      { term: "DVGW W 303", meaning: "Druckstöße in Wasseranlagen; Zulässigkeitsgrenze 1,2 · f_allow für PE100 (hoop_surge)." },
      { term: "SDR", meaning: "Standard Dimension Ratio (Da / t): SDR 11 (dickwandig, PN 16) bzw. SDR 17 (PN 10)." },
      { term: "EN 1998-1 / EC8", meaning: "Eurocode 8 — Erdbeben-Antwortspektrum Typ 1 (§3.2.2.2) & nicht-tragende Bauteile (§4.3.5.2)." },
      { term: "SIA 261", meaning: "Schweizer Einwirkungsnorm (Ersatzlast-Erdbeben für Gebäudetechnik / TGA)." },
      { term: "EN 1991-1-3 / 1-4", meaning: "Eurocode 1 — Schneelasten (SnowLoadCase) bzw. Windlasten (WindLoadCase)." },
      { term: "EN 1993-6", meaning: "Kranbahnen — Durchbiegungsgrenze |uz| ≤ L/500 für I-/H-Träger (i_beam)." },
      { term: "EN 1992-4", meaning: "Verankerungen in Beton — Detailbemessung im Anschluss an die 4-Dübel-Vorabschätzung." },
      { term: "API 610 / ISO 5199", meaning: "Kreiselpumpen — zulässige Stutzenkräfte und -momente (allowable_moment_nm)." },
      { term: "TGA", meaning: "Technische Gebäudeausrüstung (HLKS / HVAC: Heizung, Kälte, Sanitär, Rohrtrassen)." },
      { term: "FEA / FEM", meaning: "Finite-Elemente-Analyse / -Methode (3D-Timoshenko-Balkenmodell)." },
      { term: "DOF", meaning: "Degree of Freedom (Freiheitsgrad): 6 je Knoten (UX, UY, UZ, RX, RY, RZ)." },
      { term: "SIF (i)", meaning: "Stress Intensification Factor — Spannungserhöhungsfaktor in Rohrbögen." },
      { term: "DAF", meaning: "Dynamic Amplification Factor — dynamischer Lastfaktor für Druckstöße." },
      { term: "SRSS / CQC", meaning: "Modale Überlagerungsregeln: Square Root of Sum of Squares / Complete Quadratic Combination." },
      { term: "NUREG/CR-1677 / SSLL101A", meaning: "Referenzbericht & code_aster-Validierung für den räumlichen 3D-Hovgaard-Benchmark." },
    ],
  },
  {
    title: "Formelzeichen, Ergebnisse & Einheiten",
    entries: [
      { term: "ux, uy, uz / |u|", meaning: "Knotenverschiebungen & resultierende Gesamtverschiebung", unit: "SI: m · UI: mm" },
      { term: "rx, ry, rz", meaning: "Knotenverdrehungen um globale Achsen", unit: "SI: rad · UI: mrad/°" },
      { term: "N", meaning: "Normalkraft entlang lokaler Stabachse ex (Zug/Druck)", unit: "SI: N · UI: kN" },
      { term: "Vy, Vz", meaning: "Querkräfte in lokalen Achsen ey, ez", unit: "SI: N · UI: kN" },
      { term: "T (Mx), My, Mz, Mb", meaning: "Torsionsmoment, Biegemomente & Mb = √(My² + Mz²)", unit: "SI: Nm · UI: kNm" },
      { term: "R_Rohr / F_Anker", meaning: "Reaktion auf Rohr (+R) vs. Last ins Bauwerk (F_Anker = −R_Rohr)", unit: "SI: N/Nm · UI: kN/kNm" },
      { term: "Vh / |F| / |M|", meaning: "Horizontale Scherkraft √(Fx²+Fy²), Kraft- & Momentenbetrag am Lager", unit: "kN / kNm" },
      { term: "N_Dübel,max / V_Dübel,max", meaning: "Max. Zug- bzw. Querkraft pro Dübel (4-Dübel-Ankerplatte, Lochabstand a)", unit: "kN (a in mm)" },
      { term: "σ_vM", meaning: "von-Mises-Vergleichsspannung", unit: "SI: Pa · UI: MPa" },
      { term: "σ_h / σ_lp", meaning: "Umfangsspannung (Barlow) / Druck-Längsspannung (geschlossene Enden)", unit: "SI: Pa · UI: MPa" },
      { term: "σ_shock / ΔT1", meaning: "Thermoschock-Spitzenspannung aus radialem Wandgradienten ΔT1", unit: "MPa / K" },
      { term: "η", meaning: "Auslastungsgrad σ/f_zul bzw. |F|/F_zul (PASS ≤ 100 %, FAIL > 100 %)", unit: "%" },
      { term: "Da (Do), di, t, rm", meaning: "Außen-, Innendurchmesser, Wanddicke, mittlerer Radius (Da − t)/2", unit: "SI: m · UI: mm" },
      { term: "A, Ai, Iy, Iz, J, Wy, Wz", meaning: "Flächen, lichter Querschnitt, Trägheits- & Widerstandsmomente", unit: "m², m⁴, m³" },
      { term: "κ (kappa)", meaning: "Timoshenko-Schubkorrekturfaktor (Cowper für Kreisring)", unit: "–" },
      { term: "E(T), G(T), ν, α(T)", meaning: "E-Modul, Schubmodul, Poissonzahl, Wärmeausdehnungskoeffizient", unit: "Pa, –, K⁻¹" },
      { term: "fc, fh, fa, f_cyc", meaning: "Zul. Kalt-, Warm-, Dehnungsspannung & zyklischer Faktor (EN 13480-3)", unit: "MPa / –" },
      { term: "R, h, k, i, B", meaning: "Bogenradius, Kenngröße, Flexibilitätsfaktor, SIF, Primärspannungsbeiwert", unit: "m / –" },
      { term: "T_ref, T_op, ΔT", meaning: "Montage-/Referenztemperatur, Betriebstemperatur, Differenz", unit: "°C / K" },
      { term: "p_i, Δp_surge, c, Δv", meaning: "Innendruck, Druckstoß-Überdruck, Wellen- & Geschwindigkeitsänderung", unit: "bar / m/s" },
      { term: "q_p, c_f, s_k, b_trib", meaning: "Wind-Staudruck, Kraftbeiwert, Schneelast, Lasteinzugsbreite", unit: "kN/m², –, m" },
      { term: "A_eff, k_ax, k_lat, k_ang", meaning: "Kompensator-Wirkfläche sowie Axial-, Lateral- & Winkelsteifigkeit", unit: "m², N/m, Nm/rad" },
      { term: "a_g, S, Se(T), Sa, q, q_a, ξ", meaning: "EC8-Bodenbeschleunigung, Bodenfaktor, Spektrum, Verhaltensbeiwert, Dämpfung", unit: "m/s², g, –, %" },
      { term: "μ, k_s", meaning: "Coulomb-Reibbeiwert, Boden-Bettungsmodul", unit: "– / Pa/m" },
      { term: "λ_cr, N_cr, χ, K_G", meaning: "Knick-Lastfaktor, Euler-Knickkraft, Abminderungsfaktor (EN 1993-1-1), geom. Steifigkeit", unit: "– / kN" },
    ],
  },
  {
    title: "Lastfälle & Kombinationen",
    entries: [
      { term: "LC_G (gravity)", meaning: "Eigengewicht (Rohr + Medium + Dämmung + Armaturen) → sustained / primary." },
      { term: "LC_P (pressure)", meaning: "Innendruck inkl. Kompensator-Pressure-Thrust → sustained / primary." },
      { term: "LC_T (thermal)", meaning: "Thermische Dehnung (T_ref → T_op) → expansion / operating." },
      { term: "LC_EQ (seismic_static)", meaning: "Statisches Ersatzlast-Erdbeben (EC8 §4.3.5 / SIA 261) → occasional." },
      { term: "LC_EQ_SPEC (seismic_spectrum)", meaning: "EC8 Typ-1 Antwortspektrum (CQC/SRSS); Werte mit ± als Einhüllende ohne Vorzeichen." },
      { term: "LC_WH (water_hammer)", meaning: "Druckstoß (Joukowsky oder explizites Δp_surge) → occasional + hoop_surge." },
      { term: "LC_SU / LC_SD / LC_CYC", meaning: "Anfahren, Abfahren oder voller Zyklus inkl. Lastwechsel N & ΔT1." },
      { term: "LC_W / LC_S (wind / snow)", meaning: "Windlast (EN 1991-1-4) bzw. Schneelast (EN 1991-1-3) auf horizontalen Abschnitten." },
      { term: "LC_HOIST (point_load)", meaning: "Punktlasten, z. B. 3-t-Kranbahn-Katzenlast → occasional + i_beam L/500." },
      { term: "COMB_*", meaning: "Lineare Lastkombinationen (u. a. maßgebend für Lager-/Stutzennachweise)." },
    ],
  },
  {
    title: "Lagertypen, Präfixe & DOF-Zustände",
    entries: [
      { term: "Anchor (FIX_*)", meaning: "Festpunkt / volle 6-DOF-Einspannung (Boden oder Wand)." },
      { term: "Deckenanker (ANC_*)", meaning: "Nach oben ausgerichteter Anker; Abwärtslast wirkt als Decken-Zug (fz < 0)." },
      { term: "Guide (GDE_*)", meaning: "Führungslager: quer zur Rohrachse (+ meist UZ) starr, axial frei." },
      { term: "Sliding (SLD_*)", meaning: "Gleitlager: UZ starr oder einseitig (-) mit optionalem Abheben & Reibung μ." },
      { term: "SpringHanger (SPR_*)", meaning: "Federhänger mit vertikaler Federsteifigkeit k [kN/m] (Decken-Zug)." },
      { term: "RodHanger (ROD_*)", meaning: "Pendel-/Stabhänger (vertikale Aufhängung)." },
      { term: "AxialStop (AXS_*)", meaning: "Axialanschlag / Längsfixpunkt (nur in Rohrachse starr)." },
      { term: "Pumpenstutzen (NOZ_*)", meaning: "Einspannung mit Kraft- & Momentengrenzen (API 610 / ISO 5199)." },
      { term: "starr / frei / k / einseitig / Spalt", meaning: "Fesselungsarten je DOF (UX, UY, UZ, RX, RY, RZ) im Lager-Editor." },
    ],
  },
  {
    title: "Profile, Werkstoffe & Medien",
    entries: [
      { term: "DN / PN", meaning: "Nennweite (Diamètre Nominal) / Nenndruckstufe [bar]." },
      { term: "KMR_DN..._S1", meaning: "Fernwärme-Verbundmantelrohr nach EN 253, Dämmserie 1." },
      { term: "PE100_SDR11_d... / PE100_SDR17_d...", meaning: "PE100-Rohr nach EN 12201 (d = Außendurchmesser in mm)." },
      { term: "HEB / IPE (i_beam)", meaning: "Warmgewalzte H-/I-Träger für Kranbahnen & Tragrahmen." },
      { term: "RACK_MT80 / MT41 (box)", meaning: "Rechteckige Montageschienen-Hohlprofile für TGA-Rohrtrassen." },
      { term: "P235GH / P265GH / 16Mo3", meaning: "Warmfeste Rohr-/Druckbehälterstähle (EN 10216-2)." },
      { term: "1.4301 / 1.4404 / Cu-DHP", meaning: "Austenitische Edelstähle (V2A/V4A) bzw. Kupfer für TGA." },
      { term: "S235JR_RACK / S355J2", meaning: "Baustähle für Trassen-Unterkonstruktionen und Kranbahnen." },
      { term: "PE100 vs. PE100_LONGTERM", meaning: "Kurzzeit-Elastizitätsmodul vs. 50-Jahre-Kriechmodul." },
      { term: "brine_glycol_25", meaning: "Anergie-Sole (Wasser/Glykol 25 %) für kalte Fernwärmenetze." },
    ],
  },
  {
    title: "code_aster Schlüsselbegriffe",
    entries: [
      { term: "POU_D_T", meaning: "3D-Timoshenko-Balkenelement (POUtre Droite de Timoshenko)." },
      { term: "MECA_STATIQUE / STAT_NON_LINE", meaning: "Linear- bzw. nichtlinear-statischer Löser (Kontakt, Reibung, Boden)." },
      { term: "CALC_MODES / NORM_MODE", meaning: "Eigenwertanalyse & Massennormierung der Eigenformen." },
      { term: "COMB_SISM_MODAL", meaning: "Modale Erdbeben-Spektralanalyse (EC8 Typ 1, CQC / SRSS)." },
      { term: "ELAS_FO / EVOL_THER / TEMP_DEF_ALPHA", meaning: "Temperaturabhängiges E(T)/α(T), geramptes T-Feld, Referenztemperatur." },
      { term: "FORCE_POUTRE / FORCE_NODALE", meaning: "Globale Streckenlast [N/m] (Wind/Schnee) bzw. Knotenlast [N]." },
      { term: "DIS_T / DIS_CHOC / DIS_ECRO_CINE", meaning: "Diskrete Feder-, Kontakt-/Reibungs- bzw. bilineare Bodenfeder." },
      { term: "AY / AZ (SECTION='GENERALE')", meaning: "Dimensionslose Schubkoeffizienten AY = AZ = A / As = 1 / κ." },
      { term: "MED / NORM_SEG2 / NORM_POINT1", meaning: "Austausch-Netzformat (MEDCoupling): Balken (SEG2) & Knoten (POINT1)." },
    ],
  },
];

interface LegendModalProps {
  open: boolean;
  onClose: () => void;
}

export function LegendModal({ open, onClose }: LegendModalProps) {
  const [tab, setTab] = useState<LegendTab>("glossary");
  const [query, setQuery] = useState<string>("");

  const filteredCategories = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return LEGEND_CATEGORIES;
    return LEGEND_CATEGORIES.map((cat) => ({
      title: cat.title,
      entries: cat.entries.filter(
        (e) =>
          e.term.toLowerCase().includes(q) ||
          e.meaning.toLowerCase().includes(q) ||
          (e.unit && e.unit.toLowerCase().includes(q))
      ),
    })).filter((cat) => cat.entries.length > 0);
  }, [query]);

  if (!open) return null;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card modal-card-lg" onClick={(e) => e.stopPropagation()}>
        <div className="legend-header">
          <strong>Legende, Abkürzungen &amp; Theoretischer Überbau</strong>
          <button type="button" onClick={onClose}>
            Schließen
          </button>
        </div>

        <div className="legend-tabs">
          <button
            type="button"
            className={tab === "glossary" ? "active" : ""}
            onClick={() => setTab("glossary")}
          >
            Abkürzungen &amp; Symbole
          </button>
          <button
            type="button"
            className={tab === "theory" ? "active" : ""}
            onClick={() => setTab("theory")}
          >
            Theorie &amp; Formeln
          </button>
        </div>

        {tab === "glossary" ? (
          <>
            <input
              type="text"
              className="legend-search"
              placeholder="Suchen (z. B. SIF, KMR, SDR, CQC, DIS_CHOC, ANC_*)…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <div className="legend-scroll">
              {filteredCategories.length === 0 ? (
                <div style={{ color: "var(--muted)", padding: "12px 0" }}>
                  Keine Treffer für „{query}“.
                </div>
              ) : (
                filteredCategories.map((cat) => (
                  <div key={cat.title} className="legend-group">
                    <h3>{cat.title}</h3>
                    <table className="legend-table">
                      <thead>
                        <tr>
                          <th style={{ width: "28%" }}>Kürzel / Symbol</th>
                          <th>Bedeutung</th>
                          <th style={{ width: "20%" }}>Einheit</th>
                        </tr>
                      </thead>
                      <tbody>
                        {cat.entries.map((entry) => (
                          <tr key={entry.term}>
                            <td>
                              <code>{entry.term}</code>
                            </td>
                            <td>{entry.meaning}</td>
                            <td className="legend-unit">{entry.unit ?? "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ))
              )}
            </div>
          </>
        ) : (
          <div className="legend-scroll legend-theory">
            <div className="legend-formula-box">
              <h3>1. 3D-Timoshenko-Balken &amp; Bogen-Flexibilität</h3>
              <p>
                6 DOF je Knoten <code>[u, v, w, rx, ry, rz]</code>. Schubparameter{" "}
                <code>Φy = 12·E·Iz / (κ·G·A·L²)</code> und{" "}
                <code>Φz = 12·E·Iy / (κ·G·A·L²)</code> mit Cowper-Schubkorrektur <code>κ</code>{" "}
                (in <code>code_aster</code>: <code>AY = AZ = 1 / κ</code>). Vertikale Elemente
                nutzen automatisch Referenzvektor <code>(1, 0, 0)</code> (Gimbal-Lock-frei).
              </p>
              <pre>{`h = t · R / r_m²
k = max(1.0, 1.65 / h)          (I_eff = I / k, Ovalisierung)
i = SIF = max(1.0, 0.9 / h^(2/3)),  B = max(1.0, 0.75 · i)`}</pre>
            </div>

            <div className="legend-formula-box">
              <h3>2. Vorzeichenkonvention &amp; 4-Dübel-Ankerplatte</h3>
              <p>
                Solver-Reaktionen <code>+R_Rohr</code> wirken auf das Rohr. Die übertragene Last
                ins Bauwerk lautet <code>F_Anker = −R_Rohr</code>. Bei Deckenankern (
                <code>ANC_*</code>, <code>SpringHanger</code>) erzeugt eine Abwärtslast (
                <code>fz &lt; 0</code>) <strong>Decken-Zug</strong>. Bei Antwortspektren werden
                rein positive Einhüllende mit <code>±</code> ausgewiesen.
              </p>
              <pre>{`N_Dübel,max = max(0, N_Zug / 4 + (|Mx| + |My|) / (2 · a))
V_Dübel,max = V_h / 4 + |Mz| / (2 · √2 · a)     [V_h = √(Fx² + Fy²)]`}</pre>
            </div>

            <div className="legend-formula-box">
              <h3>3. Druckstoß, Thermik, Wind, Schnee &amp; Kompensator</h3>
              <pre>{`Thermik (Sekante):  ε_th = α(T_op) · (T_op − T_ref),  F_th = E · A · ε_th
Thermoschock:       σ_shock = E · α · |ΔT1| / (2 · (1 − ν))
Druckstoß (Joukow.): Δp_surge = ρ · c · Δv,  F0 = DAF · Δp_surge · A_i
Wind (EN 1991-1-4): q_w = q_p · c_f · d_proj · sin(θ)
Schnee (EN 1991-1-3): q_s = s_k · b_trib · horiz_ratio
Kompensator:        F_PT = p_i · A_eff  (Pressure Thrust an Balgenden)
                    A_eq = k_ax·L / E(T_ref),  I_eq = k_ang·L / E(T_ref)`}</pre>
            </div>

            <div className="legend-formula-box">
              <h3>4. Normnachweise &amp; Dynamik (Überblick)</h3>
              <pre>{`EN 13480-3:  Sust. σ1 ≤ f_h | Occ. σ2 ≤ 1.2·f_h | Exp. σ3 ≤ f_cyc·(1.25·f_c + 0.25·f_h)
EN 13941:    σ_vM = √(σ_x² − σ_x·σ_h + σ_h² + 3·τ²)  |  Op. ≤ 2·f_cyc·f_h
PE100:       σ_h = p·(Da − t)/(2·t) ≤ f_allow  |  Druckstoß ≤ 1.2·f_allow
EC8 / TGA:   |uz| ≤ L/250 (Rohre),  |uz| ≤ L/500 (Kranbahn i_beam, EN 1993-6)
             i_beam biaxial: |My|/Wy + |Mz|/Wz
EC8 Dynamik: SRSS √(Σ R_m²)  |  CQC √(Σ Σ ρ_ij·R_i·R_j)  |  3D √(RX²+RY²+RZ²)`}</pre>
            </div>

            <div className="legend-formula-box">
              <h3>5. Modellgrenzen (1D-Balkenabstraktion)</h3>
              <p>
                Nicht direkt abgebildet — bei Bedarf separat nachweisen: lokale Stutzen-/Schalen-
                Ovalisierung (WRC 107/537), Flansche/Dichtungen (EN 1591), detaillierte
                Dübelbemessung (EN 1992-4), Beulen/Biegedrillknicken (EN 1993-1-1), volltransiente
                FSI-Druckstöße sowie Theorie II./III. Ordnung.
              </p>
              <p style={{ color: "var(--muted)", marginBottom: 0 }}>
                Vollständige Herleitung und Tabellen siehe <code>docs/THEORY_AND_LEGEND.md</code>{" "}
                sowie Benchmark-Referenzen in <code>docs/BENCHMARKS.md</code>.
              </p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
