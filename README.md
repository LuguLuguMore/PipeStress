# PipeStress Studio

Modulares 3D-Rohrstatik-Tool auf Basis von Beam-/Pipe-Elementen mit **Dual-Solver-Architektur** (`LinearBeamSolver` + **`code_aster 17.4`** im Docker-Container), integrierter **Normnachweis-Engine**, **Rohrdatenbank** und interaktivem **3D-CAD-/FEA-Viewer**.

---

## Anwendungsbereiche

- **Anlagenbau** — **EN 13480-3** (Sustained, Occasional, Expansion, Combined; Stutzen- & Lagerreaktionen, Federhänger, Erdbeben).
- **Gebäudetechnik / TGA** — **EN 1998-1 §4.3.5 / SIA 261** (Ersatzlastverfahren, EC8 Typ-1 Antwortspektrum, Durchbiegungsnachweis $L/250$).
- **Fernwärme** — **EN 13941** (KMR-Leitungen nach EN 253, von Mises Vergleichsspannung, erdverlegte Bodenfedern).
- **Kalte Fernwärme / Anergie** — **EN 12201 / DVS 2210-1** (**PE100 / PE100-RC SDR 11 & SDR 17**, Kurzzeit- vs. 50-Jahre-Langzeit-Kriechmodul, Anergie-Sole).

---

## Aktueller Funktionsumfang

### Rechenkerne (`pipestress.solvers`)
- **`LinearBeamSolver` (Python / NumPy / SciPy):**
  - 3D-Timoshenko-Balken (6 DOF/Knoten) mit Cowper-Schubkorrekturfaktor $\kappa$ und Bogen-Flexibilitätsfaktor $k$.
  - Eigengewicht (Rohr + Medium + Isolierung + Armaturen), thermische Ausdehnung ($E(T)$, $\alpha(T)$), statisches Ersatzlast-Erdbeben, Punktlasten, Federlager, lineare Lastkombinationen.
  - **Druckstoß (`WaterHammerLoadCase`):** Joukowsky-Druckstoß ($\Delta p = \rho \cdot c \cdot \Delta v$) oder explizites $\Delta p_{\text{surge}}$, dynamischer Lastfaktor `DAF`, unausgeglichene Bogen- und Endkappenkräfte.
  - **An-/Abfahren (`StartupShutdownLoadCase`):** `startup` / `shutdown` / `cycle` mit temperaturabhängiger Sekanten-Wärmedehnung relativ zu `TEMP_DEF_ALPHA`.
  - **Wind (`WindLoadCase`, EN 1991-1-4) & Schnee (`SnowLoadCase`, EN 1991-1-3):** richtungsabhängige Streckenlasten (`FORCE_POUTRE` in `code_aster`).
  - **Axialkompensator (`CompensatorSegment`):** äquivalente Balgsteifigkeit + **Pressure Thrust** ($F = p_i \cdot A_{\text{eff}}$) als Knotenlasten auf angrenzende Rohre und Festpunkte.
  - Modalanalyse (`eigh`/`eigsh`) & EC8 Typ-1 Antwortspektrum (**CQC** / **SRSS**).
  - **Lineare Knick-Eigenwertanalyse (`buckling.py`):** $\mathbf{K}_E \boldsymbol{\phi} = -\lambda \mathbf{K}_G(N) \boldsymbol{\phi}$ inkl. EN 1993-1-1 §6.3.1 Biegeknicknachweis ($\chi$, $\lambda_{\text{cr}}$) und **3D-Knickfigur** im Viewport (`Knicken`-Tab).
- **`CodeAsterSolver` (Docker `simvia/code_aster:stable`, Version `17.4.0`):**
  - **Linear-statisch:** `MECA_STATIQUE` mit temperaturabhängigem `ELAS_FO` (`DEFI_FONCTION`).
  - **Modalanalyse & Erdbeben:** `CALC_MODES` + `NORM_MODE` + `COMB_SISM_MODAL` (EC8 Typ-1, `CQC`/`SRSS`, `QUAD`, `VALE_TOTA`) inkl. Export der Eigenfrequenzen & Modalmassen.
  - **Nichtlinear-statisch (`STAT_NON_LINE`):**
    - Einseitiges Abheben & Coulomb-Reibung $\mu$ (`DIS_CONTACT` / `DIS_CHOC`).
    - Elastisch-plastische Bodenfedern für erdverlegte Leitungen (`DIS_ECRO_CINE`, `REPERE='LOCAL'`).
    - Zeitlich geramptes Temperaturfeld (`EVOL_THER`: $T_{\text{ref}} \to T_{\text{op}}$) sowie `FORCE_NODALE`-Rampe für Druckstoß/Punktlasten.
    - Nulllastfälle (z. B. reiner `PressureLoadCase`) laufen in nichtlinearen Modellen automatisch über `MECA_STATIQUE`.
  - Native `.med`-Netzerzeugung im Container via `MEDCoupling` (`setGroupsAtLevel`, `NORM_SEG2` / `NORM_POINT1`).

### Rohrdatenbank (`pipestress.catalog`)
- Versionierte YAML-Seeds (SI-Basiseinheiten) + Benutzer-/Firmen-Overlay + SQLite-Export (`CatalogStore.export_sqlite()`).
- **Rohre:** EN 10220 (`DN25`–`DN400`), EN 253 KMR (`DN50`–`DN200`), **EN 12201 PE100 SDR 11 & SDR 17 (`d63`–`d400`)**, EN 1057 (Kupfer), EN 10312 (Edelstahl), sowie Hovgaard-Benchmark-Querschnitt.
- **Werkstoffe:** `P235GH`, `P265GH`, `16Mo3`, `1.4301`, `1.4404`, `Cu-DHP`, **`PE100`**, **`PE100_LONGTERM`** (50-Jahre-Kriechmodul) mit temperaturabhängigen Kurven.
- **Medien / Isolierungen / Böden:** Wasser, Dampf, Glykol 30 %, **`brine_glycol_25` (Anergie-Sole)**, Druckluft; Mineralwolle, PUR, Elastomer; Sand, Kies, Ton.

### Normnachweis-Engine (`pipestress.codes`)
- `EN13480-3` (Eq. 12.3.2-1 bis 12.3.5-1, zyklischer Abminderungsfaktor $f_{\text{cyc}}$ nach Tab. 12.1.3-1, Thermoschock-Wandgradient $\Delta T_1$, Druckstoß in `occasional`)
- `EN13941` (von Mises G+P und G+P+T mit $f_{\text{cyc}}$ und Druckstoß-Hinweis)
- `EN12201_PE100` (Barlow-Umfangsspannung, Druckstoß `hoop_surge` mit `1.2 · f_allow`, von Mises, automatische SDR- & Kriechmodul-Erkennung)
- `EC8_TGA` (`compute_ec8_seismic_accel_g` nach EN 1998-1 §4.3.5.2, Erdbeben-, Druckstoß- & Durchbiegungsnachweis $L/250$)

### Interaktiver 2D-/3D-Web-UI-Viewer (`frontend/`)
- Wissenschaftliches **CAD-Hell-Theme** (Standard, mit Umschalter auf **Dunkel-Theme**).
- **Ansicht & Darstellung:** Umschalter **`3D` | `2D XY` | `2D XZ` | `2D YZ`** (orthografisch) sowie **`Volumen` | `Linien (1D)`**, Standard-Verformungsüberhöhung `10×`.
- **Ergebnisfeld-Plots** mit 20-stufiger Regenbogen-Farbskala (ROHR2-Stil):
  - von Mises Spannung $\sigma_{\text{vM}}$ [MPa], Normauslastung $\eta$ [%], Gesamtverschiebung $|u|$ [mm], Biegemoment $M_b$ [kNm], Normalkraft $|N|$ [kN], Geometrie (Neutral).
- **Zwei Kräfte-Modi (`1: Lastfall` | `2: Ankerkräfte` | `Beide` | `Aus`):**
  - **Modus 1 (Einwirkungen auf Rohr):** Streckenlasten mit Hüllkurvenlinie, Wärmedehnungs-Pfeilpaare, radiale Innendruck-Pfeile und Knotenkräfte (z. B. Druckstoß).
  - **Modus 2 (Resultierende Ankerkräfte):** Kraftpfeile in Bauwerksrichtung **`F_Anker = −R_Rohr`**, Momenten-Torusindikator und `±`-Darstellung bei Antwortspektren.
- **3D-Volumendarstellung & Lagersymbole:** Echte extrudierte **Hohlkreis-Rohre** (offene Rohrenden mit sichtbarer Wandstärke), **Vierkant-Hohlprofile (`box`)** und **I-/H-Träger (`i_beam`, `HEB`/`IPE`)** mit CAD-Kantenlinien (`EdgesGeometry`); Festpunkt (bei `ANC_*`-Deckenankern nach oben ausgerichtet), Gleitlager, Führungslager, Axialanschlag (`AxialStop`), Federhänger, Stabhänger (`RodHanger`), grüne Bodenfedern.
- **Lastabtrag-Schema & 4-Dübel-Abschätzung (`SupportLoadTransferCard`):** Klick auf ein Lager zeigt Live-**2D-SVG-Lastabtrag-Schema**, 6-DOF-Fesselungen, Ankerkräfte (`−R`), `N_Dübel,max` & `V_Dübel,max` (Lochabstand `a` einstellbar), Auslastung $\eta$ und anklickbare Lastfall-Übersicht.
- **Interaktiver Lager-Editor (Live):** Lager hinzufügen (`+ Lager hinzufügen`), per **Segment-Slider `s` (0–100 %)** oder Knoten verschieben, Lagertyp wechseln, `Guide`/`AxialStop`-Achse (`X|Y|Z`), `Sliding`-Abheben & Reibung $\mu$, Federsteifigkeit $k$, einzelne DOFs (`frei ↔ starr`) umschalten, löschen und auf Originallager zurücksetzen.
- **Lastfall-Matrix (`Lager × Lastfälle`):** Eigener Tab mit Kennwert-Umschalter (`|F|`, `Fz`, `V_h`, `|M|`, `N_Dübel`, `η`), Heatmap-Färbung, `★`-Markierung des maßgebenden Lastfalls, Klick-Navigation zum 3D-Lager/Lastfall sowie Summenzeilen `Σ |F_Anker|` und `Σ |F_ext|`.
- **Statischer Prüfbericht (`Bericht`):** Druckfertiges A4-**HTML/PDF** (inkl. 2D-SVG-Systemskizze, Lastfall-Matrix, 4-Dübel-Abschätzung, Normnachweisen & optionaler Modalanalyse) sowie **Markdown (`.md`)**-Export.
- Ein-/ausschaltbare **Knoten-Labels**, **Lager-Labels**, **Kraft-Beschriftungen**, **Max-Wert Callout**, unverformte Geist-Geometrie, **Modalanalyse-Tab** & **`Knicken`-Tab (3D-Knickfigur)**.
- **3Dconnexion SpaceMouse & 3D-Pivot:** WebHID-Anbindung (Brave/Chrome/Edge + Gamepad-API-Fallback, Objekt-Modus), sichtbarer grüner **3D-Pivot-Marker**, Doppelklick-Pivotsetzung, **`⊙ Pivot`**-Button sowie **Taste 1 (`Zoom Fit`) / Taste 2 (`Pivot zentrieren`)**.
- **In-App `Legende`-Modal:** Durchsuchbare Abkürzungs- & Symbol-Tabelle (6 Kategorien) sowie kompakte Theorie- & Formelübersicht direkt in der Top-Bar.
- **Lagerungs-, Stützweiten-, Stutzenlast- & Träger-Optimierung (`pipestress.optimizer`, Phase 4):**
  - **Stufe 1 (Heuristik):** automatische Stützweitenberechnung ($L/250$ & Eigengewichtsspannung, Stahl & PE100), Bogen-/Kompensator-Freihaltezonen, Schutz gesperrter Lager (`locked`, `NOZ_*`, `ANC_*`).
  - **Stufe 2 (Multi-Level-Optimierer):** Profilreduktion überdimensionierter Stahlträger (`HEB`/`IPE`/`RACK`), deterministisches Simulated Annealing + Greedy-Pruning via `LinearBeamSolver`, optionale End-Verifikation der Top-Variante via **`CodeAsterSolver`**.
  - **Web-UI (`Optimieren`-Modal):** 4 Ziele (*Ausgewogen*, *Minimale Halterungen*, *Stutzenlast minimieren*, *Träger/Masse reduzieren*), Bestands-Lager einzeln sperrbar, Top-3-Varianten mit Stützweiten-Tabelle und Live-Übernahme in den 3D-Viewer.
- **11 eingebaute Modelle:** Anlagenbau L-Bogen, **Hovgaard 3D-Benchmark (`NUREG/CR-1677 / SSLL101A`)**, Anergie PE100 SDR 11, Fernwärme KMR Z-Dehnschenkel, TGA Steigleitung (EC8-Antwortspektrum), **Mehrstöckige TGA-Decken-Rohrtrasse**, **3t Einschienen-Kranbahn (`HEB 200`)**, **Pumpenstutzen DN150 (API 610 / Momentengrenzen)**, **Dachaufstellung Rückkühler (Wind/Schnee/EC8)**, **Sammeltrasse mit Axialkompensator (`Pressure Thrust`)**, Nichtlineares Gleitlager mit Reibung & Abheben.

---

## Voraussetzungen

- **[uv](https://docs.astral.sh/uv/)** (Python ≥ 3.12 wird automatisch verwaltet)
- **Docker Desktop** (für den `code_aster 17.4`-Worker; optional für reine `LinearBeamSolver`-Nutzung)
- **Node.js** (für Frontend-Entwicklung/Build; getestet mit lokalem Node `v16.14.1` und Docker `node:22-alpine`)

---

## Schnellstart

### Lokal (empfohlen für Entwicklung)

```powershell
# 1. Python-Abhängigkeiten installieren
uv sync

# 2. code_aster Worker-Container bauen und starten (Port 8100)
docker compose up -d --build aster-worker

# 3. FastAPI-Backend starten (liefert unter / direkt die gebaute 3D-Web-UI aus!)
uv run uvicorn pipestress.api.app:app --reload --port 8000
```

Anschließend im Browser öffnen: **`http://127.0.0.1:8000`**  
*(API-Dokumentation/Swagger UI: `http://127.0.0.1:8000/docs`)*

Optional für Frontend-Entwicklung mit Hot-Reload (`http://localhost:5173`):
```powershell
cd frontend
npm install
npm run dev
```

Produktions-Build des Frontends (wird danach direkt unter `http://127.0.0.1:8000` ausgeliefert):
```powershell
cd frontend
npm run build
```

### Komplett via Docker Compose

```powershell
docker compose up -d --build
```
- **Web-UI:** `http://localhost:5173`
- **API:** `http://localhost:8000`
- **`code_aster`-Worker:** `http://localhost:8100/health`

---

## Tests, Linting & Benchmarks

```powershell
# Alle 75 Tests inkl. Live-code_aster-Tests, Optimizer, Knickanalyse & Hovgaard 3D-Benchmark
uv run pytest -v

# Nur schnelle Tests ohne Docker
uv run pytest -v -m "not code_aster"

# Nur Hovgaard 3D-Literatur-Benchmark (NUREG/CR-1677 / SSLL101A)
uv run pytest backend/tests/benchmarks/test_hovgaard_benchmark.py -v

# Linting
uv run ruff check backend/ docker/aster_worker/
```

Weiterführende Dokumentation:
- Systemarchitektur & Datenmodell: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- Legende, Abkürzungen & Theoretischer Überbau: [docs/THEORY_AND_LEGEND.md](docs/THEORY_AND_LEGEND.md)
- Literatur-Benchmarks & Referenzwerte: [docs/BENCHMARKS.md](docs/BENCHMARKS.md)

---

## REST-API-Endpunkte

| Methode | Pfad | Beschreibung |
| :--- | :--- | :--- |
| `GET` | `/health` | Service-Status, Kataloggröße, Erreichbarkeit des `code_aster`-Workers |
| `GET` | `/examples` | Alle 11 eingebauten Beispiel- und Benchmark-Modelle |
| `GET` | `/catalog/sections` | Rohrquerschnitte (EN 10220, EN 253, PE100 SDR 11/17, TGA) |
| `GET` | `/catalog/materials` | Werkstoffe inkl. temperaturabhängiger Kurven |
| `GET` | `/catalog/fluids` | Fördermedien (inkl. Anergie-Sole) |
| `GET` | `/catalog/insulations` | Dämmungen |
| `GET` | `/catalog/soil-profiles` | Bodenprofile für erdverlegte Leitungen |
| `POST` | `/solve` | Vernetzen & berechnen (`linear` oder `code_aster`), gibt `ResultSet` zurück |
| `POST` | `/analyze` | Komplettlauf für die Web-UI (`mesh`, `results`, `code_check`, `element_fields`, `field_summaries`, `applied_loads`) |
| `POST` | `/report` | Erzeugt druckfertigen A4-Prüfbericht als `HTML` (PDF-Druck) oder `Markdown` |
| `POST` | `/optimize` | Phase-4-Optimierung (Stützweiten, Halterungen, Stutzenlasten, Trägerprofile) |

---

## Projektstruktur

```text
pipe_stress/
├── pyproject.toml                   # uv-/Projektkonfiguration & Ruff/Pytest
├── docker-compose.yml               # Services: aster-worker, api, frontend
├── docker/
│   ├── api.Dockerfile
│   ├── aster-worker.Dockerfile      # Basiert auf simvia/code_aster:stable
│   └── aster_worker/worker.py       # Stdlib-HTTP-Worker + MEDCoupling-Generator
├── docs/
│   ├── ARCHITECTURE.md              # Architektur, Datenmodell & Roadmap
│   ├── THEORY_AND_LEGEND.md         # Abkürzungslegende & theoretischer Überbau
│   └── BENCHMARKS.md                # Literatur- & Validierungs-Benchmarks
├── backend/
│   ├── src/pipestress/
│   │   ├── catalog/                 # YAML-Seeds, Interpolation, SQLite-Export
│   │   ├── model/                   # Kanonisches Pydantic-Datenmodell (SI)
│   │   ├── meshing/                 # 3D-Vernetzung, Bogen-k & SIF
│   │   ├── solvers/                 # LinearBeamSolver & CodeAsterSolver
│   │   ├── codes/                   # EN 13480-3, EN 13941, PE100, EC8/TGA
│   │   ├── optimizer/               # Phase-4 Heuristik, SA & Profilreduktion
│   │   ├── reporting/               # A4-HTML/PDF- & Markdown-Prüfbericht
│   │   └── api/                     # FastAPI, Beispiele, Static-Mount
│   └── tests/
│       ├── unit/                    # Katalog, Meshing, Normen, Modal, code_aster-Gen
│       └── benchmarks/              # Analytische, Hovgaard 3D & Live-code_aster-Tests
└── frontend/                        # React 18 + TypeScript + Vite 4 + Three.js
```

> **Einheiten-Konvention:** Intern arbeitet der gesamte Rechenkern strikt in **SI-Basiseinheiten** (`m`, `N`, `Pa`, `kg`, `s`, `rad`, `°C`). Die Umrechnung in Ingenieureinheiten (`mm`, `MPa`, `kN`, `kNm`, `bar`) erfolgt ausschließlich an der UI-/Report-Schicht.

---

## Geplante nächste Phasen

- **Phase 4 — Lagerungsoptimierung:** **Umgesetzt** (`pipestress.optimizer`, `POST /optimize`, `Optimieren`-Modal in der Web-UI inkl. Stützweiten, Stutzenlast-Minimierung, Trägerprofil-Reduktion & optionaler `code_aster`-Verifikation).
- **Phase 5 — BIM/CAD & Advanced FEA:** Import/Export für **DXF** (`ezdxf`), **IFC** (`IfcOpenShell`), **DWG** (ODA), **Revit-Bridge**, sowie optional `TUYAU_3M`/`TUYAU_6M` und ASME B31.3.
