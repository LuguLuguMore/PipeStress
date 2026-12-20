# Systemarchitektur: PipeStress

**PipeStress** ist ein modulares Rohrstatik-Tool auf Basis von Beam-/Pipe-Elementen für den **Anlagenbau**, die **Gebäudetechnik (TGA)** und die **Fernwärme**. Die Architektur trennt das kanonische Ingenieurmodell strikt von der Rechenkern-Anbindung (`code_aster` + schneller Python-Solver), den Normnachweisen, der späteren BIM/CAD-Integration und der Web-Oberfläche.

---

## 1. Projektziel, Domänen & Ziel-Stack

### Abgedeckte Anwendungsbereiche
1. **Anlagenbau** — EN 13480-3 (perspektivisch ASME B31.3): hohe Temperaturen und Drücke, Stutzenlasten, Federhänger, Primär-/Sekundärspannungs- sowie Erdbebennachweise.
2. **Gebäudetechnik / TGA** — Heizung, Kälte, Sanitär: verzweigte Leitungsnetze, Fixpunkte, Dehnschenkel, Kompensatoren, Halterungsabstände und Erdbebenaussteifungen nach EN 1998-1 §4.3.5 / SIA 261.
3. **Fernwärme & Kalte Fernwärme / Anergie** — Klassische Fernwärme nach EN 13941 / AGFW FW 401 (erdverlegte KMR-Leitungen nach EN 253 mit nichtlinearer Boden-Rohr-Interaktion, Mantelreibung, Vorwärmung und Dehnpolstern) sowie **Kalte Fernwärme / Anergienetze** (erdverlegte **PE100 / PE100-RC SDR 11 & SDR 17** Leitungen nach EN 12201 / DIN 8074 mit Sole-/Wasser-Betrieb, viskoelastischem Kriechmodul und hoher Wärmeausdehnung).

### Ziel-Stack & lokale Entwicklungsumgebung
| Komponente | Technologie | Status |
| :--- | :--- | :--- |
| Python-Umgebung & Paketmanager | Python ≥ 3.12 mit **`uv`** | Implementiert |
| Containerisierung & FEA-Runtime | **Docker** + `simvia/code_aster:stable` (`17.4.0`) | Implementiert |
| Backend / API | FastAPI (REST: `/health`, `/examples`, `/catalog/*`, `/solve`, `/analyze`, `/report`, `/optimize`) | Implementiert |
| Frontend / 3D-Viewer | React 18 + TypeScript + Vite 4 + **Three.js** (direkt, inkl. SpaceMouse WebHID) | Implementiert |
| Kanonisches Modell & Validierung | Pydantic v2 (SI-Basiseinheiten) | Implementiert |
| Schneller Solver | NumPy / SciPy (3D-Timoshenko-Balken, Modal, EC8, Knicken) | Implementiert |
| Rohrdatenbank | YAML-Seeds + SQLite-Export + Firmen-Overlay | Implementiert |

---

## 2. Systemarchitektur & Komponentenübersicht

```mermaid
flowchart TD
    UI["Web-UI (React + TypeScript + Three.js)"]
    API["FastAPI Backend (REST + WebSocket)"]

    subgraph CORE["Core Python Package (pipestress)"]
        CAT["catalog (Rohr-, Werkstoff- & Bodendatenbank)"]
        MOD["model (Kanonisches Datenmodell, SI-Einheiten)"]
        MESH["meshing (Diskretisierung, Bogen-k & SIF)"]
        CODES["codes (EN 13480-3, EN 13941, TGA/EC8, ASME)"]
        OPT["optimizer (Heuristik & Lagerungsoptimierung)"]
        IO["io (IFC, DXF, DWG, Revit-Bridge)"]
    end

    subgraph SOLVERS["Dual Solver Layer (SolverBackend Interface)"]
        LIN["LinearBeamSolver (Python / NumPy / SciPy)"]
        ASTER_ADAPTER["CodeAsterSolver (Adapter & Parser)"]
    end

    subgraph DOCKER["Docker Container (simvia/code_aster:stable)"]
        WORKER["aster-worker (MEDCoupling, .comm, run_aster)"]
        VOL["Shared Volume (job-data: JSON, .med, .comm, CSV)"]
    end

    UI <--> API
    API --> MOD
    API --> CAT
    API --> OPT
    API --> IO
    OPT --> MESH
    OPT --> LIN
    OPT --> CODES
    MOD --> MESH
    MESH --> LIN
    MESH --> ASTER_ADAPTER
    ASTER_ADAPTER <--> VOL
    VOL <--> WORKER
    LIN --> CODES
    ASTER_ADAPTER --> CODES
    CODES --> API
```

### Modulverantwortlichkeiten

| Modul | Verantwortung |
| :--- | :--- |
| `catalog` | Versionierte Rohr-, Werkstoff-, Medien-, Isolierungs- und Bodenkataloge inkl. temperaturabhängiger Interpolation. |
| `model` | Kanonisches Graph-Modell (Knoten, Segmente, Lager, Lastfälle, Kombinationen) als Pydantic-v2-Schemas in SI-Basiseinheiten. |
| `meshing` | Überführung des abstrakten Rohrmodells in ein berechenbares FE-Netz inkl. Bogen-Segmentierung, $k$-Faktoren, SIF-Zuordnung und Feder-/Kontaktelementen. |
| `solvers` | Einheitliches `SolverBackend`-Interface mit `LinearBeamSolver` (Echtzeit/CI/Screening) und `CodeAsterSolver` (nichtlinear, modal, Erdbeben, Boden). |
| `codes` | Normspezifische Spannungs-, Durchbiegungs-, Ermüdungs- und Auslastungsnachweise (EN 13480-3, EN 13941, EC8/SIA 261, ASME B31.3). |
| `optimizer` | Zweistufige Lagerungsgenerierung und -optimierung unter Berücksichtigung von Bestands-Lagern und Verbots-/Kandidatenzonen. |
| `io` | Spätere BIM-/CAD-Schnittstellen (IFC über `IfcOpenShell`, DXF über `ezdxf`, DWG über ODA, Revit-Anbindung). |
| `api` | FastAPI-Schicht für Projektverwaltung, Katalogabfragen, asynchrone Rechenjobs und Ergebnis-Streaming. |
| `frontend` | Interaktive Web-UI mit 3D-Rohrviewer, Verformungs-/Auslastungsplots, Lagerreaktionen und Berichtsausgabe. |

---

## 3. Kanonisches Datenmodell (`pipestress.model`)

> [!IMPORTANT]
> **Einheiten-Konvention:** Innerhalb des gesamten Rechenkerns gelten strikt **SI-Basiseinheiten** (`m`, `N`, `Pa`, `kg`, `s`, `rad`). Temperaturen werden eindeutig in `°C` (bzw. `K` für Temperaturdifferenzen $\Delta T$) geführt. Die Umrechnung in Ingenieureinheiten (`mm`, `MPa`, `kN`, `bar`, `kNm`) erfolgt ausschließlich an den Rändern (UI, Berichte, Import/Export).

```mermaid
erDiagram
    PipingProject ||--o{ Node : "contains"
    PipingProject ||--o{ Segment : "contains"
    PipingProject ||--o{ Support : "contains"
    PipingProject ||--o{ LoadCase : "defines"
    PipingProject ||--o{ LoadCombination : "evaluates"
    Segment }o--|| Node : "start_node / end_node"
    Segment }o--o| PipeSection : "uses"
    Segment }o--o| Material : "uses"
    Segment }o--o| Fluid : "contains"
    Segment }o--o| Insulation : "wrapped_by"
    Segment }o--o| SoilProfile : "embedded_in"
    Support }o--o| Node : "attached_to_node"
    Support }o--o| Segment : "attached_at_s"
    LoadCombination }o--|{ LoadCase : "combines"
```

### Zentrale Entitäten (Pydantic v2)

```python
from typing import Literal
from pydantic import BaseModel, Field

class PipingProject(BaseModel):
    id: str
    name: str
    domain: Literal["plant", "hvac", "district_heating"]
    design_code: Literal["EN13480-3", "EN13941", "EC8_TGA", "ASME_B31.3"]
    ref_temperature_c: float = 20.0
    gravity: tuple[float, float, float] = (0.0, 0.0, -9.80665)

class Node(BaseModel):
    id: str
    coords: tuple[float, float, float]  # [m]
    role: Literal["standard", "nozzle", "tee", "support_candidate"] = "standard"
```

| Entität | Kernfelder & fachliche Besonderheiten |
| :--- | :--- |
| **`Segment`** (discriminated union) | **`StraightPipe`**: gerades Rohr.<br>**`Bend`**: Biegeradius $R$, Typ (`3D`, `5D`, `mitre`), Flexibilitätsfaktor $k$ und SIF $i$ (berechnet oder überschreibbar).<br>**`Tee`**: Abzweig (geschweißt, ausgehalst, Formstück) mit branch/run-SIF.<br>**`Reducer`**: konzentrisch/exzentrisch mit Übergangsgeometrie.<br>**`RigidComponent`**: Armatur, Flansch, Pumpe mit Masse, Schwerpunkt (CoG) und Trägheitstensor.<br>**`Compensator`**: Axial-/Lateral-/Angular-Kompensator mit $6 \times 6$-Steifigkeitsmatrix und druckwirksamer Fläche $A_{\text{eff}}$ (Bourdon-/Druckreaktionskraft). |
| **`Support`** | Befestigung an `node_id` oder parametrisch bei Laufkoordinate `s` ∈ $[0, 1]$ auf einem `segment_id`.<br>**Metadaten:** `source` (`from_model` \| `generated`), `locked: bool` (für Optimierung fixiert).<br>**Typen:** `FixedPoint`, `Sliding`, `Guide`, `AxialStop`, `SpringHanger`, `ConstantHanger`, `Snubber`, `RodHanger`.<br>**6-DOF-Steifigkeit:** pro Freiheitsgrad (`ux, uy, uz, rx, ry, rz`) wählbar zwischen `free`, `rigid`, `spring(k)`, `gap(d)`, `unilateral(+/-)`. Zusätzlich Reibungskoeffizient $\mu$ und zulässige Lagerreaktionen ($F_{\text{adm}}, M_{\text{adm}}$). |
| **`LoadCase`** | **`Gravity`**: Eigengewicht Rohr + Medium + Isolierung + Armaturen.<br>**`Pressure`**: Innendruck $p_i$ [Pa] (inkl. Umfangs-/Längsspannung & Bourdon-Effekt).<br>**`Thermal`**: Betriebstemperatur $T_{\text{op}}$ [°C] (mehrere Betriebszustände, Fernwärme-Vorwärmung $T_{\text{pre}}$).<br>**`SeismicStatic`**: Ersatzlastverfahren nach EC8 / SIA 261 (horizontale/vertikale Beiwerte).<br>**`SeismicResponseSpectrum`**: EC8 Baugrundklasse A–E, Dämpfung $\zeta$, Überlagerung CQC/SRSS.<br>**`Wind`**: Windlast pro Längeneinheit.<br>**`AnchorDisplacement`**: vorgegebene Stutzen- oder Gebäude-Stockwerksverschiebung. |
| **`LoadCombination`** | Lineare oder nichtlineare Überlagerung mit Teilsicherheits-/Kombinationsbeiwerten $\gamma_i, \psi_i$, zugeordnet einer Nachweiskategorie (`sustained`, `occasional`, `expansion`, `operating`, `fatigue`). |

---

## 4. Rohrdatenbank (`pipestress.catalog`)

Die Datenbank folgt einem **Hybrid-Ansatz** aus Nachvollziehbarkeit, Geschwindigkeit und Erweiterbarkeit:
1. **Seed-Daten (Git-versioniert):** Lesbare YAML-/JSON-Dateien im Repository für Standardnormen und reproduzierbare Tests.
2. **Kompilierte SQLite-Datenbank:** Automatischer Build-Schritt erzeugt eine indizierte SQLite-Datei für schnelle Abfragen im Backend und in der UI.
3. **Nutzer-/Firmen-Overlay:** Separate SQLite-/YAML-Schicht für kundenspezifische Sonderrohre, Medien, Isolierungen und Bodenprofile, ohne die Basisdaten zu überschreiben.

### Geplanter Katalog-Umfang

| Kategorie | Normen / Beispiele | Gespeicherte Kennwerte |
| :--- | :--- | :--- |
| **Rohrabmessungen** | **Anlagenbau:** EN 10220 / ISO 4200, ASME B36.10M / B36.19M<br>**Fernwärme:** EN 253 KMR (Mediumrohr, Dämmreihen 1–3, PE-Mantel), **EN 12201 / DIN 8074** (Kalte Fernwärme / Anergie: PE100 / PE100-RC SDR 11 & SDR 17)<br>**TGA:** EN 1057 (Kupfer), DIN 8077/8078 (PP-R), EN 10312 (Edelstahl) | DN/NPS, Außendurchmesser $D_a$, Wanddicke $s$, Korrosions-/Minustoleranz $c_1, c_2$, Querschnittsfläche, $I_y, I_z, I_p, W_y$, Mantelrohr-Durchmesser |
| **Werkstoffe** | P235GH, P265GH, 16Mo3, 1.4301, 1.4404, A106 Gr. B, Kupfer (SF-Cu), **PE100 / PE100-RC** (Kurzzeit- & Langzeit-Kriechmodul $E_{\text{kurz}}$ vs. $E_{\text{lang,50a}}$, hohes $\alpha(T) \approx 1.8 \times 10^{-4}\,\text{K}^{-1}$), PE-HD / PP-R | Temperaturabhängige Kurven (lineare Interpolation): $E(T)$, $\alpha(T)$, $\nu$, $\rho$, $R_{p0.2}(T)$, $R_m(T)$, zulässige Spannung $f(T)$ |
| **Medien** | Wasser (T-abhängige Dichte), Dampf, Glykol-Gemisch, **Anergie-Sole / Glykol-Wasser-Gemisch** ($-10\,^\circ\text{C}$ bis $+40\,^\circ\text{C}$), Thermoöl, Druckluft | $\rho(T)$, Aggregatzustand, Referenztemperatur |
| **Isolierungen** | Mineralwolle, PUR-Hartschaum, Elastomer, Blechmantel | Schichtdicke, Dichte $\rho_{\text{iso}}$, Flächenlast Blechmantel, Leitfähigkeit $\lambda$ |
| **Bodenprofile (EN 13941)** | Sand, Kies, Schluff, Ton (locker bis dicht) | Wichte $\gamma$, Reibungswinkel $\varphi$, Mantelreibung $\mu$, Überdeckungshöhe $H$, Bettungsmodul $k_s$, bilineare/elastisch-plastische Federkennlinien (axial, lateral, vertikal) |

---

## 5. Dual-Solver-Architektur (`uv` + Docker `code_aster`)

Um sowohl **sofortiges Feedback** (UI-Vorschau, CI-Tests ohne Docker, schnelles Optimierungs-Screening) als auch **normgerechte High-Fidelity-Berechnungen** (Reibung, Abheben, Boden-Plastizität, EC8-Antwortspektren) bereitzustellen, abstrahiert `SolverBackend` zwei Rechenkerne:

```mermaid
sequenceDiagram
    participant UI as "Web-UI (Three.js)"
    participant API as "FastAPI Backend"
    participant MESH as "Mesher"
    participant LIN as "LinearBeamSolver (Python)"
    participant VOL as "Shared Volume (job-data)"
    participant WRK as "aster-worker (code_aster Docker)"

    UI->>API: "Modell berechnen (mode: fast | full)"
    API->>MESH: "FE-Netz & Elementeigenschaften erzeugen"
    MESH-->>API: "MeshDTO (Knoten, Elemente, Gruppen, k/SIF)"

    alt "mode == fast (Vorschau / Optimierungs-Screening)"
        API->>LIN: "Statische lineare Lösung"
        LIN-->>API: "DEPL, EFGE, REAC (< 50 ms)"
    else "mode == full (Validierung / Nichtlinear / Erdbeben)"
        API->>VOL: "job.json + model.comm schreiben"
        API->>WRK: "Job einreihen (Queue / HTTP-Signal)"
        WRK->>VOL: "model.med via MEDCoupling erzeugen"
        WRK->>WRK: "run_aster model.export ausführen"
        WRK->>VOL: "CSV/JSON-Tabellen (DEPL, EFGE, REAC, MODES) + .rmed"
        WRK-->>API: "Job abgeschlossen (Status + Logs)"
        API->>VOL: "Ergebnisse einlesen & in ResultSet überführen"
    end

    API-->>UI: "Verschiebungen, Schnittgrößen, Lagerlasten, Nachweise"
```

### Solver 1 — `LinearBeamSolver` (Python / NumPy / SciPy)
- **Formulierung:** 3D-Timoshenko-Balkenelement mit 6 Freiheitsgraden je Knoten (`ux, uy, uz, rx, ry, rz`), Schubkorrekturfaktor $\kappa$ für dünnwandige Rohre.
- **Features:** Bogen-Flexibilitätsfaktor $k$ (reduzierte Biegesteifigkeit), thermische Ersatzlastvektoren, Eigengewicht, Innendruck-Längsspannung, lineare Federlager, statisches Ersatzlast-Erdbeben.
- **Einsatz:** < 50 ms pro Berechnung für automatisierte Unit-/CI-Tests ohne Docker, interaktive Modellierung und tausende Iterationen während der Lagerungsoptimierung.

### Solver 2 — `CodeAsterSolver` (Docker `simvia/code_aster:stable`)
- **Basis-Image:** `simvia/code_aster:stable` (bringt **MUMPS, METIS, SCOTCH, MED und MEDCoupling** direkt vorkonfiguriert mit — umgeht problematische Windows-Builds von `code_aster` und `medfile`).
- **Betriebsmodell:** Persistenter `aster-worker`-Service in `docker-compose.yml` (kein wiederholter Container-Start-Overhead pro Rechenlauf; Kommunikation über gemeinsames Volume `job-data`).
- **Mesh-Erzeugung:** Das Backend übergibt die reine Netz-Topologie als JSON/HDF5; der `aster-worker` erzeugt daraus innerhalb von Linux die `.med`-Datei direkt mit nativem **MEDCoupling**.
- **Element-Strategie:**
  - *Phase 1–2 (Standard):* `POU_D_T` (Timoshenko-Balken) mit Bogen-Steifigkeitskorrektur ($I_{\text{eff}} = I / k$) sowie `DIS_TR` / `DIS_CHOC` für Lager, Reibung ($\mu$), Spalt, einseitiges Abheben und nichtlineare Fernwärme-Bodenfedern.
  - *Ausbaustufe (High-Fidelity):* `TUYAU_3M` / `TUYAU_6M` (spezialisierte Rohrelemente mit Ovalisierung, Wanddickenintegration und Bourdon-Effekt).
- **Rechenarten in `code_aster`:**
  - Linear-statisch: `MECA_STATIQUE`.
  - Nichtlinear-statisch: `STAT_NON_LINE` (Coulomb-Reibung, einseitiges Abheben, elastisch-plastische Bodenfedern mit inkrementeller Lastgeschichte `G + P -> T`).
  - Modalanalyse & Erdbeben: `CALC_MODES` + `COMB_SISM_MODAL` (Antwortspektren nach EC8 mit CQC/SRSS und statischer Korrektur fehlender Modalmasse).
- **Ergebnis-Rückgabe:** Strukturierte Tabellen via `IMPR_TABLE` (`DEPL`, `EFGE_ELNO`, `REAC_NODA`, Modalparameter) als CSV/JSON zurück ins Python-Backend sowie optional `.rmed` für externe Auswertung (z. B. ParaView/Salome).

---

## 6. Normnachweis-Engine (`pipestress.codes`)

Alle Normen implementieren ein gemeinsames Interface:

```python
class CodeChecker(Protocol):
    def evaluate(
        self,
        model: PipingProject,
        results: ResultSet,
    ) -> CodeCheckReport: ...
```

| Norm | Domäne | Geplante Nachweise |
| :--- | :--- | :--- |
| **EN 13480-3** | Anlagenbau | Primärspannungen (Dauerlasten), Primär + außergewöhnliche Lasten (z. B. Erdbeben), Sekundärspannungen aus Wärmedehnung (mit SIF $i$ für Bögen & Abzweige nach Anhang H), alternativer Summennachweis. |
| **ASME B31.3** *(Ausbaustufe)* | Anlagenbau | Dauerlasten $S_L \le S_h$, Dehnspannungsschwingbreite $S_E \le S_A$, außergewöhnliche Lasten $S_{\text{occ}} \le 1.33\,S_h$. |
| **EN 13941** | Fernwärme | Vergleichsspannung (von Mises / Tresca) aus Axial-, Umfangs- und Biegespannung, Bogenfaktoren, Lastspielzahl-/Ermüdungsnachweis, Dehnpolster- und Verschiebungsprüfung. |
| **EN 12201 / DVS 2210-1 / ATV-DVWK-A 127** | Kalte Fernwärme / Anergie (PE100) | Längsspannungen aus Innendruck & Temperatur mit Kurzzeit-/Langzeit-E-Modul (Kriechen), Bodenreibung/Verankerung, sowie Perspektive auf Scheiteldruck-/Beulnachweis. |
| **EN 1998-1 §4.3.5 / SIA 261** | Gebäudetechnik / TGA | Statische Ersatzkräfte für nichttragende Bauteile, Nachweis von Halterungsabständen, zulässiger Durchbiegung und Erdbeben-Aussteifungen. |

---

## 7. Lagerungskonzept & Optimierung (`pipestress.optimizer`)

Das Tool unterstützt sowohl **Bestands-Lager aus dem Modell** (`source="from_model"`, optional mit `locked=True` fixierbar) als auch **Kandidaten- und Verbotszonen** (z. B. Biegeschenkel gezielt freihalten; Lager nur an Decken, Wänden oder Stahlträgern zulassen).

### Zweistufiges Verfahren
1. **Stufe 1 — Ingenieur-Heuristik (Startlösung):**
   - Automatische Vorbelegung über zulässige Stützweiten (Durchbiegung & Eigengewichtsspannung).
   - Geometrische Erkennung von L-, Z- und U-Dehnschenkeln.
   - Sinnvolle Erstplatzierung von Festpunkten (z. B. vor Hauptabzweigen/Stutzen) und Führungen (gegen Ausknicken/Erdbeben).
2. **Stufe 2 — Multi-Level-Optimierung:**
   - Diskrete Suche (Simulated Annealing, Genetischer Algorithmus oder Tabu-Search) über aktive Lagerpositionen und Lagertypen.
   - **Zielfunktion:** Minimierung der Lageranzahl / geschätzten Lagerkosten zuzüglich Straftermen für Auslastung $\eta > 1.0$, überschrittene Stutzenlasten, unzulässige Verformungen oder ungewolltes Abheben.
   - **Multi-Level-Rechenbudget:** Schnelle Bewertung der breiten Kandidatenmenge mit `LinearBeamSolver`; abschließende nichtlineare und dynamische Verifikation der **Top-$K$-Kandidaten** via `CodeAsterSolver`.

---

## 8. BIM-/CAD-Interoperabilität (`pipestress.io` — spätere Ausbaustufe)

| Format | Werkzeug / Ansatz | Import | Export |
| :--- | :--- | :--- | :--- |
| **IFC** | `IfcOpenShell` | Mittellinien aus `IfcPipeSegment`, `IfcPipeFitting`, `IfcValve`, `IfcFlowTerminal` sowie vorhandene Halterungen | Angereicherte PropertySets (Auslastung $\eta$, Lagerlasten) und neu generierte Lagergeometrien |
| **DXF** | `ezdxf` | 3D-Polylinien/Bögen nach Layer-Konvention + Block-Symbole für Lager | Bereinigte Mittellinien, Lagerpositionen & Beschriftungen |
| **DWG** | ODA File Converter CLI | Konvertierung DWG → DXF → `ezdxf`-Importer | Export via DXF → DWG |
| **Revit** | Stufe 1: IFC<br>Stufe 2: Speckle oder leichtgewichtiges Revit-Add-in / pyRevit-Skript | Direkte Synchronisation über die FastAPI-REST-API | Rückschreiben von optimierten Lagern und Berechnungsergebnissen |

---

## 9. Projektstruktur & DevOps (`uv` + `docker-compose.yml`)

### Geplante Monorepo-Struktur

```text
pipe_stress/
├── pyproject.toml                 # Workspace-/Backend-Konfiguration (uv)
├── uv.lock                        # Reproduzierbare Python-Dependencies
├── docker-compose.yml             # Orchestrierung: api, aster-worker, frontend
├── docker/
│   ├── api.Dockerfile             # Python + uv Runtime
│   └── aster-worker.Dockerfile    # Basiert auf simvia/code_aster:stable
├── docs/
│   └── ARCHITECTURE.md            # Freigegebene Architektur-Dokumentation
├── backend/
│   ├── src/
│   │   └── pipestress/
│   │       ├── __init__.py
│   │       ├── catalog/           # YAML/JSON-Seeds, SQLite-Builder, Interpolation
│   │       ├── model/             # Kanonisches Pydantic-Datenmodell
│   │       ├── meshing/           # Netzgenerierung, k-/SIF-Berechnung
│   │       ├── solvers/
│   │       │   ├── base.py        # SolverBackend Protocol
│   │       │   ├── linear_beam.py # NumPy/SciPy 3D-Timoshenko-Solver
│   │       │   └── code_aster.py  # .comm-Generator, Job-Client, Parser
│   │       ├── codes/             # EN 13480-3, EN 13941, EC8/TGA, ASME B31.3
│   │       ├── optimizer/         # Heuristik & Multi-Level-Optimierer
│   │       ├── io/                # IFC, DXF, DWG, Revit-Adapter (später)
│   │       └── api/               # FastAPI Endpoints & WebSocket
│   └── tests/
│       ├── unit/
│       └── benchmarks/            # Analytische & code_aster-Kreuzverifikation
└── frontend/                      # React + TypeScript + Three.js (R3F)
```

### Exemplarische `docker-compose.yml`

```yaml
services:
  api:
    build:
      context: .
      dockerfile: docker/api.Dockerfile
    ports:
      - "8000:8000"
    volumes:
      - job-data:/data/jobs
    environment:
      - ASTER_JOB_DIR=/data/jobs

  aster-worker:
    build:
      context: .
      dockerfile: docker/aster-worker.Dockerfile
    volumes:
      - job-data:/data/jobs
    environment:
      - ASTER_JOB_DIR=/data/jobs

  frontend:
    image: node:22-alpine
    working_dir: /app
    command: npm run dev -- --host
    ports:
      - "5173:5173"
    volumes:
      - ./frontend:/app

volumes:
  job-data:
```

### Typischer `uv`-Workflow (lokal)
```powershell
uv sync                              # Abhängigkeiten aus uv.lock installieren
uv run pytest                        # Unit-Tests & LinearBeamSolver-Benchmarks
uv run uvicorn pipestress.api.app:app --reload
docker compose up -d aster-worker    # code_aster Worker starten
```

---

## 10. Entwicklungs-Roadmap & Verifikationsstrategie

### Phasenplan

| Phase | Fokus | Lieferergebnisse (Meilensteine) |
| :--- | :--- | :--- |
| **Phase 1: MVP Rechenkern & Infra** | **Umgesetzt** | `uv` + Docker-Setup (`simvia/code_aster:stable`), kanonisches Datenmodell, Rohrdatenbank, `LinearBeamSolver`, linearer `CodeAsterSolver` (`POU_D_T` + `MECA_STATIQUE`), Kreuzverifikation. |
| **Phase 2: Normen, Nichtlinearität, Erdbeben & Fernwärme** | **Umgesetzt** | Bogen-$k$ & SIF, **EN 13480-3**, `STAT_NON_LINE` (Reibung, Abheben), `CALC_MODES` + `COMB_SISM_MODAL` (EC8), TGA/EC8/SIA 261, **EN 13941** (KMR & Bodenfedern), **PE100 SDR 11/17**, Druckstoß, An-/Abfahren, Wind/Schnee, Axialkompensator & lineare Knickanalyse (`buckling.py`). |
| **Phase 3: Web-UI & 3D-Viewer** | **Umgesetzt** | React + Three.js 2D/3D-Viewer, Ergebnisplots, Kräfte-Modi (`1: Lastfall` / `2: Ankerkräfte`), Lastfall-Matrix, Lager-Editor, 4-Dübel-Schema, HTML/PDF- & Markdown-Bericht, `Legende`-Modal, 3Dconnexion SpaceMouse (WebHID + 3D-Pivot), 3D-Knickfigur. |
| **Phase 4: Lagerungsoptimierung** | **Umgesetzt** | `pipestress.optimizer` (Heuristik, Stützweiten, Profilreduktion `HEB`/`IPE`/`RACK`, Simulated Annealing, Greedy-Pruning, optionale `code_aster`-Verifikation), `POST /optimize`, `Optimieren`-Modal. |
| **Phase 5: BIM/CAD & Advanced FEA** | Geplant | DXF (`ezdxf`), IFC (`IfcOpenShell`), DWG (ODA File Converter), Revit-Bridge, optional `TUYAU_3M`/`TUYAU_6M` und ASME B31.3. |

### Verifikationsstrategie (Quality Gate)
1. **Analytische Handrechnungen:** Kragarm, beidseitig eingespannter Stab, L- und U-Dehnschenkel unter Eigengewicht, Einzellast und Temperaturdehnung.
2. **Automatisierte Kreuzverifikation:** Bei jedem linearen Benchmark-Fall Abgleich `LinearBeamSolver` vs. `CodeAsterSolver` mit Toleranz **< 0.5 %** für Verschiebungen, Schnittgrößen und Lagerreaktionen.
3. **Referenz-Validierung:** Abgleich ausgewählter `code_aster`-Setup-Templates gegen offizielle Validierungsfälle aus der `code_aster`-Testsuite (`ssll` Balkenstatik, `sdll` Balkendynamik, `ssnl` nichtlineare Balken/Kontakte).
