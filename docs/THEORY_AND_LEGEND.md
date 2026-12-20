# Legende, Abkürzungsverzeichnis & Theoretischer Überbau

Dieses Handbuch dokumentiert sämtliche Abkürzungen, Formelzeichen, Namenskonventionen sowie die mathematisch-mechanischen Grundlagen von **PipeStress Studio**. Alle Gleichungen entsprechen 1:1 der Implementierung in `LinearBeamSolver`, `CodeAsterSolver` (`code_aster 17.4`) und der Normnachweis-Engine (`pipestress.codes`).

> **Einheiten-Konvention:** Der gesamte Rechenkern (Modell, Netz, Solver, Normen) rechnet strikt in **SI-Basiseinheiten** (`m`, `N`, `Pa`, `kg`, `s`, `rad`, `°C` bzw. `K` für $\Delta T$). Ingenieureinheiten (`mm`, `MPa`, `kN`, `kNm`, `bar`) werden ausschließlich an der UI- und Berichtsschicht angezeigt.

---

## Teil A — Legende & Abkürzungsverzeichnis

### A.1 Normen, Regelwerke & Fachbegriffe

| Kürzel | Bedeutung | Einsatz in PipeStress |
| :--- | :--- | :--- |
| **EN 13480-3** | Metallische industrielle Rohrleitungen — Konstruktion und Berechnung | Hauptnachweis Anlagenbau (`sustained`, `occasional`, `expansion`, `combined`) |
| **EN 13941** | Fernwärmerohre — Auslegung und Installation | Erdverlegte und oberirdische KMR-Leitungen (von Mises `primary` & `operating`) |
| **AGFW FW 401** | Arbeitsblatt Fernwärme — Verlegung und Statik erdverlegter KMR-Systeme | Hintergrundregelwerk für Bodenreibung, Vorwärmung und Dehnpolster |
| **EN 253** | Werkmäßig gedämmte Verbundmantelrohrsysteme für Fernwärme | Geometrie-Seeds `KMR_DN..._S1` (Mediumrohr + PUR + PE-Mantel) |
| **KMR** | Kunststoffmantelrohr | Vorisolierte Fernwärmeleitung (Stahl / PUR / PE-HD) |
| **EN 12201** | Kunststoff-Rohrleitungssysteme aus Polyethylen (PE) für Wasser | Barlow-Umfangsspannung & Klassen für PE100-Leitungen (Kalte Fernwärme / Anergie) |
| **DVS 2210-1** | Industrierohrleitungen aus thermoplastischen Kunststoffen | von-Mises-Betriebsnachweis (`operating_pe100`) für PE100 |
| **DVGW W 303** | Dynamische Druckänderungen in Wasserversorgungsanlagen | Zulässigkeitsgrenze `1.2 · f_allow` beim Druckstoß (`hoop_surge`) |
| **SDR** | Standard Dimension Ratio ($D_a / t$) | Wanddickenklasse bei PE-Rohren: `SDR 11` (dickwandig, PN 16) / `SDR 17` (PN 10) |
| **EN 1998-1 / EC8** | Eurocode 8 — Auslegung von Bauwerken gegen Erdbeben | Antwortspektrum Typ 1 (§3.2.2.2) & nicht-tragende Bauteile (§4.3.5.2) |
| **SIA 261** | Schweizer Norm — Einwirkungen auf Tragwerke | Equivalent-Static-Erdbebenansatz für Gebäudetechnik / TGA |
| **EN 1991-1-3** | Eurocode 1 — Schneelasten | Streckenlast `SnowLoadCase` auf horizontalen Dachtrassen |
| **EN 1991-1-4** | Eurocode 1 — Windlasten | Streckenlast `WindLoadCase` auf exponierten Rohrleitungen / Gestellen |
| **EN 1993-6** | Eurocode 3 — Kranbahnen | Durchbiegungsbegrenzung $|u_z| \le L/500$ bei `i_beam`-Kranbahnträgern |
| **EN 1992-4** | Eurocode 2 — Bemessung der Verankerung von Befestigungen in Beton | Regelwerk für die nachgelagerte Detailbemessung der 4-Dübel-Ankerplatte |
| **API 610 / ISO 5199** | Kreiselpumpen für die Prozess- / Chemieindustrie | Zulässige Stutzenkräfte und -momente (`allowable_force_n`, `allowable_moment_nm`) |
| **TGA** | Technische Gebäudeausrüstung (HLKS / HVAC) | Heizungs-, Kälte-, Lüftungs- und Sanitärleitungen inkl. Decken-Rohrtrassen |
| **FEA / FEM** | Finite-Elemente-Analyse / -Methode | Numerische Lösung der 3D-Balkengleichungen |
| **DOF** | Degree of Freedom (Freiheitsgrad) | 6 DOF je Knoten: 3 Translationen (`UX`, `UY`, `UZ`) + 3 Rotationen (`RX`, `RY`, `RZ`) |
| **SIF ($i$)** | Stress Intensification Factor (Spannungserhöhungsfaktor) | Erhöht Biegespannungen in Rohrbögen infolge lokaler Ovalisierung |
| **DAF** | Dynamic Amplification Factor (Dynamischer Lastfaktor) | Multipliziert die statische Druckstoßkraft zur Abbildung dynamischer Überhöhung |
| **SRSS** | Square Root of the Sum of Squares | Modale & räumliche Richtungsüberlagerung bei gut getrennten Eigenfrequenzen |
| **CQC** | Complete Quadratic Combination (Der Kiureghian) | Modale Überlagerung unter Berücksichtigung der Korrelation eng benachbarter Moden |
| **NUREG/CR-1677 / SSLL101A** | USNRC-Bericht / offizielle `code_aster`-Validierung | Räumlicher 3D-Hovgaard-Benchmark zur Verifikation der Biege-/Torsionskopplung |

---

### A.2 Formelzeichen, Ergebnisgrößen & Einheiten

| Symbol | Bezeichnung | SI-Intern | UI / Bericht |
| :--- | :--- | :--- | :--- |
| $u_x, u_y, u_z$ | Knotendurchbiegungen / -verschiebungen in globalen Achsen | `m` | `mm` |
| $\|u\|$ | Resultierende Gesamtverschiebung $\sqrt{u_x^2 + u_y^2 + u_z^2}$ | `m` | `mm` |
| $r_x, r_y, r_z$ | Knotenverdrehungen um globale Achsen | `rad` | `mrad` / `°` |
| $N$ | Normalkraft (Zug/Druck entlang lokaler Achse $e_x$) | `N` | `kN` |
| $V_y, V_z$ | Querkräfte in lokalen Achsen $e_y, e_z$ | `N` | `kN` |
| $T$ (bzw. $M_x$) | Torsionsmoment um lokale Balkenachse $e_x$ | `Nm` | `kNm` |
| $M_y, M_z$ | Biegemomente um lokale Achsen $e_y, e_z$ | `Nm` | `kNm` |
| $M_b$ | Resultierendes Biegemoment $\sqrt{M_y^2 + M_z^2}$ | `Nm` | `kNm` |
| $\mathbf{R}_{\text{Rohr}}$ | Solver-Reaktionskraft/-moment **auf das Rohr** | `N`, `Nm` | `kN`, `kNm` |
| $\mathbf{F}_{\text{Anker}}$ | Resultierende Last **ins Bauwerk** ($\mathbf{F}_{\text{Anker}} = -\mathbf{R}_{\text{Rohr}}$) | `N`, `Nm` | `kN`, `kNm` |
| $V_h$ | Horizontale Scherkraft am Lager $\sqrt{F_x^2 + F_y^2}$ | `N` | `kN` |
| $\|F\|, \|M\|$ | Betrag der resultierenden Ankerkraft bzw. des Ankermoments | `N`, `Nm` | `kN`, `kNm` |
| $N_{\text{Dübel,max}}$ | Maximale Zugkraft pro Dübel (4-Dübel-Abschätzung) | `N` | `kN` |
| $V_{\text{Dübel,max}}$ | Maximale Querkraft pro Dübel (4-Dübel-Abschätzung) | `N` | `kN` |
| $a$ | Dübel-Lochabstand einer quadratischen 4-Dübel-Ankerplatte | `m` | `mm` |
| $\sigma_{\text{vM}}$ | von-Mises-Vergleichsspannung | `Pa` | `MPa` |
| $\sigma_h$ | Umfangsspannung (Barlow-Formel) | `Pa` | `MPa` |
| $\sigma_{lp}$ | Längsspannung infolge Innendruck (geschlossene Enden) | `Pa` | `MPa` |
| $\sigma_b, \tau$ | Biege-Normalspannung, Torsions-Schubspannung | `Pa` | `MPa` |
| $\sigma_{\text{shock}}$ | Spitzen-Biegespannung aus linearem Wandtemperaturgradienten $\Delta T_1$ | `Pa` | `MPa` |
| $\eta$ | Auslastungsgrad ($\sigma / f_{\text{zul}}$ bzw. $\|F\| / F_{\text{zul}}$); `PASS` $\le 100\,\%$, `FAIL` $> 100\,\%$ | `–` | `%` |
| $D_a$ ($D_o$), $d_i$ | Außen- bzw. Innendurchmesser | `m` | `mm` |
| $t, r_m$ | Wanddicke bzw. mittlerer Radius $(D_a - t)/2$ | `m` | `mm` |
| $A, A_i$ | Material-Querschnittsfläche bzw. lichter Strömungsquerschnitt | `m²` | `cm²` / `mm²` |
| $I_y, I_z, J$ | Flächenträgheitsmomente (stark/schwach) & Torsionsträgheitsmoment | `m⁴` | `cm⁴` |
| $W_y, W_z$ | Elastische Widerstandsmomente | `m³` | `cm³` |
| $\kappa$ | Timoshenko-Schubkorrekturfaktor (Cowper für Kreisring) | `–` | `–` |
| $E(T), G(T)$ | Temperaturabhängiger Elastizitäts- bzw. Schubmodul | `Pa` | `GPa` / `MPa` |
| $\nu$ | Querkontraktionszahl (Poissonzahl) | `–` | `–` |
| $\alpha(T)$ | Sekanten-Wärmeausdehnungskoeffizient | `K⁻¹` | `10⁻⁶ K⁻¹` |
| $R_{p0.2}$ | 0,2 %-Dehngrenze | `Pa` | `MPa` |
| $f_c, f_h, f_a$ | Zulässige Kalt- (`T_ref`), Warm- (`T_op`) bzw. Dehnungsspannung | `Pa` | `MPa` |
| $f_{\text{cyc}}$ | Zyklischer Abminderungsfaktor nach EN 13480-3 Tab. 12.1.3-1 | `–` | `–` |
| $\rho_{\text{eff}}$ | Effektive Dichte inkl. Medium, Dämmung und Armaturenmassen | `kg/m³` | `kg/m³` |
| $R, h, k, i, B$ | Bogenradius, Bogenkenngröße, Flexibilitätsfaktor, SIF, Primärspannungsbeiwert | `m`, `–` | `mm`, `–` |
| $T_{\text{ref}}, T_{\text{op}}, \Delta T$ | Montage-/Referenztemperatur, Betriebstemperatur, Differenz | `°C`, `K` | `°C`, `K` |
| $\Delta T_1$ | Linearer radialer Wandtemperaturgradient (Thermoschock) | `K` | `K` |
| $p_i, \Delta p_{\text{surge}}$ | Innendruck bzw. Druckstoß-Druckerhöhung | `Pa` | `bar` |
| $c, \Delta v$ | Druckwellen-Schallgeschwindigkeit bzw. Geschwindigkeitsänderung | `m/s` | `m/s` |
| $q_p, c_f, d_{\text{proj}}$ | Böengeschwindigkeitsdruck, Kraftbeiwert, projizierte Breite/Höhe | `Pa`, `–`, `m` | `kN/m²`, `–`, `mm` |
| $s_k, b_{\text{trib}}$ | Charakteristische Schneelast, Lasteinzugsbreite | `Pa`, `m` | `kN/m²`, `m` |
| $A_{\text{eff}}, k_{\text{ax}}, k_{\text{lat}}, k_{\text{ang}}$ | Wirksame Balgfläche, Axial-/Lateral-/Winkelsteifigkeit (Kompensator) | `m²`, `N/m`, `Nm/rad` | `cm²`, `kN/mm`, `kNm/°` |
| $a_g, S, S_e(T), S_a$ | Bodenbeschleunigung, Bodenfaktor, Spektralbeschleunigung, Bauteilbeiwert | `m/s²`, `–` | `m/s²`, `g` |
| $q, q_a, \gamma_a, \xi$ | Verhaltensbeiwert, Bedeutungsbeiwert, Lehrsches Dämpfungsmaß | `–` | `–` (`%` für $\xi$) |
| $\mu, k_s$ | Coulomb-Reibungsbeiwert, Boden-Bettungsmodul | `–`, `Pa/m` | `–`, `MN/m³` |
| $\lambda_{\text{cr}}, N_{\text{cr}}, \bar{\lambda}, \chi, \mathbf{K}_G$ | Knick-Lastfaktor, kritische Euler-Knickkraft, Schlankheitsgrad, Abminderungsfaktor (EN 1993-1-1), geometrische Steifigkeitsmatrix | `–`, `N`, `–`, `–`, `N/m` | `–`, `kN`, `–`, `–`, `–` |

---

### A.3 Querschnitte, Profile & Werkstoff-IDs

| Kategorie | Kürzel / ID | Bedeutung |
| :--- | :--- | :--- |
| **Rohrklassen** | `DN` / `PN` | Nennweite (Diamètre Nominal) / Nenndruckstufe (Pression Nominale in `bar`) |
| **EN 10220 / 1057 / 10312** | `DN25`–`DN400` | Nahtlose/geschweißte Stahl-, Kupfer- und Edelstahlrohre |
| **Fernwärme KMR** | `KMR_DN..._S1` | Kunststoffmantelrohr nach EN 253, Dämmserie 1 (inkl. `casing_outer_diameter_m`) |
| **Anergie / PE100** | `PE100_SDR11_d...` / `PE100_SDR17_d...` | Polyethylen-Rohre nach EN 12201 (`d` = Außendurchmesser in `mm`) |
| **Stahlbau-Profile** | `HEB_160..240`, `IPE_200..240` | Warmgewalzte H-/I-Träger (`profile_shape = "i_beam"`, z. B. Kranbahn 3 t) |
| **Montageschienen** | `RACK_MT80`, `RACK_MT41` | Rechteckige Hohlprofile (`profile_shape = "box"`) für TGA-Rohrtrassen |
| **Stähle & NE-Metalle** | `P235GH`, `P265GH`, `16Mo3` | Warmfeste Druckbehälter-/Rohrstähle (EN 10216-2) |
| | `1.4301`, `1.4404` | Austenitische Edelstähle (V2A / V4A) |
| | `Cu-DHP` | Phosphordesoxidiertes Kupfer (Sanitär/Heizung) |
| | `S235JR_RACK`, `S355J2` | Baustähle für TGA-Unterkonstruktionen und Kranbahnträger |
| **Kunststoffe** | `PE100` vs. `PE100_LONGTERM` | Kurzzeit-Elastizitätsmodul vs. **50-Jahre-Kriechmodul** (EN 12201) |
| **Medien** | `brine_glycol_25` | Anergie-Sole (Wasser/Glykol 25 %) für kalte Fernwärmenetze |

---

### A.4 Lastfall-Typen & Namenskonventionen

| ID-Muster / Kind | Lastfall-Typ | Einordnung im Normnachweis |
| :--- | :--- | :--- |
| `LC_G` (`gravity`) | Eigengewicht (Rohr, Medium, Dämmung, Armaturen) | `sustained` / `primary` |
| `LC_P` (`pressure`) | Innendruck (inkl. Kompensator-*Pressure Thrust*) | `sustained` / `primary` |
| `LC_T` (`thermal`) | Thermische Ausdehnung ($T_{\text{ref}} \to T_{\text{op}}$) | `expansion` / `operating` |
| `LC_EQ` (`seismic_static`) | Statisches Ersatzlast-Erdbeben (EC8 §4.3.5 / SIA 261) | `occasional` / `seismic_occasional` |
| `LC_EQ_SPEC` (`seismic_spectrum`) | EC8 Typ-1 Antwortspektrum (CQC/SRSS) — Ergebnisse als `±`-Einhüllende | `occasional` / `seismic_occasional` |
| `LC_WH` (`water_hammer`) | Druckstoß (Joukowsky oder explizites $\Delta p_{\text{surge}}$) | `occasional` + `hoop_surge` |
| `LC_SU` / `LC_SD` / `LC_CYC` (`startup_shutdown`) | Anfahren, Abfahren oder voller Zyklus inkl. $N$ & $\Delta T_1$ | `expansion` / `operating` |
| `LC_W` (`wind`) | Windlast (EN 1991-1-4) | `occasional` |
| `LC_S` (`snow`) | Schneelast (EN 1991-1-3) | `occasional` (+ Durchbiegung `i_beam`) |
| `LC_HOIST` (`point_load`) | Punktlasten (z. B. 3-t-Kranbahn-Katzenlast) | `occasional` (+ Durchbiegung `i_beam`) |
| `COMB_*` | Lineare Lastkombinationen | Ausgewertet für Lager-/Stutzennachweise |

> **Hinweis zu `±` bei Antwortspektren:** Die modale Überlagerung (SRSS/CQC) liefert rein positive Beträge (Einhüllende ohne physikalisches Vorzeichen). Daher werden Lagerreaktionen und Ankerkräfte im Spektrum-Lastfall mit **`±`** ausgewiesen; in der 4-Dübel-Abschätzung wird konservativ der volle Betrag $|F_z|$ als Zug angesetzt.

---

### A.5 Lagertypen, Präfixe & Freiheitsgrade (`DOF`)

| Lagertyp / Präfix | Typische Fesselung | Bedeutung |
| :--- | :--- | :--- |
| `Anchor` (`FIX_*`) | `UX, UY, UZ, RX, RY, RZ = starr` | Volle Einspannung (Boden-/Wand-Festpunkt) |
| **Deckenanker** (`ANC_*`) | `UX, UY, UZ, RX, RY, RZ = starr` | Nach oben ausgerichteter Anker; Abwärtslast erzeugt **Decken-Zug** (`fz < 0 → tension`) |
| `Guide` (`GDE_*`) | Quer zur Rohrachse + meist `UZ` starr | Führungslager (axiale Dehnung frei) |
| `Sliding` (`SLD_*`) | `UZ` starr oder `einseitig (-)` + $\mu$ | Gleitlager mit optionalem Abheben und Coulomb-Reibung |
| `SpringHanger` (`SPR_*`) | `UZ` als Feder `k [kN/m]` | Federhänger (erlaubt vertikale Wärmedehnung, `Decken-Zug`) |
| `RodHanger` (`ROD_*`) | `UZ` starr (oder einseitig) | Pendel-/Stabhänger |
| `AxialStop` (`AXS_*`) | Nur in Rohrachse starr | Axialanschlag / Längsfixpunkt |
| **Pumpenstutzen** (`NOZ_*`) | Wie `Anchor`, plus Momentengrenzen | Stutzenkontrolle nach API 610 / ISO 5199 (`allowable_moment_nm`) |

**DOF-Zustände im Lager-Editor & Bericht:**
- `starr` (`rigid`): Verschiebung bzw. Verdrehung vollständig gesperrt.
- `frei` (`free`): keine Fesselung.
- `k = ... kN/m` (`spring`): lineare Federsteifigkeit.
- `einseitig (-/+)` (`unilateral`): Kontakt nur in negativer bzw. positiver Richtung (Abheben erlaubt, in `code_aster` nichtlinear gelöst).
- `Spalt` (`gap`): freies Spiel bis zum Anschlag.

---

### A.6 `code_aster`-Schlüsselbegriffe

| Schlüsselwort | Bedeutung |
| :--- | :--- |
| `POU_D_T` | 3D-Timoshenko-Balkenelement (`POUtre Droite de Timoshenko`) |
| `MECA_STATIQUE` | Linear-statischer Löser |
| `STAT_NON_LINE` | Nichtlinear-statischer Löser (für Kontakt, Reibung, Bodenfedern) |
| `CALC_MODES` / `NORM_MODE` | Eigenwertberechnung & Massennormierung |
| `COMB_SISM_MODAL` | Modale Erdbeben-Spektralanalyse (EC8 Typ 1, `CQC`/`SRSS`) |
| `ELAS_FO` / `DEFI_FONCTION` | Temperaturabhängiges Werkstoffgesetz $E(T), \alpha(T)$ |
| `EVOL_THER` / `TEMP_DEF_ALPHA` | Geramptes Temperaturfeld und Referenztemperatur der Wärmedehnung |
| `FORCE_POUTRE` | Gleichförmige globale Streckenlast `[N/m]` (Wind, Schnee, Eigengewicht) |
| `FORCE_NODALE` | Einzellast am Knoten `[N]` (Druckstoß, Kompensator-*Pressure Thrust*) |
| `DIS_T` / `DIS_CHOC` | Diskretes Feder- bzw. Kontakt-/Reibungselement (Abheben + Coulomb-$\mu$) |
| `DIS_ECRO_CINE` | Diskrete bilineare elastisch-plastische Bodenfeder (`REPERE='LOCAL'`) |
| `SECTION='GENERALE'` (`AY`, `AZ`) | Allgemeine Querschnittswerte; **`AY = AZ = A / A_s = 1 / κ`** (dimensionslos!) |
| `MED` / `NORM_SEG2` / `NORM_POINT1` | Austausch-Netzformat (Erzeugung via `MEDCoupling`): Balken (`SEG2`) & Knoten (`POINT1`) |

---

## Teil B — Theoretischer Überbau

### B.1 1D-Balkenabstraktion & 3D-Timoshenko-Balkentheorie

Rohrleitungen und Tragprofile werden als 2-knotige **3D-Timoshenko-Balkenelemente** mit 6 Freiheitsgraden pro Knoten diskretisiert:

$$\mathbf{u}_e = [u_1, v_1, w_1, r_{x1}, r_{y1}, r_{z1},\; u_2, v_2, w_2, r_{x2}, r_{y2}, r_{z2}]^T$$

**Lokales Rechtssystem $(\mathbf{e}_x, \mathbf{e}_y, \mathbf{e}_z)$:**
- $\mathbf{e}_x = (\mathbf{p}_j - \mathbf{p}_i) / L$ zeigt vom Start- zum Endknoten.
- Als Referenzvektor gilt standardmäßig $\mathbf{v}_{\text{ref}} = (0, 0, 1)$. Für nahezu vertikale Elemente ($|\mathbf{e}_x \cdot \mathbf{v}_{\text{ref}}| > 0.99$) wird automatisch auf $\mathbf{v}_{\text{ref}} = (1, 0, 0)$ umgeschaltet — Gimbal-Lock-frei und konsistent mit der Voreinstellung von `code_aster` `POU_D_T`.
- $\mathbf{e}_y = \frac{\mathbf{v}_{\text{ref}} \times \mathbf{e}_x}{\|\mathbf{v}_{\text{ref}} \times \mathbf{e}_x\|}$, $\mathbf{e}_z = \mathbf{e}_x \times \mathbf{e}_y$.

**Schubverformung (Timoshenko-Korrektur):**
Die Schubnachgiebigkeit fließt über die Parameter $\Phi_y, \Phi_z$ in die 12×12-Steifigkeitsmatrix $\mathbf{K}_{\text{loc}}$ ein:

$$\Phi_y = \frac{12\,E I_z}{\kappa\,G A L^2}, \qquad \Phi_z = \frac{12\,E I_y}{\kappa\,G A L^2}$$

mit den Krümmungs-/Neigungsbeziehungen $v' = +r_z$ (lokale $x$-$y$-Ebene, $I_z$) und $w' = -r_y$ (lokale $x$-$z$-Ebene, $I_y$). Der Schubkorrekturfaktor $\kappa$ wird profilabhängig bestimmt:
- **Kreisringrohr (`pipe`, Cowper 1966)** mit $m = r_i / r_o$:
  $$\kappa = \frac{6(1+\nu)(1+m^2)^2}{(7+6\nu)(1+m^2)^2 + (20+12\nu)m^2}$$
- **Hohlkastenprofil (`box`):** $\kappa = 0.5$
- **I-/H-Träger (`i_beam`):** $\kappa = \max\!\left(0.2,\; \frac{(h - 2 t_f)\,t_w}{A}\right)$

> **Wichtige Paritätsregel für `code_aster`:** Bei `SECTION='GENERALE'` erwartet `code_aster` die dimensionslosen Schubkoeffizienten `AY = AZ = A / A_s = 1 / κ` (nicht `κ · A`).

**Querschnittskennwerte (`catalog/models.py`):**

| Form | Fläche $A$ | Trägheitsmomente $I_y$, $I_z$ | Torsion $J$ |
| :--- | :--- | :--- | :--- |
| `pipe` | $\pi (r_o^2 - r_i^2)$ | $I_y = I_z = \frac{\pi}{4}(r_o^4 - r_i^4)$ | $2 I_y$ |
| `box` ($b \times h, t$) | $bh - (b-2t)(h-2t)$ | $I_y = \frac{bh^3 - b_i h_i^3}{12}$, $I_z = \frac{hb^3 - h_i b_i^3}{12}$ | $\frac{2 t b_m^2 h_m^2}{b_m + h_m}$ (Bredt) |
| `i_beam` ($b, h, t_f, t_w$) | $2 b t_f + (h - 2t_f) t_w$ | $I_y = \frac{bh^3 - (b-t_w)h_i^3}{12}$, $I_z = \frac{2 t_f b^3 + h_i t_w^3}{12}$ | $\frac{2 b t_f^3 + (h-t_f) t_w^3}{3}$ |

**Globale Transformation & Vorzeichenkonvention:**

$$\mathbf{K}_{\text{glob}} = \mathbf{T}^T \mathbf{K}_{\text{loc}} \mathbf{T}, \qquad \mathbf{u}_{\text{loc}} = \mathbf{T}\,\mathbf{u}_{\text{glob}}$$

Nach Lösung von $\mathbf{K}\mathbf{u} = \mathbf{f}$ liefert der Solver die Reaktionskraft **auf das Rohr** ($\mathbf{R}_{\text{Rohr}}$). Nach dem Reaktionsprinzip (*actio = reactio*) wirkt auf Lager, Stahlbau oder Betonanker:

$$\mathbf{F}_{\text{Anker}} = -\mathbf{R}_{\text{Rohr}}$$

---

### B.2 Rohrbogen-Theorie (Kármán / Markl / Hovgaard)

Dünnwandige Rohrbögen ovalisieren unter Biegung und sind dadurch deutlich nachgiebiger als ein gerades Rohr gleicher Länge, weisen jedoch lokal höhere Umfangs- und Biegespannungen auf. Aus Wanddicke $t$, Biegeradius $R$ und mittlerem Radius $r_m = (D_a - t)/2$ folgt die **Bogenkenngröße $h$**:

$$h = \frac{t \cdot R}{r_m^2}$$

Nach EN 13480-3 / ASME B31.3 (experimentelle Basis: Markl 1955) werden bestimmt:

$$k = \max\!\left(1.0,\; \frac{1.65}{h}\right), \qquad i = \text{SIF} = \max\!\left(1.0,\; \frac{0.9}{h^{2/3}}\right), \qquad B = \max(1.0,\; 0.75\,i)$$

In der Steifigkeitsmatrix wird die Bogen-Ovalisierung über $I_{\text{eff}} = I / k$ berücksichtigt (`flexibility_factor = k`). Die Verifikation erfolgt gegen den räumlichen **3D-Hovgaard-Benchmark** (`NUREG/CR-1677` / `SSLL101A`, siehe [BENCHMARKS.md](BENCHMARKS.md)).

---

### B.3 Einwirkungen & Lastmodellierung

1. **Eigengewicht (`GravityLoadCase`):**
   Summe aus Rohr-, Medien-, Dämm-/Blechmantelmasse und konzentrierten Armaturenmassen (`extra_point_mass_kg`, im `code_aster`-Solver in $\rho_{\text{eff}}$ eingerechnet).
2. **Innendruck (`PressureLoadCase`):**
   - Umfangsspannung (Barlow-Formel): $\sigma_h = \dfrac{p\,(D_a - t)}{2 t}$
   - Axiale Membranspannung (geschlossene Enden): $\sigma_{lp} = p\,\dfrac{d_i^2}{D_a^2 - d_i^2}$
3. **Thermische Ausdehnung (`ThermalLoadCase`):**
   Sekanten-Wärmedehnung relativ zur Referenztemperatur $T_{\text{ref}}$ (`TEMP_DEF_ALPHA`):
   $$\varepsilon_{\text{th}} = \alpha(T_{\text{op}})\,(T_{\text{op}} - T_{\text{ref}}), \qquad F_{\text{th}} = E(T_{\text{op}})\,A\,\varepsilon_{\text{th}}$$
   Äquivalente Knotenlasten im lokalen System: $f_x^{(i)} = -F_{\text{th}}$, $f_x^{(j)} = +F_{\text{th}}$.
4. **Druckstoß (`WaterHammerLoadCase` — Joukowsky):**
   $$\Delta p_{\text{surge}} = \rho \cdot c \cdot \Delta v \quad (\text{oder explizite Vorgabe})$$
   Element-Endkräfte $F_0 = \text{DAF} \cdot \Delta p_{\text{surge}} \cdot A_i$ entlang der Elementtangente $\hat{\mathbf{t}}$ heben sich an geraden Innenknoten gegenseitig auf und erzeugen die physikalisch korrekten **unausgeglichenen Störkräfte** an Bögen, T-Stücken, Reduzierungen und Endkappen.
5. **An-/Abfahren (`StartupShutdownLoadCase`):**
   Modi `startup` ($T_{\min} \to T_{\max}$), `shutdown` ($T_{\max} \to T_{\min}$) oder `cycle` mit Zyklenzahl $N$ (Abminderung $f_{\text{cyc}}$) sowie radialem Wandgradienten $\Delta T_1$:
   $$\sigma_{\text{shock}} = \frac{E(T_{\text{op}})\,\alpha(T_{\text{op}})\,|\Delta T_1|}{2\,(1 - \nu)}$$
6. **Wind (`WindLoadCase`, EN 1991-1-4) & Schnee (`SnowLoadCase`, EN 1991-1-3):**
   Globale Streckenlasten (`FORCE_POUTRE` in `code_aster`):
   $$q_w = q_p \cdot c_f \cdot d_{\text{proj}} \cdot \sin\theta, \qquad q_s = s_k \cdot b_{\text{trib}} \cdot \frac{\sqrt{\Delta x^2 + \Delta y^2}}{L}$$
   (Wind senkrecht zur Rohrachse über $\sin\theta = \|\hat{\mathbf{d}} \times \hat{\mathbf{t}}\|$; Schnee nur für überwiegend horizontale Segmente mit Horizontalanteil $\ge 0.5$.)
7. **Axialkompensator (`CompensatorSegment`):**
   Modellierung als einzelnes Äquivalent-Balkenelement mit temperaturkonstantem $E(T_{\text{ref}})$ und $\alpha = 0$:
   $$A_{\text{eq}} = \frac{k_{\text{ax}}\,L}{E(T_{\text{ref}})}, \qquad I_{y,\text{eq}} = I_{z,\text{eq}} = \frac{k_{\text{ang}}\,L}{E(T_{\text{ref}})}, \qquad J_{\text{eq}} = 2\,I_{y,\text{eq}}$$
   Die vom Innendruck erzeugte **Druckreaktionskraft (*Pressure Thrust*)** wirkt als nach außen gerichtetes Knotenkräftepaar an den Balgenden:
   $$F_{\text{PT}} = p_i \cdot A_{\text{eff}}$$
   Auf Kompensatorelementen wird der Rohrwand-Spannungsnachweis übersprungen; die Druckreaktionskräfte werden über angrenzende Rohre und Festpunkte abgetragen.

---

### B.4 Dynamik & Erdbeben

1. **Modalanalyse:**
   Lösung des verallgemeinerten Eigenwertproblems $\mathbf{K}\boldsymbol{\phi}_m = \omega_m^2 \mathbf{M}\boldsymbol{\phi}_m$ mit massennormierten Eigenvektoren ($\boldsymbol{\phi}_m^T \mathbf{M} \boldsymbol{\phi}_m = 1$) und Eigenfrequenzen $f_m = \omega_m / (2\pi)$. Partizipationsfaktor und effektive Modalmasse in Richtung $d \in \{X, Y, Z\}$:
   $$\Gamma_{d,m} = \boldsymbol{\phi}_m^T \mathbf{M} \mathbf{r}_d, \qquad m_{\text{eff},d,m}\,[\%] = 100\,\frac{\Gamma_{d,m}^2}{M_{\text{tot},d}}$$
2. **Statisches Ersatzlastverfahren (EN 1998-1 §4.3.5.2 / SIA 261):**
   $$S_a = \frac{a_g}{g}\,S \left[\frac{3\,(1 + z/H)}{1 + (1 - T_a/T_1)^2} - 0.5\right], \qquad a_{\text{eq}}\,[g] = \frac{S_a\,\gamma_a}{q_a}$$
3. **Elastisches EC8 Typ-1 Antwortspektrum (§3.2.2.2):**
   Mit Dämpfungskorrektur $\eta_{\xi} = \max\!\left(0.55,\; \sqrt{\frac{10}{5 + \xi_{\%}}}\right)$ und Verhaltensbeiwert $q$:
   $$S_e(T) = a_g S \cdot \begin{cases} 1 + \frac{T}{T_B}(2.5\eta_{\xi} - 1) & 0 \le T \le T_B \\ 2.5\eta_{\xi} & T_B < T \le T_C \\ 2.5\eta_{\xi}\,\frac{T_C}{T} & T_C < T \le T_D \\ 2.5\eta_{\xi}\,\frac{T_C T_D}{T^2} & T > T_D \end{cases}$$
   *Eckperioden (EN 1998-1 Tab. 3.2):*

   | Baugrundklasse | $S$ | $T_B$ [s] | $T_C$ [s] | $T_D$ [s] |
   | :---: | :---: | :---: | :---: | :---: |
   | `A` | `1.00` | `0.15` | `0.40` | `2.0` |
   | `B` | `1.20` | `0.15` | `0.50` | `2.0` |
   | `C` | `1.15` | `0.20` | `0.60` | `2.0` |
   | `D` | `1.35` | `0.20` | `0.80` | `2.0` |
   | `E` | `1.40` | `0.15` | `0.50` | `2.0` |

4. **Modale Kombination & 3D-Richtungsüberlagerung:**
   - **SRSS:** $R_d = \sqrt{\sum_m R_{d,m}^2}$
   - **CQC (Der Kiureghian):** $R_d = \sqrt{\sum_i \sum_j \rho_{ij}\,R_{d,i}\,R_{d,j}}$ mit $r = \omega_j / \omega_i$ und
     $$\rho_{ij} = \frac{8\,\xi^2\,(1+r)\,r^{3/2}}{(1 - r^2)^2 + 4\,\xi^2\,r\,(1+r)^2}$$
   - **Räumliche Kombination:** $R = \sqrt{R_X^2 + R_Y^2 + R_Z^2}$

---

### B.5 Nichtlineare Lagerung & Boden-Rohr-Interaktion (`code_aster`)

Der `LinearBeamSolver` berücksichtigt lineare Randbedingungen. Nichtlineare Effekte werden über `CodeAsterSolver` (`STAT_NON_LINE`) gelöst:

- **Einseitiges Abheben & Coulomb-Reibung (`DIS_CHOC`):** Lager nimmt nur Druck in Sperrrichtung auf; bei Zug hebt das Rohr ab. Tangential wirkt Haft-/Gleitreibung bis $|F_t| \le \mu \cdot |F_n|$.
- **Erdverlegte Rohrleitungen (`DIS_ECRO_CINE`):** Entlang der Rohrtrasse werden lokale bilineare elastisch-plastische Bodenfedern (`REPERE='LOCAL'`) generiert (linearer Bettungsmodul $k_s$ bis zur plastischen Fließkraft aus Bodenauflast und Mantelreibung).
- **Nulllastfälle:** Reine `PressureLoadCase`-Lastfälle ohne nichtlineare Kontaktlast werden in nichtlinearen Modellen automatisch über `MECA_STATIQUE` berechnet.

---

### B.6 Normnachweise & 4-Dübel-Ankerplatten-Abschätzung

#### EN 13480-3 (Anlagenbau)
- **Sustained (Eq. 12.3.2-1):** $\sigma_1 = \sigma_{lp} + \dfrac{|N_{\text{sust}}|}{A} + \dfrac{B\,M_{b,\text{sust}}}{W} \le f_h$
- **Occasional (Eq. 12.3.3-1):** $\sigma_2 = \sigma_1 + \sigma_{lp,\text{surge}} + \dfrac{|N_{\text{occ}}|}{A} + \dfrac{B\,M_{b,\text{occ}}}{W} \le 1.2\,f_h$
- **Expansion (Eq. 12.3.4-1):** $\sigma_3 = \dfrac{\sqrt{(i\,M_{b,\text{th}})^2 + T_{\text{th}}^2}}{W} + \sigma_{\text{shock}} \le f_a = f_{\text{cyc}}\,(1.25\,f_c + 0.25\,f_h)$
- **Combined (Eq. 12.3.5-1):** $\sigma_4 = \sigma_1 + \sigma_3 \le f_h + f_a$

*Zyklischer Abminderungsfaktor $f_{\text{cyc}}$ (EN 13480-3 Tab. 12.1.3-1):*

| Lastwechsel $N$ | $\le 7\,000$ | $\le 14\,000$ | $\le 22\,000$ | $\le 45\,000$ | $\le 100\,000$ | $> 100\,000$ |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| $f_{\text{cyc}}$ | `1.0` | `0.9` | `0.8` | `0.7` | `0.6` | `0.5` |

#### EN 13941 (Fernwärme KMR)
Allgemeine von-Mises-Vergleichsspannung im Rohrquerschnitt (ausgewertet für Zug- und Druckfaser der Biegung, $\sigma_x = \sigma_{ax,\text{mean}} \pm \sigma_b$):

$$\sigma_{\text{vM}} = \sqrt{\sigma_x^2 - \sigma_x \sigma_h + \sigma_h^2 + 3\tau^2}, \qquad \tau = \frac{T}{2 W}$$

- **Primary ($G+P$):** $\sigma_{\text{vM,prim}} \le f_h$
- **Operating / Shakedown ($G+P+T$):** $\sigma_{\text{vM,op}} \le 2\,f_{\text{cyc}}\,f_h$

#### EN 12201 / DVS 2210-1 (PE100 Kalte Fernwärme / Anergie)
- **Umfangsspannung (`hoop_pressure`):** $\sigma_h \le f_{\text{allow}}$
- **Druckstoß (`hoop_surge`):** $\sigma_h(p_{\max} + \Delta p_{\text{surge}}) \le 1.2\,f_{\text{allow}}$
- **Betrieb (`operating_pe100`):** $\sigma_{\text{vM}}(G+P+T) \le f_{\text{allow}}$
- **Werkstoffwahl:** `PE100` nutzt den Kurzzeit-E-Modul (z. B. Druckstoß / kurzzeitige Last), `PE100_LONGTERM` den 50-Jahre-Kriechmodul (Langzeit-Auslegung).

#### EC8 / TGA & Kranbahn (EN 1993-6)
- Gleiche Grundnachweise (`sustained`, `seismic_occasional`, `expansion`), jedoch ohne Innendruckanteil auf Stahlbauprofilen (`profile_shape != "pipe"`).
- **Biaxiale Biegung bei `i_beam`:** $\sigma_b = \dfrac{|M_y|}{W_y} + \dfrac{|M_z|}{W_z}$
- **Durchbiegungsnachweis:** $|u_z| \le L / 250$ für horizontale Rohrleitungen (Eigengewicht); $|u_z| \le L / 500$ für durchlaufende `i_beam`-Kranbahnträger (Eigengewicht + Punktlasten + Schnee, bezogen auf die Gesamtfeldlänge $L$).

#### Stabilitäts- & Knicknachweis (Euler-Eigenwertanalyse + EN 1993-1-1 §6.3.1)
Für Lastfälle mit signifikanter axialer Druckkraft ($|N_{\text{comp}}| > 100\,\text{N}$) löst `pipestress.solvers.buckling` das verallgemeinerte Eigenwertproblem mit der konsistenten geometrischen Steifigkeitsmatrix $\mathbf{K}_G(N)$:

$$\mathbf{K}_E\,\boldsymbol{\phi} = -\lambda_{\text{cr}}\,\mathbf{K}_G(N)\,\boldsymbol{\phi} \qquad \Longleftrightarrow \qquad (-\mathbf{K}_G)\,\boldsymbol{\phi} = \frac{1}{\lambda_{\text{cr}}}\,\mathbf{K}_E\,\boldsymbol{\phi}$$

Aus dem kleinsten positiven Knick-Lastfaktor $\lambda_{\text{cr},1}$ folgt $N_{\text{cr}} = \lambda_{\text{cr},1} \cdot |N_{\text{comp}}|$ sowie der Biegeknicknachweis nach EN 1993-1-1 §6.3.1:

$$\bar{\lambda} = \sqrt{\frac{A\,f_y}{N_{\text{cr}}}}, \qquad \Phi = \frac{1}{2}\!\left[1 + \alpha_{\text{imp}}(\bar{\lambda} - 0.2) + \bar{\lambda}^2\right], \qquad \chi = \min\!\left(1.0,\, \frac{1}{\Phi + \sqrt{\Phi^2 - \bar{\lambda}^2}}\right)$$

mit $\alpha_{\text{imp}} = 0.21$ (Knicklinie `a`, Kreisrohre) bzw. $0.34$ (Knicklinie `b`, `i_beam`/`box`), $\gamma_{M1} = 1.1$ (Metall) bzw. $1.0$ (PE100) und Auslastung $\eta = \max(\sigma_c / (\chi f_y / \gamma_{M1}),\; 1 / \lambda_{\text{cr},1})$. Die normierte 3D-Knickfigur lässt sich direkt im Viewport überlagert darstellen.

#### Lager-, Stutzen- & 4-Dübel-Abschätzung
- **Lager-/Stutzengrenzen:** $\eta_{\text{sup}} = \max\!\left(\frac{|F_i|}{F_{\text{zul},i}},\, \frac{|M_i|}{M_{\text{zul},i}}\right)$ über alle Lastfälle und Kombinationen.
- **Vorabschätzung quadratische 4-Dübel-Ankerplatte** (Lochabstand $a$, $N_{\text{Zug}} = -F_z$ bei Deckenankern `ANC_*`/`SpringHanger` bzw. $+F_z$ bei Bodenlagern; bei Spektrum-Einhüllenden $|F_z|$):
  $$N_{\text{Dübel,max}} = \max\!\left(0,\; \frac{N_{\text{Zug}}}{4} + \frac{|M_x| + |M_y|}{2 a}\right), \qquad V_{\text{Dübel,max}} = \frac{V_h}{4} + \frac{|M_z|}{2\sqrt{2}\,a}$$

#### Stützweiten- & Optimierungstheorie (Phase 4 — `pipestress.optimizer`)
- **Zulässige Stützweite** je horizontalem, geradem Rohrsegment (geklemmt auf `[0.8, 8.0] m`, optional begrenzt durch `max_span_m`):
  $$L_{\text{def}} = \left(\frac{185\,E\,I_y}{250\,q}\right)^{1/3}, \qquad L_{\text{str}} = \sqrt{\frac{5\,f_h\,W_y}{q}}, \qquad L_{\text{zul}} = \min(L_{\text{def}},\, L_{\text{str}})$$
  mit Liniengewicht $q = (m_{\text{Rohr}} + m_{\text{Medium}} + m_{\text{Dämmung}}) \cdot g$ (Stahl, KMR und PE100).
- **Zweistufiges Verfahren:**
  1. **Stufe 1 (Heuristik):** schützt gesperrte Lager (`locked`, `NOZ_*`, `ANC_*`, sowie `FixedPoint` bei $\le 2$ Festpunkten), hält Bogen-/Kompensator-Freihaltezonen ein (`bend_exclusion_m`) und füllt Stützweiten-Verstöße.
  2. **Stufe 2 (Multi-Level-Suche):** prüft leichtere `i_beam`/`box`-Katalogprofile (`HEB`/`IPE`/`RACK`), optimiert Lagerungstopologie, -typ, Federsteifigkeit und Position `s` per deterministischem **Simulated Annealing** + **Greedy-Pruning** via `LinearBeamSolver`, bewertet die Top-$K$-Varianten exakt auf dem Standardnetz (`0.5 m`) und verifiziert optional die Top-Variante über **`CodeAsterSolver`**.
  - **Ziele:** `balanced`, `min_supports`, `min_nozzle_loads`, `min_weight` (mit harten Straftermen für $\eta > 1.0$, Stutzenüberlastung und Stützweiten-Verstöße).

---

### B.7 Modellgrenzen & Anwendungshinweise

1D-Balkenelemente liefern schnelle, konservative und für die Gesamtstatik anerkannte Schnittgrößen, Verformungen und Lagerreaktionen. Folgende Effekte werden jedoch **nicht** direkt abgebildet und erfordern bei Bedarf gesonderte Detailnachweise:

- **Lokale Schalenspannungen / Ovalisierung** an Stutzen, T-Stücken und Sattellagern (z. B. WRC 107 / WRC 537 oder 3D-Schalen-/Volumen-FEA).
- **Flansch- und Dichtungennachweise** (EN 1591 / ASME VIII).
- **Detaillierte Beton-/Dübelbemessung** (Randabstände, Betonausbruch, Gruppeneffekt, Dübel-Interaktion nach EN 1992-4) — die 4-Dübel-Werte dienen als Vorabschätzung!
- **Stabilitätsnachweise:** Globales Biegeknicken wird linear-eigenwertbasiert (Euler + EN 1993-1-1 $\chi$) erfasst; **lokales Schalenbeulen** dünnwandiger Rohre und Biegedrillknicken von I-Trägern erfordern weiterhin Detailnachweise.
- **Volltransiente Fluid-Struktur-Kopplung (FSI):** Druckstöße werden quasi-statisch über Joukowsky + `DAF` angesetzt.
- **Schlanke Leitungen unter sehr großen Verformungen** (Theorie II./III. Ordnung): Berechnung erfolgt nach Theorie I. Ordnung (kleine Verformungen).
