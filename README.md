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
  - Modalanalyse (`eigh`/`eigsh`) & EC8 Typ-1 Antwortspektrum (**CQC** / **SRSS**).
- **`CodeAsterSolver` (Docker `simvia/code_aster:stable`, Version `17.4.0`):**
  - **Linear-statisch:** `MECA_STATIQUE` mit temperaturabhängigem `ELAS_FO` (`DEFI_FONCTION`).
  - **Modalanalyse & Erdbeben:** `CALC_MODES` + `NORM_MODE` + `COMB_SISM_MODAL` (EC8 Typ-1, `CQC`/`SRSS`, `QUAD`, `VALE_TOTA`) inkl. Export der Eigenfrequenzen & Modalmassen.
  - **Nichtlinear-statisch (`STAT_NON_LINE`):**
    - Einseitiges Abheben & Coulomb-Reibung $\mu$ (`DIS_CONTACT` / `DIS_CHOC`).
    - Elastisch-plastische Bodenfedern für erdverlegte Leitungen (`DIS_ECRO_CINE`, `REPERE='LOCAL'`).
    - Zeitlich geramptes Temperaturfeld (`EVOL_THER`: $T_{\text{ref}} \to T_{\text{op}}$).
  - Native `.med`-Netzerzeugung im Container via `MEDCoupling` (`setGroupsAtLevel`, `NORM_SEG2` / `NORM_POINT1`).

### Rohrdatenbank (`pipestress.catalog`)
- Versionierte YAML-Seeds (SI-Basiseinheiten) + Benutzer-/Firmen-Overlay + SQLite-Export (`CatalogStore.export_sqlite()`).
- **Rohre:** EN 10220 (`DN25`–`DN400`), EN 253 KMR (`DN50`–`DN200`), **EN 12201 PE100 SDR 11 & SDR 17 (`d63`–`d400`)**, EN 1057 (Kupfer), EN 10312 (Edelstahl), sowie Hovgaard-Benchmark-Querschnitt.
- **Werkstoffe:** `P235GH`, `P265GH`, `16Mo3`, `1.4301`, `1.4404`, `Cu-DHP`, **`PE100`**, **`PE100_LONGTERM`** (50-Jahre-Kriechmodul) mit temperaturabhängigen Kurven.
- **Medien / Isolierungen / Böden:** Wasser, Dampf, Glykol 30 %, **`brine_glycol_25` (Anergie-Sole)**, Druckluft; Mineralwolle, PUR, Elastomer; Sand, Kies, Ton.

### Normnachweis-Engine (`pipestress.codes`)
- `EN13480-3` (Eq. 12.3.2-1 bis 12.3.5-1)
- `EN13941` (von Mises G+P und G+P+T)
- `EN12201_PE100` (Barlow-Umfangsspannung, von Mises, automatische SDR- & Kriechmodul-Erkennung)
- `EC8_TGA` (`compute_ec8_seismic_accel_g` nach EN 1998-1 §4.3.5.2, Erdbeben- & Durchbiegungsnachweis $L/250$)

### Interaktiver 3D-Web-UI-Viewer (`frontend/`)
- Wissenschaftliches **CAD-Hell-Theme** (Standard, mit Umschalter auf **Dunkel-Theme**).
- **Ergebnisfeld-Plots** mit 20-stufiger Regenbogen-Farbskala (ROHR2-Stil):
  - von Mises Spannung $\sigma_{\text{vM}}$ [MPa], Normauslastung $\eta$ [%], Gesamtverschiebung $|u|$ [mm], Biegemoment $M_b$ [kNm], Normalkraft $|N|$ [kN], Geometrie (Neutral).
- **3D-Lagersymbole:** Festpunkt (Schelle + Stütze + Ankerplatte mit Schrauben), Gleitlager (T-Schuh + Rollen + Abhebe-Pfeil), Führungslager (grüne Platten & Pfeile), Federhänger (3D-Helix-Feder + Gehäuse), grüne Bodenfedern.
- **Klickbarer Lager- & Element-Inspektor** (synchronisiert mit der `Lagerreaktionen`-Tabelle): 6-DOF-Fesselungen, Reibung $\mu$, Kräfte/Momente [kN / kNm], Auslastung $\eta$ und Vergleich über **alle Lastfälle**.
- Ein-/ausschaltbare **Knoten-Labels**, **Lager-Labels**, **Max-Wert Callout**, unverformte Geist-Geometrie, Reaktionspfeile & **Modalanalyse-Tab**.
- **6 eingebaute Modelle:** Anlagenbau L-Bogen, **Hovgaard 3D-Benchmark (`NUREG/CR-1677 / SSLL101A`)**, Anergie PE100 SDR 11, Fernwärme KMR Z-Dehnschenkel, TGA Steigleitung mit EC8-Antwortspektrum, Nichtlineares Gleitlager mit Reibung & Abheben.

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
# Alle 35 Tests inkl. Live-code_aster-Tests & Hovgaard 3D-Benchmark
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
- Literatur-Benchmarks & Referenzwerte: [docs/BENCHMARKS.md](docs/BENCHMARKS.md)

---

## REST-API-Endpunkte

| Methode | Pfad | Beschreibung |
| :--- | :--- | :--- |
| `GET` | `/health` | Service-Status, Kataloggröße, Erreichbarkeit des `code_aster`-Workers |
| `GET` | `/examples` | Alle 6 eingebauten Beispiel- und Benchmark-Modelle |
| `GET` | `/catalog/sections` | Rohrquerschnitte (EN 10220, EN 253, PE100 SDR 11/17, TGA) |
| `GET` | `/catalog/materials` | Werkstoffe inkl. temperaturabhängiger Kurven |
| `GET` | `/catalog/fluids` | Fördermedien (inkl. Anergie-Sole) |
| `GET` | `/catalog/insulations` | Dämmungen |
| `GET` | `/catalog/soil-profiles` | Bodenprofile für erdverlegte Leitungen |
| `POST` | `/solve` | Vernetzen & berechnen (`linear` oder `code_aster`), gibt `ResultSet` zurück |
| `POST` | `/analyze` | Komplettlauf für die Web-UI (`mesh`, `results`, `code_check`, `element_fields`, `field_summaries`) |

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
│   └── BENCHMARKS.md                # Literatur- & Validierungs-Benchmarks
├── backend/
│   ├── src/pipestress/
│   │   ├── catalog/                 # YAML-Seeds, Interpolation, SQLite-Export
│   │   ├── model/                   # Kanonisches Pydantic-Datenmodell (SI)
│   │   ├── meshing/                 # 3D-Vernetzung, Bogen-k & SIF
│   │   ├── solvers/                 # LinearBeamSolver & CodeAsterSolver
│   │   ├── codes/                   # EN 13480-3, EN 13941, PE100, EC8/TGA
│   │   └── api/                     # FastAPI, Beispiele, Static-Mount
│   └── tests/
│       ├── unit/                    # Katalog, Meshing, Normen, Modal, code_aster-Gen
│       └── benchmarks/              # Analytische, Hovgaard 3D & Live-code_aster-Tests
└── frontend/                        # React 18 + TypeScript + Vite 4 + Three.js
```

> **Einheiten-Konvention:** Intern arbeitet der gesamte Rechenkern strikt in **SI-Basiseinheiten** (`m`, `N`, `Pa`, `kg`, `s`, `rad`, `°C`). Die Umrechnung in Ingenieureinheiten (`mm`, `MPa`, `kN`, `kNm`, `bar`) erfolgt ausschließlich an der UI-/Report-Schicht.

---

## Geplante nächste Phasen

- **Phase 4 — Lagerungsoptimierung:** Regelbasierte Vorbelegung (Stützweiten, Dehnschenkel) + Multi-Level-Optimierer (Screening via `LinearBeamSolver`, Verifikation via `CodeAsterSolver`).
- **Phase 5 — BIM/CAD & Advanced FEA:** Import/Export für **DXF** (`ezdxf`), **IFC** (`IfcOpenShell`), **DWG** (ODA), **Revit-Bridge**, sowie optional `TUYAU_3M`/`TUYAU_6M` und ASME B31.3.
