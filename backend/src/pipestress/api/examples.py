"""Built-in showcase piping projects covering all supported domains and design codes."""

from __future__ import annotations

from pydantic import BaseModel

from pipestress.codes import compute_ec8_seismic_accel_g
from pipestress.model import (
    BendSegment,
    CompensatorSegment,
    DofRestraints,
    DofSpec,
    GravityLoadCase,
    NodalLoad,
    Node,
    PipingProject,
    PointLoadCase,
    PressureLoadCase,
    RigidComponentSegment,
    SeismicSpectrumLoadCase,
    SeismicStaticLoadCase,
    SnowLoadCase,
    StartupShutdownLoadCase,
    StraightPipeSegment,
    Support,
    ThermalLoadCase,
    WaterHammerLoadCase,
    WindLoadCase,
)


class ExampleProjectSummary(BaseModel):
    """Metadata and full canonical model for a showcase example."""

    id: str
    name: str
    domain: str
    design_code: str
    project: PipingProject


def _build_plant_l_bend() -> PipingProject:
    r = 0.1524
    return PipingProject(
        id="plant_l_bend",
        name="Anlagenbau — Dampfleitung DN100 L-Bogen (EN 13480-3)",
        domain="plant",
        design_code="EN13480-3",
        ref_temperature_c=20.0,
        nodes=[
            Node(id="N_A1", coords=(0.0, 0.0, 0.0), role="nozzle"),
            Node(id="N_B1", coords=(4.0, 0.0, 0.0)),
            Node(id="N_B2", coords=(4.0 + r, r, 0.0)),
            Node(id="N_A2", coords=(4.0 + r, 3.5, 0.0), role="nozzle"),
        ],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N_A1",
                end_node_id="N_B1",
                section_id="EN10220_DN100",
                material_id="P235GH",
                fluid_id="steam_saturated",
                insulation_id="mineral_wool_60",
            ),
            BendSegment(
                id="B1",
                start_node_id="N_B1",
                end_node_id="N_B2",
                section_id="EN10220_DN100",
                material_id="P235GH",
                fluid_id="steam_saturated",
                insulation_id="mineral_wool_60",
                radius=r,
                tangent_coords=(4.0 + r, 0.0, 0.0),
            ),
            StraightPipeSegment(
                id="S2",
                start_node_id="N_B2",
                end_node_id="N_A2",
                section_id="EN10220_DN100",
                material_id="P235GH",
                fluid_id="steam_saturated",
                insulation_id="mineral_wool_60",
            ),
        ],
        supports=[
            Support.fixed_point("FIX_1", "N_A1").model_copy(
                update={"allowable_force_n": (25_000.0, 25_000.0, 25_000.0)}
            ),
            Support.fixed_point("FIX_2", "N_A2").model_copy(
                update={"allowable_force_n": (25_000.0, 25_000.0, 25_000.0)}
            ),
            Support(
                id="SLD_1",
                segment_id="S1",
                s=0.5,
                support_type="Sliding",
                restraints=Support.sliding("tmp", "N_A1").restraints,
                allowable_force_n=(10_000.0, 10_000.0, 15_000.0),
            ),
            Support(
                id="GDE_1",
                segment_id="S2",
                s=0.5,
                support_type="Guide",
                restraints=Support.guide("tmp", "N_A1", axial_axis="y").restraints,
                allowable_force_n=(12_000.0, 12_000.0, 12_000.0),
            ),
        ],
        load_cases=[
            GravityLoadCase(id="LC_G", name="Eigengewicht"),
            PressureLoadCase(id="LC_P", name="Innendruck 16 bar", internal_pressure_pa=16.0e5),
            ThermalLoadCase(id="LC_T", name="Betrieb 200 °C", operating_temperature_c=200.0),
            SeismicStaticLoadCase(
                id="LC_EQ", name="Erdbeben 0.25g", accel_g=(0.25, 0.25, 0.0)
            ),
            WaterHammerLoadCase(
                id="LC_WH",
                name="Druckstoß Δp=3.5 bar (DAF 1.5)",
                surge_pressure_pa=3.5e5,
                daf=1.5,
            ),
            StartupShutdownLoadCase(
                id="LC_SU",
                name="An-/Abfahren 20↔200 °C (N=15000)",
                mode="cycle",
                t_min_c=20.0,
                t_max_c=200.0,
                n_cycles=15000,
                radial_temp_gradient_k=20.0,
            ),
        ],
    )


def _build_anergie_pe100() -> PipingProject:
    r = 0.24
    return PipingProject(
        id="anergie_pe100",
        name="Kalte Fernwärme / Anergie — PE100 d160 SDR 11 (EN 12201)",
        domain="district_heating",
        design_code="EN12201_PE100",
        ref_temperature_c=20.0,
        nodes=[
            Node(id="N1", coords=(0.0, 0.0, 0.0), role="nozzle"),
            Node(id="N2", coords=(6.0, 0.0, 0.0)),
            Node(id="N3", coords=(6.0 + r, r, 0.0)),
            Node(id="N4", coords=(6.0 + r, 4.0, 0.0), role="nozzle"),
        ],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="PE100_SDR11_d160",
                material_id="PE100_LONGTERM",
                fluid_id="brine_glycol_25",
                soil_profile_id="sand_medium",
            ),
            BendSegment(
                id="B1",
                start_node_id="N2",
                end_node_id="N3",
                section_id="PE100_SDR11_d160",
                material_id="PE100_LONGTERM",
                fluid_id="brine_glycol_25",
                soil_profile_id="sand_medium",
                radius=r,
                tangent_coords=(6.0 + r, 0.0, 0.0),
            ),
            StraightPipeSegment(
                id="S2",
                start_node_id="N3",
                end_node_id="N4",
                section_id="PE100_SDR11_d160",
                material_id="PE100_LONGTERM",
                fluid_id="brine_glycol_25",
                soil_profile_id="sand_medium",
            ),
        ],
        supports=[
            Support.fixed_point("FIX_1", "N1").model_copy(
                update={"allowable_force_n": (30_000.0, 30_000.0, 30_000.0)}
            ),
            Support.fixed_point("FIX_2", "N4").model_copy(
                update={"allowable_force_n": (30_000.0, 30_000.0, 30_000.0)}
            ),
            Support(
                id="SLD_1",
                segment_id="S1",
                s=0.5,
                support_type="Sliding",
                restraints=Support.sliding("tmp", "N1").restraints,
            ),
            Support(
                id="SLD_2",
                segment_id="S2",
                s=0.5,
                support_type="Sliding",
                restraints=Support.sliding("tmp", "N1").restraints,
            ),
        ],
        load_cases=[
            GravityLoadCase(id="LC_G", name="Eigengewicht + Sole"),
            PressureLoadCase(id="LC_P", name="Innendruck 6 bar", internal_pressure_pa=6.0e5),
            ThermalLoadCase(
                id="LC_T", name="Abkühlung 5 °C (Anergie)", operating_temperature_c=5.0
            ),
        ],
    )


def _build_district_heating_kmr() -> PipingProject:
    r = 0.2286
    return PipingProject(
        id="district_heating_kmr",
        name="Fernwärme — KMR DN150 Z-Dehnschenkel (EN 13941)",
        domain="district_heating",
        design_code="EN13941",
        ref_temperature_c=20.0,
        nodes=[
            Node(id="N1", coords=(0.0, 0.0, 0.0), role="nozzle"),
            Node(id="N2", coords=(6.0, 0.0, 0.0)),
            Node(id="N3", coords=(6.0 + r, r, 0.0)),
            Node(id="N4", coords=(6.0 + r, 3.5, 0.0)),
            Node(id="N5", coords=(6.0 + 2.0 * r, 3.5 + r, 0.0)),
            Node(id="N6", coords=(12.0, 3.5 + r, 0.0), role="nozzle"),
        ],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="KMR_DN150_S1",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="pur_kmr",
                soil_profile_id="sand_medium",
            ),
            BendSegment(
                id="B1",
                start_node_id="N2",
                end_node_id="N3",
                section_id="KMR_DN150_S1",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="pur_kmr",
                radius=r,
                tangent_coords=(6.0 + r, 0.0, 0.0),
            ),
            StraightPipeSegment(
                id="S2",
                start_node_id="N3",
                end_node_id="N4",
                section_id="KMR_DN150_S1",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="pur_kmr",
            ),
            BendSegment(
                id="B2",
                start_node_id="N4",
                end_node_id="N5",
                section_id="KMR_DN150_S1",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="pur_kmr",
                radius=r,
                tangent_coords=(6.0 + r, 3.5 + r, 0.0),
            ),
            StraightPipeSegment(
                id="S3",
                start_node_id="N5",
                end_node_id="N6",
                section_id="KMR_DN150_S1",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="pur_kmr",
                soil_profile_id="sand_medium",
            ),
        ],
        supports=[
            Support.fixed_point("FIX_1", "N1").model_copy(
                update={"allowable_force_n": (50_000.0, 50_000.0, 50_000.0)}
            ),
            Support.fixed_point("FIX_2", "N6").model_copy(
                update={"allowable_force_n": (50_000.0, 50_000.0, 50_000.0)}
            ),
            Support(
                id="GDE_1",
                segment_id="S1",
                s=0.5,
                support_type="Guide",
                restraints=Support.guide("tmp", "N1", axial_axis="x").restraints,
            ),
            Support(
                id="GDE_2",
                segment_id="S3",
                s=0.5,
                support_type="Guide",
                restraints=Support.guide("tmp", "N1", axial_axis="x").restraints,
            ),
        ],
        load_cases=[
            GravityLoadCase(id="LC_G", name="Eigengewicht + Wasser"),
            PressureLoadCase(id="LC_P", name="Innendruck 16 bar", internal_pressure_pa=16.0e5),
            ThermalLoadCase(id="LC_T", name="Vorlauf 110 °C", operating_temperature_c=110.0),
            WaterHammerLoadCase(
                id="LC_WH",
                name="Druckstoß Δv=0.8 m/s (DAF 1.5)",
                delta_velocity_mps=0.8,
                daf=1.5,
            ),
            StartupShutdownLoadCase(
                id="LC_SU",
                name="An-/Abfahren 20↔110 °C (N=10000)",
                mode="cycle",
                t_min_c=20.0,
                t_max_c=110.0,
                n_cycles=10000,
            ),
        ],
    )


def _build_hvac_seismic() -> PipingProject:
    r = 0.1143
    a_eq_g = compute_ec8_seismic_accel_g(
        a_g_mps2=1.6,
        soil_factor_s=1.15,
        importance_gamma_a=1.0,
        behavior_q_a=2.0,
        z_over_h=0.8,
    )
    return PipingProject(
        id="hvac_seismic",
        name="Gebäudetechnik (TGA) — Steigleitung DN80 Erdbeben (EC8 / SIA 261)",
        domain="hvac",
        design_code="EC8_TGA",
        ref_temperature_c=20.0,
        nodes=[
            Node(id="N1", coords=(0.0, 0.0, 0.0), role="nozzle"),
            Node(id="N2", coords=(0.0, 0.0, 3.5)),
            Node(id="N3", coords=(r, 0.0, 3.5 + r)),
            Node(id="N4", coords=(5.0, 0.0, 3.5 + r), role="nozzle"),
        ],
        segments=[
            StraightPipeSegment(
                id="S_RISER",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN80",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="elastomer_25",
            ),
            BendSegment(
                id="B1",
                start_node_id="N2",
                end_node_id="N3",
                section_id="EN10220_DN80",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="elastomer_25",
                radius=r,
                tangent_coords=(0.0, 0.0, 3.5 + r),
            ),
            StraightPipeSegment(
                id="S_RUN",
                start_node_id="N3",
                end_node_id="N4",
                section_id="EN10220_DN80",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="elastomer_25",
            ),
        ],
        supports=[
            Support.fixed_point("FIX_BASE", "N1").model_copy(
                update={"allowable_force_n": (20_000.0, 20_000.0, 20_000.0)}
            ),
            Support.sliding("SLD_END", "N4", vertical_axis="z").model_copy(
                update={"allowable_force_n": (10_000.0, 10_000.0, 10_000.0)}
            ),
            Support(
                id="GDE_RISER",
                segment_id="S_RISER",
                s=0.5,
                support_type="Guide",
                restraints=Support.guide("tmp", "N1", axial_axis="z").restraints,
            ),
            Support(
                id="SPR_RUN",
                segment_id="S_RUN",
                s=0.5,
                support_type="SpringHanger",
                restraints=Support.spring_hanger("tmp", "N4", stiffness=45_000.0).restraints,
            ),
        ],
        load_cases=[
            GravityLoadCase(id="LC_G", name="Eigengewicht + Wasser"),
            PressureLoadCase(id="LC_P", name="Innendruck 6 bar", internal_pressure_pa=6.0e5),
            ThermalLoadCase(id="LC_T", name="Heizung VL 70 °C", operating_temperature_c=70.0),
            SeismicStaticLoadCase(
                id="LC_EQ",
                name=f"EC8 Ersatzlast ({a_eq_g:.2f}g)",
                accel_g=(round(a_eq_g, 4), round(a_eq_g, 4), 0.0),
            ),
            SeismicSpectrumLoadCase(
                id="LC_SPEC",
                name="EC8 Antwortspektrum (CQC)",
                a_g_mps2=1.6,
                soil_class="B",
                damping_ratio=0.05,
                behavior_q=2.0,
                n_modes=8,
                combination_rule="CQC",
                directions=(1.0, 1.0, 0.3),
            ),
        ],
    )


def _build_plant_nonlinear_liftoff() -> PipingProject:
    """Horizontal pipe on anchor + unilateral sliding support with Coulomb friction."""
    return PipingProject(
        id="plant_nonlinear_liftoff",
        name="Anlagenbau — Gleitlager mit Reibung & Abheben (STAT_NON_LINE)",
        domain="plant",
        design_code="EN13480-3",
        ref_temperature_c=20.0,
        nodes=[
            Node(id="N1", coords=(0.0, 0.0, 0.0), role="nozzle"),
            Node(id="N2", coords=(3.0, 0.0, 0.0)),
            Node(id="N3", coords=(6.0, 0.0, 0.0)),
        ],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N1",
                end_node_id="N2",
                section_id="EN10220_DN100",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="mineral_wool_60",
            ),
            StraightPipeSegment(
                id="S2",
                start_node_id="N2",
                end_node_id="N3",
                section_id="EN10220_DN100",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="mineral_wool_60",
            ),
        ],
        supports=[
            Support.fixed_point("FIX_1", "N1").model_copy(
                update={"allowable_force_n": (35_000.0, 20_000.0, 25_000.0)}
            ),
            Support(
                id="SLD_UNI",
                node_id="N3",
                support_type="Sliding",
                restraints=DofRestraints(uz=DofSpec(kind="unilateral", direction="-")),
                friction_mu=0.30,
                allowable_force_n=(5_000.0, 5_000.0, 12_000.0),
            ),
        ],
        load_cases=[
            GravityLoadCase(id="LC_G", name="Eigengewicht + Wasser (Auflager)"),
            PressureLoadCase(id="LC_P", name="Innendruck 10 bar", internal_pressure_pa=10.0e5),
            ThermalLoadCase(id="LC_T", name="Wärme 140 °C", operating_temperature_c=140.0),
            PointLoadCase(
                id="LC_LIFT",
                name="Abheben (+Z Zugkraft)",
                loads=[NodalLoad(node_id="N3", force=(0.0, 0.0, 3500.0))],
            ),
        ],
    )


def _build_hovgaard_benchmark() -> PipingProject:
    """NUREG/CR-1677 Vol. 1 / code_aster SSLL101A Hovgaard 3D pipe bend benchmark."""
    r = 0.922
    k_hov = 1.377e-5 / 5.887e-6  # exact ratio from ssll101a.comm
    return PipingProject(
        id="benchmark_hovgaard_3d",
        name="Benchmark — Hovgaard 3D-Rohrsystem (NUREG/CR-1677 / SSLL101A)",
        domain="plant",
        design_code="EN13480-3",
        ref_temperature_c=0.0,
        gravity=(0.0, 0.0, -9.81),
        nodes=[
            Node(id="T1", coords=(0.0, -2.750, -3.690), role="nozzle"),
            Node(id="T3", coords=(0.0, -2.750, -0.922)),
            Node(id="T5", coords=(0.0, -1.828, 0.0)),
            Node(id="T9", coords=(0.0, -0.922, 0.0)),
            Node(id="T11", coords=(0.922, 0.0, 0.0)),
            Node(id="T15", coords=(1.960, 0.0, 0.0), role="nozzle"),
        ],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="T1",
                end_node_id="T3",
                section_id="HOVGAARD_7IN",
                material_id="HOVGAARD_MAT",
            ),
            BendSegment(
                id="B1",
                start_node_id="T3",
                end_node_id="T5",
                section_id="HOVGAARD_7IN",
                material_id="HOVGAARD_MAT",
                radius=r,
                tangent_coords=(0.0, -2.750, 0.0),
                flexibility_factor_override=k_hov,
            ),
            StraightPipeSegment(
                id="S2",
                start_node_id="T5",
                end_node_id="T9",
                section_id="HOVGAARD_7IN",
                material_id="HOVGAARD_MAT",
            ),
            BendSegment(
                id="B2",
                start_node_id="T9",
                end_node_id="T11",
                section_id="HOVGAARD_7IN",
                material_id="HOVGAARD_MAT",
                radius=r,
                tangent_coords=(0.0, 0.0, 0.0),
                flexibility_factor_override=k_hov,
            ),
            StraightPipeSegment(
                id="S3",
                start_node_id="T11",
                end_node_id="T15",
                section_id="HOVGAARD_7IN",
                material_id="HOVGAARD_MAT",
            ),
        ],
        supports=[
            Support.fixed_point("FIX_T1", "T1"),
            Support.fixed_point("FIX_T15", "T15"),
        ],
        load_cases=[
            GravityLoadCase(id="LC_G", name="Eigengewicht (STAT1)"),
            ThermalLoadCase(
                id="LC_T",
                name="Thermik ΔT=472.22 K (STAT3)",
                operating_temperature_c=472.22,
                ref_temperature_c=0.0,
            ),
        ],
    )


def _build_tga_trapeze_rack() -> PipingProject:
    """3-tier ceiling-suspended TGA trapeze installation rack (Hilti MT / Sikla style)."""
    nodes: list[Node] = []
    segments: list[StraightPipeSegment | RigidComponentSegment] = []
    supports: list[Support] = []

    x_frames = (0.5, 3.0, 5.5)
    x_stations = (0.0, *x_frames, 6.0)
    z_ceil, z_t1, z_t2, z_t3 = 2.60, 2.00, 1.40, 0.90
    y_l, y_r = -0.75, 0.75

    pipe_specs: list[tuple[str, float, float, str, str, str, str]] = [
        ("P1_VL", -0.35, 2.16, "EN10220_DN150", "P235GH", "water", "mineral_wool_60"),
        ("P2_RL", 0.35, 2.16, "EN10220_DN150", "P235GH", "water", "mineral_wool_60"),
        ("P3_KVL", -0.35, 1.52, "EN10220_DN80", "P235GH", "glycol_30", "elastomer_25"),
        ("P4_KRL", 0.00, 1.52, "EN10220_DN80", "P235GH", "glycol_30", "elastomer_25"),
        ("P5_WW", 0.35, 1.52, "EN10220_DN50", "1.4301", "water", "elastomer_25"),
        ("P6_TW", -0.25, 0.98, "INOX_DN50", "1.4301", "water", "elastomer_25"),
        ("P7_ZIRK", 0.25, 0.98, "CU_42x1.5", "Cu-DHP", "water", "elastomer_25"),
    ]

    def _add_rack_beam(seg_id: str, n1: str, n2: str, sec_id: str) -> None:
        segments.append(
            StraightPipeSegment(
                id=seg_id,
                start_node_id=n1,
                end_node_id=n2,
                section_id=sec_id,
                material_id="S235JR_RACK",
            )
        )

    # Create 7 continuous parallel pipe runs along +X
    for p_id, py, pz, sec_id, mat_id, fluid_id, ins_id in pipe_specs:
        for idx, x in enumerate(x_stations):
            role = "nozzle" if idx in (0, len(x_stations) - 1) else "standard"
            nodes.append(Node(id=f"{p_id}_{idx}", coords=(x, py, pz), role=role))
        for idx in range(len(x_stations) - 1):
            segments.append(
                StraightPipeSegment(
                    id=f"SEG_{p_id}_{idx}",
                    start_node_id=f"{p_id}_{idx}",
                    end_node_id=f"{p_id}_{idx + 1}",
                    section_id=sec_id,
                    material_id=mat_id,
                    fluid_id=fluid_id,
                    insulation_id=ins_id,
                )
            )

    # Create 3 multi-tier trapeze frames anchored to the ceiling
    for f_num, xf in enumerate(x_frames, start=1):
        st_idx = f_num  # matches x_stations index (1, 2, 3)
        fp = f"F{f_num}"

        # Ceiling anchor nodes
        n_cl, n_cr = f"{fp}_CEIL_L", f"{fp}_CEIL_R"
        nodes.append(Node(id=n_cl, coords=(xf, y_l, z_ceil), role="nozzle"))
        nodes.append(Node(id=n_cr, coords=(xf, y_r, z_ceil), role="nozzle"))
        supports.append(
            Support.fixed_point(f"ANC_{fp}_L", n_cl).model_copy(
                update={"allowable_force_n": (15_000.0, 15_000.0, 20_000.0)}
            )
        )
        supports.append(
            Support.fixed_point(f"ANC_{fp}_R", n_cr).model_copy(
                update={"allowable_force_n": (15_000.0, 15_000.0, 20_000.0)}
            )
        )

        # Tier 1 crossbar (z = 2.00 m) supporting P1_VL & P2_RL
        t1_nodes = [
            (f"{fp}_T1_L", y_l),
            (f"{fp}_T1_P1", -0.35),
            (f"{fp}_T1_P2", 0.35),
            (f"{fp}_T1_R", y_r),
        ]
        for nid, ny in t1_nodes:
            nodes.append(Node(id=nid, coords=(xf, ny, z_t1)))
        _add_rack_beam(f"RK_{fp}_POST_L1", n_cl, f"{fp}_T1_L", "RACK_MT80")
        _add_rack_beam(f"RK_{fp}_POST_R1", n_cr, f"{fp}_T1_R", "RACK_MT80")
        for i in range(len(t1_nodes) - 1):
            _add_rack_beam(f"RK_{fp}_T1_{i}", t1_nodes[i][0], t1_nodes[i + 1][0], "RACK_MT80")
        _add_rack_beam(f"RK_{fp}_SHOE_P1", f"{fp}_T1_P1", f"P1_VL_{st_idx}", "RACK_MT41")
        _add_rack_beam(f"RK_{fp}_SHOE_P2", f"{fp}_T1_P2", f"P2_RL_{st_idx}", "RACK_MT41")

        # Tier 2 crossbar (z = 1.40 m) supporting P3_KVL, P4_KRL, P5_WW
        t2_nodes = [
            (f"{fp}_T2_L", y_l),
            (f"{fp}_T2_SL", -0.50),
            (f"{fp}_T2_P3", -0.35),
            (f"{fp}_T2_P4", 0.00),
            (f"{fp}_T2_P5", 0.35),
            (f"{fp}_T2_SR", 0.50),
            (f"{fp}_T2_R", y_r),
        ]
        for nid, ny in t2_nodes:
            nodes.append(Node(id=nid, coords=(xf, ny, z_t2)))
        _add_rack_beam(f"RK_{fp}_POST_L2", f"{fp}_T1_L", f"{fp}_T2_L", "RACK_MT80")
        _add_rack_beam(f"RK_{fp}_POST_R2", f"{fp}_T1_R", f"{fp}_T2_R", "RACK_MT80")
        for i in range(len(t2_nodes) - 1):
            _add_rack_beam(f"RK_{fp}_T2_{i}", t2_nodes[i][0], t2_nodes[i + 1][0], "RACK_MT80")
        _add_rack_beam(f"RK_{fp}_SHOE_P3", f"{fp}_T2_P3", f"P3_KVL_{st_idx}", "RACK_MT41")
        _add_rack_beam(f"RK_{fp}_SHOE_P4", f"{fp}_T2_P4", f"P4_KRL_{st_idx}", "RACK_MT41")
        _add_rack_beam(f"RK_{fp}_SHOE_P5", f"{fp}_T2_P5", f"P5_WW_{st_idx}", "RACK_MT41")

        # Tier 3 suspended sub-trapeze (z = 0.90 m) supporting P6_TW, P7_ZIRK + duct load
        t3_nodes = [
            (f"{fp}_T3_L", -0.50),
            (f"{fp}_T3_P6", -0.25),
            (f"{fp}_T3_MID", 0.00),
            (f"{fp}_T3_P7", 0.25),
            (f"{fp}_T3_R", 0.50),
        ]
        for nid, ny in t3_nodes:
            nodes.append(Node(id=nid, coords=(xf, ny, z_t3)))
        _add_rack_beam(f"RK_{fp}_SUB_L", f"{fp}_T2_SL", f"{fp}_T3_L", "RACK_MT41")
        _add_rack_beam(f"RK_{fp}_SUB_R", f"{fp}_T2_SR", f"{fp}_T3_R", "RACK_MT41")
        _add_rack_beam(f"RK_{fp}_T3_0", f"{fp}_T3_L", f"{fp}_T3_P6", "RACK_MT41")
        _add_rack_beam(f"RK_{fp}_T3_1", f"{fp}_T3_P6", f"{fp}_T3_MID", "RACK_MT41")
        # Right half carries lumped ventilation duct weight (35 kg total per frame)
        for seg_idx, (na, nb) in enumerate(
            ((f"{fp}_T3_MID", f"{fp}_T3_P7"), (f"{fp}_T3_P7", f"{fp}_T3_R"))
        ):
            segments.append(
                RigidComponentSegment(
                    id=f"RK_{fp}_DUCT_{seg_idx}",
                    start_node_id=na,
                    end_node_id=nb,
                    section_id="RACK_MT41",
                    material_id="S235JR_RACK",
                    mass_kg=17.5,
                    stiffness_multiplier=1.0,
                )
            )
        _add_rack_beam(f"RK_{fp}_SHOE_P6", f"{fp}_T3_P6", f"P6_TW_{st_idx}", "RACK_MT41")
        _add_rack_beam(f"RK_{fp}_SHOE_P7", f"{fp}_T3_P7", f"P7_ZIRK_{st_idx}", "RACK_MT41")

    a_eq_g = compute_ec8_seismic_accel_g(
        a_g_mps2=1.6,
        soil_factor_s=1.15,
        importance_gamma_a=1.0,
        behavior_q_a=2.0,
        z_over_h=0.8,
    )
    return PipingProject(
        id="tga_trapeze_rack",
        name="Gebäudetechnik (TGA) — Mehrstöckige Decken-Rohrtrasse (Sammelhalterung / EC8)",
        domain="hvac",
        design_code="EC8_TGA",
        ref_temperature_c=20.0,
        nodes=nodes,
        segments=segments,
        supports=supports,
        load_cases=[
            GravityLoadCase(id="LC_G", name="Eigengewicht (7 Rohre + Kanal + Trasse)"),
            PressureLoadCase(id="LC_P", name="Innendruck 6 bar", internal_pressure_pa=6.0e5),
            ThermalLoadCase(id="LC_T", name="Betrieb 65 °C", operating_temperature_c=65.0),
            SeismicStaticLoadCase(
                id="LC_EQ",
                name=f"EC8 Ersatzlast ({a_eq_g:.2f}g)",
                accel_g=(round(a_eq_g, 4), round(a_eq_g, 4), 0.0),
            ),
            SeismicSpectrumLoadCase(
                id="LC_SPEC",
                name="EC8 Antwortspektrum (CQC)",
                a_g_mps2=1.6,
                soil_class="B",
                damping_ratio=0.05,
                behavior_q=2.0,
                n_modes=8,
                combination_rule="CQC",
                directions=(1.0, 1.0, 0.3),
            ),
            WaterHammerLoadCase(
                id="LC_WH",
                name="Druckstoß Δp=2.5 bar (DAF 1.5)",
                surge_pressure_pa=2.5e5,
                daf=1.5,
            ),
        ],
    )


def _build_crane_runway_3t() -> PipingProject:
    """3t monorail crane runway (HEB 200 main beam + HEB 160 ceiling brackets + anchor plates)."""
    a_eq_g = compute_ec8_seismic_accel_g(
        a_g_mps2=1.6,
        soil_factor_s=1.15,
        importance_gamma_a=1.0,
        behavior_q_a=2.0,
        z_over_h=0.8,
    )
    return PipingProject(
        id="crane_runway_3t",
        name="Anlagenbau / TGA — 3t Einschienen-Kranbahn (HEB 200 & Decken-Ankerplatten)",
        domain="hvac",
        design_code="EC8_TGA",
        ref_temperature_c=20.0,
        nodes=[
            Node(id="N_CEIL_L", coords=(0.0, 0.0, 3.20), role="nozzle"),
            Node(id="N_CEIL_R", coords=(6.0, 0.0, 3.20), role="nozzle"),
            Node(id="N_B0", coords=(0.0, 0.0, 2.80)),
            Node(id="N_B1", coords=(1.0, 0.0, 2.80)),
            Node(id="N_B2", coords=(3.0, 0.0, 2.80)),
            Node(id="N_B3", coords=(5.0, 0.0, 2.80)),
            Node(id="N_B4", coords=(6.0, 0.0, 2.80)),
        ],
        segments=[
            StraightPipeSegment(
                id="BRK_L",
                start_node_id="N_CEIL_L",
                end_node_id="N_B0",
                section_id="HEB_160",
                material_id="S235JR_RACK",
            ),
            StraightPipeSegment(
                id="BRK_R",
                start_node_id="N_CEIL_R",
                end_node_id="N_B4",
                section_id="HEB_160",
                material_id="S235JR_RACK",
            ),
            StraightPipeSegment(
                id="CR_B0",
                start_node_id="N_B0",
                end_node_id="N_B1",
                section_id="HEB_200",
                material_id="S235JR_RACK",
            ),
            StraightPipeSegment(
                id="CR_B1",
                start_node_id="N_B1",
                end_node_id="N_B2",
                section_id="HEB_200",
                material_id="S235JR_RACK",
            ),
            StraightPipeSegment(
                id="CR_B2",
                start_node_id="N_B2",
                end_node_id="N_B3",
                section_id="HEB_200",
                material_id="S235JR_RACK",
            ),
            StraightPipeSegment(
                id="CR_B3",
                start_node_id="N_B3",
                end_node_id="N_B4",
                section_id="HEB_200",
                material_id="S235JR_RACK",
            ),
        ],
        supports=[
            Support.fixed_point("ANC_L", "N_CEIL_L").model_copy(
                update={"allowable_force_n": (55_000.0, 25_000.0, 45_000.0)}
            ),
            Support.fixed_point("ANC_R", "N_CEIL_R").model_copy(
                update={"allowable_force_n": (55_000.0, 25_000.0, 45_000.0)}
            ),
        ],
        load_cases=[
            GravityLoadCase(id="LC_G", name="Eigengewicht Kranbahn"),
            PointLoadCase(
                id="LC_HOIST_MID",
                name="Hublast 3t Feldmitte (φ=1.15, 34.5 kN)",
                loads=[NodalLoad(node_id="N_B2", force=(0.0, 3_450.0, -34_500.0))],
            ),
            PointLoadCase(
                id="LC_HOIST_END",
                name="Hublast 3t Ankerbereich (maßg. ANC_L)",
                loads=[NodalLoad(node_id="N_B1", force=(0.0, 3_450.0, -34_500.0))],
            ),
            PointLoadCase(
                id="LC_BRAKE",
                name="Brems- & Schräglauflast (5.2 kN längs)",
                loads=[NodalLoad(node_id="N_B2", force=(5_200.0, 3_450.0, -30_000.0))],
            ),
            SeismicStaticLoadCase(
                id="LC_EQ",
                name=f"EC8 Ersatzlast ({a_eq_g:.2f}g)",
                accel_g=(round(a_eq_g, 4), round(a_eq_g, 4), 0.0),
            ),
        ],
    )


def _build_pump_nozzle_skid() -> PipingProject:
    """API 610 / ISO 5199 pump discharge riser with expansion loop and nozzle limits."""
    r = 0.2286
    return PipingProject(
        id="pump_nozzle_skid",
        name="Anlagenbau — Pumpenstutzen DN150 (API 610 / ISO 5199)",
        domain="plant",
        design_code="EN13480-3",
        ref_temperature_c=20.0,
        nodes=[
            Node(id="N_NOZ", coords=(0.0, 0.0, 0.60), role="nozzle"),
            Node(id="N_1", coords=(0.0, 0.0, 2.20 - r)),
            Node(id="N_2", coords=(r, 0.0, 2.20)),
            Node(id="N_3", coords=(3.20 - r, 0.0, 2.20)),
            Node(id="N_4", coords=(3.20, r, 2.20)),
            Node(id="N_HDR", coords=(3.20, 2.80, 2.20), role="nozzle"),
        ],
        segments=[
            StraightPipeSegment(
                id="S_RISER",
                start_node_id="N_NOZ",
                end_node_id="N_1",
                section_id="EN10220_DN150",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="mineral_wool_60",
            ),
            BendSegment(
                id="B_TOP",
                start_node_id="N_1",
                end_node_id="N_2",
                section_id="EN10220_DN150",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="mineral_wool_60",
                radius=r,
                tangent_coords=(0.0, 0.0, 2.20),
            ),
            StraightPipeSegment(
                id="S_RUN",
                start_node_id="N_2",
                end_node_id="N_3",
                section_id="EN10220_DN150",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="mineral_wool_60",
            ),
            BendSegment(
                id="B_HORIZ",
                start_node_id="N_3",
                end_node_id="N_4",
                section_id="EN10220_DN150",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="mineral_wool_60",
                radius=r,
                tangent_coords=(3.20, 0.0, 2.20),
            ),
            StraightPipeSegment(
                id="S_HDR",
                start_node_id="N_4",
                end_node_id="N_HDR",
                section_id="EN10220_DN150",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="mineral_wool_60",
            ),
        ],
        supports=[
            Support.fixed_point("NOZ_API610", "N_NOZ").model_copy(
                update={
                    "allowable_force_n": (7_000.0, 5_600.0, 8_500.0),
                    "allowable_moment_nm": (4_200.0, 3_200.0, 3_200.0),
                }
            ),
            Support.fixed_point("FIX_HDR", "N_HDR").model_copy(
                update={"allowable_force_n": (25_000.0, 25_000.0, 25_000.0)}
            ),
            Support(
                id="SPR_1",
                segment_id="S_RUN",
                s=0.45,
                support_type="SpringHanger",
                restraints=Support.spring_hanger("tmp", "N_NOZ", stiffness=35_000.0).restraints,
            ),
            Support(
                id="GDE_1",
                segment_id="S_HDR",
                s=0.4,
                support_type="Guide",
                restraints=Support.guide("tmp", "N_HDR", axial_axis="y").restraints,
            ),
        ],
        load_cases=[
            GravityLoadCase(id="LC_G", name="Eigengewicht + Wasser"),
            PressureLoadCase(id="LC_P", name="Innendruck 10 bar", internal_pressure_pa=10.0e5),
            ThermalLoadCase(id="LC_T", name="Betrieb 85 °C", operating_temperature_c=85.0),
            WaterHammerLoadCase(
                id="LC_WH",
                name="Druckstoß Δp=3.0 bar (DAF 1.5)",
                surge_pressure_pa=3.0e5,
                daf=1.5,
            ),
            SeismicStaticLoadCase(
                id="LC_EQ", name="Erdbeben 0.20g", accel_g=(0.20, 0.20, 0.0)
            ),
        ],
    )


def _build_rooftop_chiller_frame() -> PipingProject:
    """Rooftop dry-cooler / chiller steel frame (HEB 180/160) with Wind, Snow & EC8."""
    a_eq_g = compute_ec8_seismic_accel_g(
        a_g_mps2=1.6,
        soil_factor_s=1.15,
        importance_gamma_a=1.0,
        behavior_q_a=2.0,
        z_over_h=1.0,
    )
    lx, ly, z_top = 3.60, 1.80, 0.80
    nodes = [
        # 4 roof pedestal anchor nodes
        Node(id="N_B_FL", coords=(0.0, 0.0, 0.0), role="nozzle"),
        Node(id="N_B_FR", coords=(lx, 0.0, 0.0), role="nozzle"),
        Node(id="N_B_RL", coords=(0.0, ly, 0.0), role="nozzle"),
        Node(id="N_B_RR", coords=(lx, ly, 0.0), role="nozzle"),
        # 4 top frame corner nodes + 2 midpoints
        Node(id="N_T_FL", coords=(0.0, 0.0, z_top)),
        Node(id="N_T_FM", coords=(lx * 0.5, 0.0, z_top)),
        Node(id="N_T_FR", coords=(lx, 0.0, z_top)),
        Node(id="N_T_RL", coords=(0.0, ly, z_top)),
        Node(id="N_T_RM", coords=(lx * 0.5, ly, z_top)),
        Node(id="N_T_RR", coords=(lx, ly, z_top)),
    ]

    def _beam(sid: str, a: str, b: str, sec: str, mass_kg: float = 0.0):
        if mass_kg > 0.0:
            return RigidComponentSegment(
                id=sid,
                start_node_id=a,
                end_node_id=b,
                section_id=sec,
                material_id="S235JR_RACK",
                mass_kg=mass_kg,
                stiffness_multiplier=1.0,
            )
        return StraightPipeSegment(
            id=sid, start_node_id=a, end_node_id=b, section_id=sec, material_id="S235JR_RACK"
        )

    segments = [
        # 4 short HEB 160 roof columns
        _beam("COL_FL", "N_B_FL", "N_T_FL", "HEB_160"),
        _beam("COL_FR", "N_B_FR", "N_T_FR", "HEB_160"),
        _beam("COL_RL", "N_B_RL", "N_T_RL", "HEB_160"),
        _beam("COL_RR", "N_B_RR", "N_T_RR", "HEB_160"),
        # Longitudinal HEB 180 main girders carrying 2.2 t chiller (4 x 550 kg)
        _beam("GRD_F1", "N_T_FL", "N_T_FM", "HEB_180", mass_kg=550.0),
        _beam("GRD_F2", "N_T_FM", "N_T_FR", "HEB_180", mass_kg=550.0),
        _beam("GRD_R1", "N_T_RL", "N_T_RM", "HEB_180", mass_kg=550.0),
        _beam("GRD_R2", "N_T_RM", "N_T_RR", "HEB_180", mass_kg=550.0),
        # Transverse HEB 160 crossbeams
        _beam("XBM_L", "N_T_FL", "N_T_RL", "HEB_160"),
        _beam("XBM_M", "N_T_FM", "N_T_RM", "HEB_160"),
        _beam("XBM_R", "N_T_FR", "N_T_RR", "HEB_160"),
    ]
    supports = [
        Support.fixed_point("FIX_FL", "N_B_FL").model_copy(
            update={"allowable_force_n": (20_000.0, 20_000.0, 35_000.0)}
        ),
        Support.fixed_point("FIX_FR", "N_B_FR").model_copy(
            update={"allowable_force_n": (20_000.0, 20_000.0, 35_000.0)}
        ),
        Support.fixed_point("FIX_RL", "N_B_RL").model_copy(
            update={"allowable_force_n": (20_000.0, 20_000.0, 35_000.0)}
        ),
        Support.fixed_point("FIX_RR", "N_B_RR").model_copy(
            update={"allowable_force_n": (20_000.0, 20_000.0, 35_000.0)}
        ),
    ]
    return PipingProject(
        id="rooftop_chiller_frame",
        name="TGA Dachaufstellung — Rückkühler-Rahmen (Wind, Schnee & EC8)",
        domain="hvac",
        design_code="EC8_TGA",
        ref_temperature_c=20.0,
        nodes=nodes,
        segments=segments,
        supports=supports,
        load_cases=[
            GravityLoadCase(id="LC_G", name="Eigengewicht + Rückkühler 2.2 t"),
            SnowLoadCase(
                id="LC_SNOW",
                name="Schneelast s_k = 2.0 kN/m²",
                snow_load_pa=2_000.0,
                tributary_width_m=0.6,
            ),
            WindLoadCase(
                id="LC_WIND_X",
                name="Wind +X (q_p = 0.95 kN/m²)",
                dynamic_pressure_pa=950.0,
                drag_coeff=1.2,
                direction=(1.0, 0.0, 0.0),
                projected_height_m=1.4,
            ),
            WindLoadCase(
                id="LC_WIND_Y",
                name="Wind +Y (q_p = 0.95 kN/m²)",
                dynamic_pressure_pa=950.0,
                drag_coeff=1.2,
                direction=(0.0, 1.0, 0.0),
                projected_height_m=1.4,
            ),
            SeismicStaticLoadCase(
                id="LC_EQ",
                name=f"EC8 Dach z/H=1.0 ({a_eq_g:.2f}g)",
                accel_g=(round(a_eq_g, 4), round(a_eq_g, 4), 0.0),
            ),
        ],
    )


def _build_chiller_compensator_header() -> PipingProject:
    """10 m DN150 header with axial bellows compensator and pressure-thrust anchors."""
    return PipingProject(
        id="chiller_compensator_header",
        name="Wärmepumpe / Kälte — Sammeltrasse DN150 mit Axialkompensator",
        domain="plant",
        design_code="EN13480-3",
        ref_temperature_c=20.0,
        nodes=[
            Node(id="N_A1", coords=(0.0, 0.0, 0.0), role="nozzle"),
            Node(id="N_G1", coords=(2.5, 0.0, 0.0)),
            Node(id="N_C1", coords=(4.85, 0.0, 0.0)),
            Node(id="N_C2", coords=(5.15, 0.0, 0.0)),
            Node(id="N_G2", coords=(7.5, 0.0, 0.0)),
            Node(id="N_A2", coords=(10.0, 0.0, 0.0), role="nozzle"),
        ],
        segments=[
            StraightPipeSegment(
                id="S1",
                start_node_id="N_A1",
                end_node_id="N_G1",
                section_id="EN10220_DN150",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="mineral_wool_60",
            ),
            StraightPipeSegment(
                id="S2",
                start_node_id="N_G1",
                end_node_id="N_C1",
                section_id="EN10220_DN150",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="mineral_wool_60",
            ),
            CompensatorSegment(
                id="COMP_1",
                start_node_id="N_C1",
                end_node_id="N_C2",
                section_id="EN10220_DN150",
                material_id="1.4301",
                fluid_id="water",
                axial_stiffness=120_000.0,
                lateral_stiffness=800_000.0,
                angular_stiffness=15_000.0,
                effective_area_m2=0.0240,
            ),
            StraightPipeSegment(
                id="S3",
                start_node_id="N_C2",
                end_node_id="N_G2",
                section_id="EN10220_DN150",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="mineral_wool_60",
            ),
            StraightPipeSegment(
                id="S4",
                start_node_id="N_G2",
                end_node_id="N_A2",
                section_id="EN10220_DN150",
                material_id="P235GH",
                fluid_id="water",
                insulation_id="mineral_wool_60",
            ),
        ],
        supports=[
            Support.fixed_point("FIX_1", "N_A1").model_copy(
                update={"allowable_force_n": (65_000.0, 20_000.0, 25_000.0)}
            ),
            Support.fixed_point("FIX_2", "N_A2").model_copy(
                update={"allowable_force_n": (65_000.0, 20_000.0, 25_000.0)}
            ),
            Support.guide("GDE_1", "N_G1", axial_axis="x"),
            Support.guide("GDE_2", "N_G2", axial_axis="x"),
            Support(
                id="SLD_1",
                segment_id="S2",
                s=0.6,
                support_type="Sliding",
                restraints=Support.sliding("tmp", "N_A1").restraints,
            ),
            Support(
                id="SLD_2",
                segment_id="S3",
                s=0.4,
                support_type="Sliding",
                restraints=Support.sliding("tmp", "N_A2").restraints,
            ),
        ],
        load_cases=[
            GravityLoadCase(id="LC_G", name="Eigengewicht + Wasser"),
            PressureLoadCase(
                id="LC_P",
                name="Innendruck 16 bar (Pressure Thrust 38.4 kN)",
                internal_pressure_pa=16.0e5,
            ),
            ThermalLoadCase(
                id="LC_T", name="Betrieb 90 °C (von Balg aufgenommen)", operating_temperature_c=90.0
            ),
            WaterHammerLoadCase(
                id="LC_WH",
                name="Druckstoß Δp=3.0 bar (DAF 1.5)",
                surge_pressure_pa=3.0e5,
                daf=1.5,
            ),
        ],
    )


EXAMPLE_PROJECTS: dict[str, PipingProject] = {
    p.id: p
    for p in (
        _build_plant_l_bend(),
        _build_hovgaard_benchmark(),
        _build_anergie_pe100(),
        _build_district_heating_kmr(),
        _build_hvac_seismic(),
        _build_tga_trapeze_rack(),
        _build_crane_runway_3t(),
        _build_pump_nozzle_skid(),
        _build_rooftop_chiller_frame(),
        _build_chiller_compensator_header(),
        _build_plant_nonlinear_liftoff(),
    )
}


def get_example_projects() -> list[ExampleProjectSummary]:
    return [
        ExampleProjectSummary(
            id=p.id,
            name=p.name,
            domain=p.domain,
            design_code=p.design_code,
            project=p,
        )
        for p in EXAMPLE_PROJECTS.values()
    ]
