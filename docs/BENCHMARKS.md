# Literatur- & Validierungs-Benchmarks für PipeStress

Dieses Dokument fasst die wichtigsten anerkannten Referenzfälle aus der Rohrstatik-Fachliteratur und öffentlichen Validierungssuiten zusammen, gegen die `LinearBeamSolver` und `CodeAsterSolver` (`code_aster 17.4`) verifiziert werden.

---

## 1. Übersicht der Referenzquellen

| Referenz / Literatur | Typ / Umfang | Verifikationsziel | Status in PipeStress |
| :--- | :--- | :--- | :--- |
| **Hovgaard (1935/1937)** / **NUREG/CR-1677 Vol. 1** / **code_aster `SSLL101A`** | Räumliches 3D-Rohrsystem mit zwei 90°-Bögen, beidseitig eingespannt | Thermische Ankerkräfte/-momente, Bogen-Flexibilität ($k$-Faktor), räumliche Torsions-/Biegekopplung | **Implementiert & automatisiert** (`test_hovgaard_benchmark.py`, UI-Beispiel `benchmark_hovgaard_3d`) |
| **M.W. Kellogg — *Design of Piping Systems* (1956)** | Analytische Methode des elastischen Zentrums (2D/3D L-, Z-, U-Dehnschenkel) | Klassische thermische Reaktionskräfte & Dehnschenkel-Nachgiebigkeit | L-Bogen-Gleichgewicht & $k$-Faktor in `test_analytical_benchmarks.py` |
| **A.R.C. Markl — *Piping-Flexibility Analysis* (Trans. ASME Vol. 77, 1955)** | Experimentelle Bogen-/T-Stück-Faktoren ($k$, SIF $i$) & Ermüdungsbasis | Grundlage von EN 13480-3 Anhang H und ASME B31.3 | Formeln $h = tR/r_m^2$, $k = 1.65/h$, $i = 0.9/h^{2/3}$ in `meshing/mesh.py` |
| **ASME B31.3 Appendix S (Example S301 / S302)** | Mehrdimensionales Prozessrohr unter $G, P, T$ | Sustained, Operating, Displacement Stress Range, Stutzenlasten | Geplant (Ausbaustufe ASME B31.3) |
| **NUREG/CR-1677 Vol. 1 & 2 (USNRC / Brookhaven National Lab)** | Modalanalyse & Erdbeben-Antwortspektren (Uniform & Independent Support Motion) | Eigenfrequenzen, Modalmassen, SRSS/CQC-Überlagerung | Modalanalyse + EC8 `COMB_SISM_MODAL` verifiziert gegen `code_aster 17.4` |
| **code_aster Validation Suite (`SSLL101`, `SDLL`, `SSNL`)** | Offizielle EDF/Simvia-Testsuite (im Container `simvia/code_aster:stable` enthalten) | Balkenstatik, Dynamik, nichtlinearer Kontakt/Reibung | `SSLL101A` eingebunden; `DIS_CHOC` & `DIS_ECRO_CINE` live getestet |
| **EN 13941 / AGFW FW 401 & EN 12201 / DVS 2210-1** | Erdverlegte KMR-Fernwärmeleitungen & PE100 SDR 11/17 Anergienetze | Mantelreibung, Bodenfedern, Kriechmodul ($E_{\text{kurz}}$ vs. $E_{\text{lang,50a}}$) | Bodenfedern (`DIS_ECRO_CINE`) & PE100-Normcheck aktiv |
| **Euler-Knickfälle (analytisch)** | Kragstab ($L_{\text{cr}}=2L$), Gelenkstab ($L_{\text{cr}}=L$), beidseitig eingespannt ($L_{\text{cr}}=0.5L$, thermisch `DN100`) | Kritische Knickkraft $N_{\text{cr}}$, Lastfaktor $\lambda_{\text{cr}}$, EN 1993-1-1 §6.3.1 ($\chi$) | **Implementiert & automatisiert** (`test_buckling.py`, Fehler < 1 % bzw. < 2 %) |

---

## 2. Referenzfall im Detail: Hovgaard 3D-Rohrbogen (`NUREG/CR-1677` / `SSLL101A`)

Das Hovgaard-System (ursprünglich W. Hovgaard, *Stresses in Three-Dimensional Pipe Bends*, 1935/1937) gilt als der wichtigste Klassiker zur Verifikation räumlicher Rohrstatik-Software (eingesetzt u. a. in ROHR2, CAESAR II, AutoPIPE, SUPERPIPE und `code_aster SSLL101A`).

### Geometrie & Kennwerte (SI-Basiseinheiten)
- **Außendurchmesser:** $D_a = 0.185115\,\text{m}$ ($7.288\,\text{in}$)
- **Wanddicke:** $t = 0.0061214\,\text{m}$ ($0.241\,\text{in}$)
- **Biegeradius:** $R = 0.922\,\text{m}$
- **E-Modul / Querkontraktion:** $E = 165.8\,\text{GPa}$, $\nu = 0.30$
- **Wärmeausdehnungskoeffizient:** $\alpha = 1.288 \times 10^{-5}\,\text{K}^{-1}$
- **Effektive Dichte (inkl. Inhalt/Dämmung):** $\rho_{\text{eff}} = 13\,404.106\,\text{kg/m}^3$
- **Flexibilitätsfaktor (Bögen `B1`, `B2`):** $k = I / I_{\text{eff}} = 1.377 \times 10^{-5} / 5.887 \times 10^{-6} \approx 2.33905$
- **Thermische Last (`STAT3`):** $T_{\text{ref}} = 0.0\,^\circ\text{C}$, $T_{\text{op}} = 472.22\,^\circ\text{C}$ ($\Delta T = 472.22\,\text{K}$)

### Hauptknoten (`T1`–`T15`, beidseitig starr eingespannt an `T1` und `T15`)

| Knoten | $X$ [m] | $Y$ [m] | $Z$ [m] | Funktion |
| :--- | :---: | :---: | :---: | :--- |
| `T1` | `0.000` | `-2.750` | `-3.690` | Festpunkt (Einspannung) |
| `T3` | `0.000` | `-2.750` | `-0.922` | Beginn Bogen `B1` |
| `T5` | `0.000` | `-1.828` | `0.000` | Ende Bogen `B1` |
| `T9` | `0.000` | `-0.922` | `0.000` | Beginn Bogen `B2` |
| `T11` | `0.922` | `0.000` | `0.000` | Ende Bogen `B2` |
| `T15` | `1.960` | `0.000` | `0.000` | Festpunkt (Einspannung) |

### Offizielle Referenzwerte für Thermik (`STAT3`, `SOURCE_EXTERNE` aus `SSLL101A`)

| Größe | Referenzwert | Einheit |
| :--- | :---: | :---: |
| Knoten `T11` — $u_x$ | `-6.308` | mm |
| Knoten `T11` — $u_y$ | `+1.542` | mm |
| Knoten `T11` — $u_z$ | `+1.931` | mm |
| Einspannung `T1` — $\|F_x\|$, $\|F_y\|$, $\|F_z\|$ | `2.791`, `7.613`, `7.431` | kN |
| Einspannung `T15` — $\|F_x\|$, $\|F_y\|$, $\|F_z\|$ | `2.791`, `7.613`, `7.433` | kN |
| Einspannung `T15` — $\|M_x\|$, $\|M_y\|$, $\|M_z\|$ | `7.052`, `10.460`, `8.862` | kNm |

*(Ausführung der automatisierten Prüfung: `uv run pytest backend/tests/benchmarks/test_hovgaard_benchmark.py -v`.)*
