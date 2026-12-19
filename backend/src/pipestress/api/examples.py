"""Built-in showcase piping projects covering all supported domains and design codes."""

from __future__ import annotations

from pydantic import BaseModel

from pipestress.codes import compute_ec8_seismic_accel_g
from pipestress.model import (
    BendSegment,
    DofRestraints,
    DofSpec,
    GravityLoadCase,
    NodalLoad,
    Node,
    PipingProject,
    PointLoadCase,
    PressureLoadCase,
    SeismicSpectrumLoadCase,
    SeismicStaticLoadCase,
    StartupShutdownLoadCase,
    StraightPipeSegment,
    Support,
    ThermalLoadCase,
    WaterHammerLoadCase,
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


EXAMPLE_PROJECTS: dict[str, PipingProject] = {
    p.id: p
    for p in (
        _build_plant_l_bend(),
        _build_hovgaard_benchmark(),
        _build_anergie_pe100(),
        _build_district_heating_kmr(),
        _build_hvac_seismic(),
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
