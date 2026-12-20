export interface HealthResponse {
  status: string;
  version: string;
  catalog_sections: number;
  aster_worker_reachable: boolean;
}

export interface PipeSection {
  id: string;
  standard: string;
  nominal_size: string;
  domain: string;
  outer_diameter_m: number;
  wall_thickness_m: number;
  casing_outer_diameter_m?: number | null;
}

export interface Material {
  id: string;
  standard: string;
  description: string;
  density_kg_m3: number;
  poisson: number;
}

export interface PipingNode {
  id: string;
  coords: [number, number, number];
  role?: string;
}

export interface PipingSegment {
  kind: "straight" | "bend" | "rigid" | "compensator";
  id: string;
  start_node_id: string;
  end_node_id: string;
  section_id: string;
  material_id: string;
  fluid_id?: string | null;
  insulation_id?: string | null;
  soil_profile_id?: string | null;
  radius?: number;
  tangent_coords?: [number, number, number] | null;
  center_coords?: [number, number, number] | null;
}

export interface DofSpec {
  kind: "free" | "rigid" | "spring" | "gap" | "unilateral";
  stiffness?: number | null;
  gap?: number | null;
  direction?: "+" | "-" | null;
}

export interface DofRestraints {
  ux: DofSpec;
  uy: DofSpec;
  uz: DofSpec;
  rx: DofSpec;
  ry: DofSpec;
  rz: DofSpec;
}

export interface LoadCase {
  kind:
    | "gravity"
    | "pressure"
    | "thermal"
    | "seismic_static"
    | "seismic_spectrum"
    | "point_load"
    | "water_hammer"
    | "startup_shutdown"
    | "wind"
    | "snow";
  id: string;
  name: string;
  internal_pressure_pa?: number;
  operating_temperature_c?: number;
  ref_temperature_c?: number | null;
  accel_g?: [number, number, number];
  delta_velocity_mps?: number;
  wave_speed_mps?: number;
  surge_pressure_pa?: number | null;
  daf?: number;
  target_node_ids?: string[] | null;
  mode?: "startup" | "shutdown" | "cycle";
  t_min_c?: number;
  t_max_c?: number;
  p_min_pa?: number;
  p_max_pa?: number;
  n_cycles?: number;
  radial_temp_gradient_k?: number;
  dynamic_pressure_pa?: number;
  drag_coeff?: number;
  snow_load_pa?: number;
  tributary_width_m?: number;
  projected_height_m?: number | null;
  direction?: [number, number, number];
}

export type SupportType =
  | "FixedPoint"
  | "Sliding"
  | "Guide"
  | "AxialStop"
  | "SpringHanger"
  | "ConstantHanger"
  | "Snubber"
  | "RodHanger";

export interface SupportConfig {
  id: string;
  node_id?: string | null;
  segment_id?: string | null;
  s?: number | null;
  source?: "from_model" | "generated";
  locked?: boolean;
  support_type: SupportType;
  restraints: DofRestraints;
  friction_mu?: number;
  allowable_force_n?: [number, number, number] | null;
  allowable_moment_nm?: [number, number, number] | null;
}

export interface PipingProject {
  id: string;
  name: string;
  domain: "plant" | "hvac" | "district_heating";
  design_code: "EN13480-3" | "EN13941" | "EN12201_PE100" | "EC8_TGA" | "ASME_B31.3";
  ref_temperature_c: number;
  gravity: [number, number, number];
  nodes: PipingNode[];
  segments: PipingSegment[];
  supports: SupportConfig[];
  load_cases: LoadCase[];
  load_combinations?: Record<string, unknown>[];
}

export interface ExampleEntry {
  id: string;
  name: string;
  domain: string;
  design_code: string;
  project: PipingProject;
}

export type ResultField =
  | "utilization"
  | "von_mises"
  | "displacement"
  | "bending"
  | "axial"
  | "neutral";

export type ForceDisplayMode = "applied" | "reactions" | "both" | "none";

export interface AppliedNodalLoadDTO {
  node_id: string;
  coords: [number, number, number];
  force_n: [number, number, number];
  moment_nm: [number, number, number];
  label: string;
}

export interface AppliedElementLoadDTO {
  element_id: string;
  midpoint: [number, number, number];
  tangent: [number, number, number];
  load_kind: "distributed_force" | "thermal_strain" | "internal_pressure";
  vector_n_per_m: [number, number, number];
  scalar_value: number;
  label: string;
}

export interface AppliedLoadCaseDTO {
  load_case_id: string;
  kind: string;
  summary: string;
  nodal_loads: AppliedNodalLoadDTO[];
  element_loads: AppliedElementLoadDTO[];
  total_applied_force_n: [number, number, number];
}

export interface MeshNodeDTO {
  id: string;
  coords: [number, number, number];
  is_topology_node: boolean;
}

export type ProfileShape = "pipe" | "box" | "i_beam";

export interface MeshElementDTO {
  id: string;
  segment_id: string;
  node_i_id: string;
  node_j_id: string;
  outer_diameter_m: number;
  wall_thickness_m?: number;
  profile_shape?: ProfileShape;
  width_m?: number | null;
  height_m?: number | null;
  flange_thickness_m?: number | null;
  web_thickness_m?: number | null;
  flexibility_factor: number;
  sif: number;
  is_bend: boolean;
  has_soil: boolean;
  is_structural?: boolean;
  is_compensator?: boolean;
}

export interface MeshSupportDTO {
  support_id: string;
  node_id: string;
  coords: [number, number, number];
  support_type: string;
  restraints: DofRestraints;
  friction_mu: number;
  allowable_force_n?: [number, number, number] | null;
  allowable_moment_nm?: [number, number, number] | null;
}

export interface MeshGeometryDTO {
  nodes: MeshNodeDTO[];
  elements: MeshElementDTO[];
  supports: MeshSupportDTO[];
}

export interface NodalDisplacement {
  ux: number;
  uy: number;
  uz: number;
  rx: number;
  ry: number;
  rz: number;
}

export interface ElementEndForces {
  N: number;
  Vy: number;
  Vz: number;
  T: number;
  My: number;
  Mz: number;
}

export interface ElementInternalForces {
  element_id: string;
  segment_id: string;
  node_i: string;
  node_j: string;
  end_i: ElementEndForces;
  end_j: ElementEndForces;
}

export interface SupportReaction {
  support_id: string;
  node_id: string;
  fx: number;
  fy: number;
  fz: number;
  mx: number;
  my: number;
  mz: number;
}

export interface LoadCaseResult {
  load_case_id: string;
  displacements: Record<string, NodalDisplacement>;
  element_forces: ElementInternalForces[];
  support_reactions: Record<string, SupportReaction>;
  max_displacement_m: number;
}

export interface ModeInfo {
  mode_number: number;
  frequency_hz: number;
  period_s: number;
  mass_eff_x_pct: number;
  mass_eff_y_pct: number;
  mass_eff_z_pct: number;
}

export interface BucklingModeInfo {
  mode_number: number;
  load_case_id: string;
  load_factor: number;
  critical_force_n: number;
  max_compression_n: number;
  mode_shape: Record<string, [number, number, number]>;
}

export interface ResultSet {
  solver_name: string;
  project_id: string;
  load_case_results: Record<string, LoadCaseResult>;
  combination_results: Record<string, LoadCaseResult>;
  modal_results: ModeInfo[];
  buckling_results?: Record<string, BucklingModeInfo[]>;
  nonlinear_used: boolean;
  warnings: string[];
}

export interface ElementCheckResult {
  element_id: string;
  segment_id: string;
  node_i: string;
  node_j: string;
  check_name: string;
  formula_ref: string;
  stress_pa: number;
  allowable_pa: number;
  utilization: number;
  status: "PASS" | "FAIL" | "WARNING";
  sif: number;
}

export interface SupportCheckResult {
  support_id: string;
  node_id: string;
  load_case_id: string;
  fx_n: number;
  fy_n: number;
  fz_n: number;
  mx_nm: number;
  my_nm: number;
  mz_nm: number;
  allowable_force_n?: [number, number, number] | null;
  allowable_moment_nm?: [number, number, number] | null;
  utilization: number;
  status: "PASS" | "FAIL" | "WARNING";
}

export interface CodeCheckReport {
  design_code: string;
  project_id: string;
  overall_status: "PASS" | "FAIL" | "WARNING";
  max_utilization: number;
  governing_element_id?: string | null;
  governing_check?: string | null;
  element_checks: ElementCheckResult[];
  element_max_utilization: Record<string, number>;
  support_checks: SupportCheckResult[];
  summary_by_category: Record<string, number>;
  notes: string[];
}

export interface ElementFieldDTO {
  von_mises_mpa: number;
  bending_moment_knm: number;
  axial_force_kn: number;
  displacement_mm: number;
  utilization_pct: number;
}

export interface LoadCaseFieldSummaryDTO {
  max_von_mises_mpa: number;
  max_von_mises_element_id?: string | null;
  max_displacement_mm: number;
  max_displacement_node_id?: string | null;
  max_bending_moment_knm: number;
  max_bending_element_id?: string | null;
  max_axial_force_kn: number;
  max_support_force_kn: number;
}

export interface AnalysisResponse {
  mesh: MeshGeometryDTO;
  results: ResultSet;
  code_check: CodeCheckReport;
  element_fields: Record<string, Record<string, ElementFieldDTO>>;
  field_summaries: Record<string, LoadCaseFieldSummaryDTO>;
  applied_loads?: Record<string, AppliedLoadCaseDTO>;
}

export type OptimizationGoal =
  | "balanced"
  | "min_supports"
  | "min_nozzle_loads"
  | "min_weight";

export interface OptimizationConfig {
  goal: OptimizationGoal;
  target_utilization: number;
  max_span_m: number | null;
  bend_exclusion_m: number;
  allowed_support_types: string[];
  locked_support_ids: string[];
  optimize_profiles: boolean;
  max_iterations: number;
  top_k: number;
  verify_with_code_aster: boolean;
  seed: number;
}

export interface SpanInfo {
  segment_id: string;
  length_m: number;
  allowable_span_m: number;
  actual_max_span_m: number;
  ok: boolean;
}

export interface CandidateMetrics {
  total_supports: number;
  mutable_supports: number;
  support_cost: number;
  steel_mass_kg: number;
  max_utilization: number;
  overall_status: "PASS" | "FAIL";
  max_span_m: number;
  allowable_span_m: number;
  span_violations: number;
  nozzle_max_force_kn: number;
  nozzle_max_moment_knm: number;
  nozzle_utilization: number;
  max_displacement_mm: number;
  objective_score: number;
  verified_by: "linear" | "code_aster";
}

export interface OptimizationVariant {
  rank: number;
  label: string;
  summary: string;
  metrics: CandidateMetrics;
  project: PipingProject;
  profile_changes: Record<string, string>;
}

export interface OptimizationIterationPoint {
  iteration: number;
  best_score: number;
  current_score: number;
  max_util: number;
  n_supports: number;
}

export interface OptimizationReport {
  baseline: CandidateMetrics;
  best: CandidateMetrics;
  variants: OptimizationVariant[];
  span_table: SpanInfo[];
  history: OptimizationIterationPoint[];
  evaluations: number;
  elapsed_s: number;
  notes: string[];
}
