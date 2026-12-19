import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type {
  AnalysisResponse,
  DofSpec,
  LoadCase,
  LoadCaseResult,
  MeshSupportDTO,
  ResultField,
} from "../types";

export type ViewMode = "3d" | "xy" | "xz" | "yz";
export type RenderStyle = "3d" | "line";

interface PipeViewport3DProps {
  analysis: AnalysisResponse | null;
  loadCases: LoadCase[];
  activeLoadCaseId: string;
  resultField: ResultField;
  viewMode: ViewMode;
  renderStyle: RenderStyle;
  onChangeViewMode: (mode: ViewMode) => void;
  onChangeRenderStyle: (style: RenderStyle) => void;
  theme: "light" | "dark";
  deformationScale: number;
  showGhost: boolean;
  showSupports: boolean;
  showSoilSprings: boolean;
  showReactions: boolean;
  showNodeLabels: boolean;
  showSupportLabels: boolean;
  showMaxCallout: boolean;
  selectedElementId: string | null;
  selectedSupportId: string | null;
  onSelectElement: (elementId: string | null) => void;
  onSelectSupport: (supportId: string | null) => void;
}

// 20-step authentic ROHR2 / scientific jet-rainbow engineering colormap
const COLOR_STOPS: [number, number, number][] = [
  [0, 0, 204],
  [0, 40, 240],
  [0, 90, 255],
  [0, 140, 255],
  [0, 190, 255],
  [0, 220, 220],
  [0, 215, 160],
  [0, 210, 100],
  [30, 215, 50],
  [100, 225, 20],
  [170, 235, 0],
  [225, 235, 0],
  [255, 220, 0],
  [255, 185, 0],
  [255, 145, 0],
  [255, 100, 0],
  [245, 60, 10],
  [230, 30, 20],
  [205, 15, 25],
  [175, 0, 25],
];

function jetColor(t: number): THREE.Color {
  const clamped = Math.max(0, Math.min(1, t));
  const idx = Math.min(COLOR_STOPS.length - 1, Math.floor(clamped * COLOR_STOPS.length));
  const [r, g, b] = COLOR_STOPS[idx];
  return new THREE.Color(r / 255, g / 255, b / 255);
}

function formatDofSpec(spec: DofSpec): string {
  if (spec.kind === "rigid") return "starr";
  if (spec.kind === "spring") return `k=${((spec.stiffness ?? 0) / 1e3).toFixed(1)} kN/m`;
  if (spec.kind === "unilateral") return `einseitig (${spec.direction ?? "-"})`;
  if (spec.kind === "gap") return `Spalt ${((spec.gap ?? 0) * 1000).toFixed(1)} mm`;
  return "frei";
}

function toThree(coords: [number, number, number]): THREE.Vector3 {
  return new THREE.Vector3(coords[0], coords[2], -coords[1]);
}

function buildCylinder(
  p1: THREE.Vector3,
  p2: THREE.Vector3,
  radius: number,
  material: THREE.Material,
  radialSegments = 18
): THREE.Mesh | null {
  const dir = new THREE.Vector3().subVectors(p2, p1);
  const length = dir.length();
  if (length < 1e-6) return null;
  const geom = new THREE.CylinderGeometry(radius, radius, length, radialSegments, 1);
  const mesh = new THREE.Mesh(geom, material);
  const mid = new THREE.Vector3().addVectors(p1, p2).multiplyScalar(0.5);
  mesh.position.copy(mid);
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
  return mesh;
}

function disposeObjectTree(obj: THREE.Object3D): void {
  obj.traverse((child) => {
    if (
      child instanceof THREE.Mesh ||
      child instanceof THREE.Line ||
      child instanceof THREE.LineSegments
    ) {
      child.geometry.dispose();
      if (Array.isArray(child.material)) {
        child.material.forEach((m) => m.dispose());
      } else {
        child.material.dispose();
      }
    }
  });
  while (obj.children.length > 0) {
    obj.remove(obj.children[0]);
  }
}

function tagSupportGroup(group: THREE.Group, supportId: string, outPickable: THREE.Object3D[]) {
  group.traverse((child) => {
    if (child instanceof THREE.Mesh) {
      child.userData.supportId = supportId;
      outPickable.unshift(child);
    }
  });
}

function createHelixSpring(
  radius: number,
  height: number,
  turns: number,
  color: string
): THREE.Mesh {
  const pts: THREE.Vector3[] = [];
  const steps = turns * 16;
  for (let i = 0; i <= steps; i++) {
    const u = i / steps;
    const ang = u * turns * Math.PI * 2;
    pts.push(new THREE.Vector3(Math.cos(ang) * radius, u * height, Math.sin(ang) * radius));
  }
  const curve = new THREE.CatmullRomCurve3(pts);
  const geom = new THREE.TubeGeometry(curve, steps, radius * 0.17, 6, false);
  const mat = new THREE.MeshStandardMaterial({ color, roughness: 0.35, metalness: 0.55 });
  return new THREE.Mesh(geom, mat);
}

function buildSupportAssembly(
  sup: MeshSupportDTO,
  pipeRadius: number,
  isSelected: boolean
): THREE.Group {
  const grp = new THREE.Group();
  grp.position.copy(toThree(sup.coords));

  const steelMat = (hex: string) =>
    new THREE.MeshStandardMaterial({
      color: hex,
      roughness: 0.38,
      metalness: 0.55,
      emissive: isSelected ? new THREE.Color("#0284c7") : new THREE.Color("#000000"),
      emissiveIntensity: isSelected ? 0.55 : 0.0,
    });

  const scale = Math.max(0.85, Math.min(1.6, pipeRadius / 0.075));

  if (sup.support_type === "FixedPoint") {
    // Pipe clamp collar + welded vertical stanchion + wide anchor baseplate + 4 anchor bolts
    const collar = new THREE.Mesh(
      new THREE.CylinderGeometry(pipeRadius * 1.24, pipeRadius * 1.24, 0.11 * scale, 20),
      steelMat("#b91c1c")
    );
    collar.rotation.z = Math.PI / 2;
    grp.add(collar);

    const pedH = pipeRadius + 0.24 * scale;
    const ped = new THREE.Mesh(
      new THREE.BoxGeometry(0.11 * scale, pedH, 0.11 * scale),
      steelMat("#991b1b")
    );
    ped.position.set(0, -pedH * 0.5, 0);
    grp.add(ped);

    const plate = new THREE.Mesh(
      new THREE.BoxGeometry(0.36 * scale, 0.04 * scale, 0.36 * scale),
      steelMat("#dc2626")
    );
    plate.position.set(0, -pedH, 0);
    grp.add(plate);

    const boltGeom = new THREE.CylinderGeometry(0.018 * scale, 0.018 * scale, 0.05 * scale, 8);
    const boltMat = steelMat("#334155");
    for (const bx of [-0.13, 0.13]) {
      for (const bz of [-0.13, 0.13]) {
        const bolt = new THREE.Mesh(boltGeom.clone(), boltMat.clone());
        bolt.position.set(bx * scale, -pedH + 0.03 * scale, bz * scale);
        grp.add(bolt);
      }
    }
    boltGeom.dispose();
    boltMat.dispose();
  } else if (sup.support_type === "Sliding") {
    // T-shoe + sliding plate + twin rollers + ground plate (green if unilateral)
    const isUni =
      sup.restraints.ux.kind === "unilateral" ||
      sup.restraints.uy.kind === "unilateral" ||
      sup.restraints.uz.kind === "unilateral";
    const mainHex = isUni ? "#059669" : "#0284c7";
    const shoeH = pipeRadius + 0.1 * scale;
    const web = new THREE.Mesh(
      new THREE.BoxGeometry(0.14 * scale, shoeH, 0.05 * scale),
      steelMat(mainHex)
    );
    web.position.set(0, -shoeH * 0.5, 0);
    grp.add(web);

    const shoePlate = new THREE.Mesh(
      new THREE.BoxGeometry(0.24 * scale, 0.03 * scale, 0.2 * scale),
      steelMat(mainHex)
    );
    shoePlate.position.set(0, -shoeH, 0);
    grp.add(shoePlate);

    const rollerGeom = new THREE.CylinderGeometry(0.028 * scale, 0.028 * scale, 0.22 * scale, 12);
    const rollerMat = steelMat("#475569");
    for (const rx of [-0.075, 0.075]) {
      const roller = new THREE.Mesh(rollerGeom.clone(), rollerMat.clone());
      roller.rotation.x = Math.PI / 2;
      roller.position.set(rx * scale, -shoeH - 0.043 * scale, 0);
      grp.add(roller);
    }
    rollerGeom.dispose();
    rollerMat.dispose();

    const base = new THREE.Mesh(
      new THREE.BoxGeometry(0.34 * scale, 0.035 * scale, 0.28 * scale),
      steelMat("#1e293b")
    );
    base.position.set(0, -shoeH - 0.09 * scale, 0);
    grp.add(base);

    if (isUni) {
      // Visual lift-off arrow cue pointing upward
      const liftArrow = new THREE.ArrowHelper(
        new THREE.Vector3(0, 1, 0),
        new THREE.Vector3(0, pipeRadius + 0.02, 0),
        0.22 * scale,
        0x16a34a,
        0.09 * scale,
        0.06 * scale
      );
      grp.add(liftArrow);
    }
  } else if (sup.support_type === "Guide") {
    // AutoPIPE-style twin perpendicular green stop plates & arrows
    const padColor = "#16a34a";
    const gap = pipeRadius + 0.06 * scale;
    const dirs = [
      new THREE.Vector3(0, 0, 1),
      new THREE.Vector3(0, 0, -1),
      new THREE.Vector3(0, 1, 0),
      new THREE.Vector3(0, -1, 0),
    ];
    for (const d of dirs) {
      const plate = new THREE.Mesh(
        new THREE.BoxGeometry(0.11 * scale, 0.025 * scale, 0.11 * scale),
        steelMat(padColor)
      );
      plate.position.copy(d.clone().multiplyScalar(gap));
      plate.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.clone());
      grp.add(plate);

      const arrow = new THREE.ArrowHelper(
        d.clone().negate(),
        d.clone().multiplyScalar(gap + 0.22 * scale),
        0.2 * scale,
        0x16a34a,
        0.08 * scale,
        0.055 * scale
      );
      grp.add(arrow);
    }
  } else {
    // SpringHanger: pipe clamp + helical 3D coil + green spring can + upper rod + ceiling plate
    const clamp = new THREE.Mesh(
      new THREE.CylinderGeometry(pipeRadius * 1.18, pipeRadius * 1.18, 0.09 * scale, 18),
      steelMat("#15803d")
    );
    clamp.rotation.z = Math.PI / 2;
    grp.add(clamp);

    const rodBot = new THREE.Mesh(
      new THREE.CylinderGeometry(0.015 * scale, 0.015 * scale, 0.18 * scale, 10),
      steelMat("#475569")
    );
    rodBot.position.set(0, pipeRadius + 0.09 * scale, 0);
    grp.add(rodBot);

    const helix = createHelixSpring(0.065 * scale, 0.22 * scale, 5, "#16a34a");
    helix.position.set(0, pipeRadius + 0.18 * scale, 0);
    grp.add(helix);

    const can = new THREE.Mesh(
      new THREE.CylinderGeometry(0.095 * scale, 0.095 * scale, 0.28 * scale, 16),
      new THREE.MeshStandardMaterial({
        color: "#22c55e",
        roughness: 0.4,
        metalness: 0.35,
        transparent: true,
        opacity: 0.55,
      })
    );
    can.position.set(0, pipeRadius + 0.29 * scale, 0);
    grp.add(can);

    const rodTop = new THREE.Mesh(
      new THREE.CylinderGeometry(0.015 * scale, 0.015 * scale, 0.18 * scale, 10),
      steelMat("#475569")
    );
    rodTop.position.set(0, pipeRadius + 0.52 * scale, 0);
    grp.add(rodTop);

    const topPlate = new THREE.Mesh(
      new THREE.BoxGeometry(0.22 * scale, 0.03 * scale, 0.22 * scale),
      steelMat("#1e293b")
    );
    topPlate.position.set(0, pipeRadius + 0.61 * scale, 0);
    grp.add(topPlate);
  }

  if (isSelected) {
    const haloGeom = new THREE.SphereGeometry(0.36 * scale, 16, 12);
    const edges = new THREE.EdgesGeometry(haloGeom);
    haloGeom.dispose();
    const halo = new THREE.LineSegments(
      edges,
      new THREE.LineBasicMaterial({ color: "#0284c7" })
    );
    grp.add(halo);
  }

  return grp;
}

function buildSoilSpringSymbol(pos: THREE.Vector3, pipeRadius: number): THREE.Line {
  const pts: THREE.Vector3[] = [];
  const baseY = pos.y - pipeRadius - 0.02;
  const h = 0.22;
  const amp = 0.045;
  const nZigs = 6;
  pts.push(new THREE.Vector3(pos.x, baseY, pos.z));
  for (let i = 1; i <= nZigs; i++) {
    const y = baseY - (h * i) / (nZigs + 1);
    const xOff = (i % 2 === 0 ? -1 : 1) * amp;
    pts.push(new THREE.Vector3(pos.x + xOff, y, pos.z));
  }
  pts.push(new THREE.Vector3(pos.x, baseY - h, pos.z));
  // Ground tick bar
  pts.push(new THREE.Vector3(pos.x - 0.07, baseY - h, pos.z));
  pts.push(new THREE.Vector3(pos.x + 0.07, baseY - h, pos.z));

  const geom = new THREE.BufferGeometry().setFromPoints(pts);
  return new THREE.Line(geom, new THREE.LineBasicMaterial({ color: "#16a34a" }));
}

interface LabelAnchor {
  id: string;
  text: string;
  kind: "node" | "support" | "max";
  worldPos: THREE.Vector3;
}

export function PipeViewport3D({
  analysis,
  loadCases,
  activeLoadCaseId,
  resultField,
  viewMode,
  renderStyle,
  onChangeViewMode,
  onChangeRenderStyle,
  theme,
  deformationScale,
  showGhost,
  showSupports,
  showSoilSprings,
  showReactions,
  showNodeLabels,
  showSupportLabels,
  showMaxCallout,
  selectedElementId,
  selectedSupportId,
  onSelectElement,
  onSelectSupport,
}: PipeViewport3DProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const sceneRef = useRef<THREE.Scene | null>(null);
  const gridRef = useRef<THREE.GridHelper | null>(null);
  const perspCamRef = useRef<THREE.PerspectiveCamera | null>(null);
  const orthoCamRef = useRef<THREE.OrthographicCamera | null>(null);
  const activeCamRef = useRef<THREE.PerspectiveCamera | THREE.OrthographicCamera | null>(null);
  const orthoHalfHRef = useRef<number>(6);
  const viewModeRef = useRef<ViewMode>(viewMode);
  viewModeRef.current = viewMode;
  const controlsRef = useRef<OrbitControls | null>(null);
  const modelGroupRef = useRef<THREE.Group | null>(null);
  const pickableRef = useRef<THREE.Object3D[]>([]);
  const lastProjectRef = useRef<string | null>(null);

  const labelAnchorsRef = useRef<LabelAnchor[]>([]);
  const labelDomRefs = useRef<Map<string, HTMLDivElement>>(new Map());
  const triadSvgRef = useRef<SVGSVGElement | null>(null);

  const onSelectElementRef = useRef(onSelectElement);
  const onSelectSupportRef = useRef(onSelectSupport);
  onSelectElementRef.current = onSelectElement;
  onSelectSupportRef.current = onSelectSupport;

  // Determine colorbar range & units for active resultField
  const fieldMeta = useMemo(() => {
    const unitMap: Record<ResultField, { label: string; unit: string }> = {
      utilization: { label: "Ausn. η", unit: "%" },
      von_mises: { label: "σ_vM", unit: "MPa" },
      displacement: { label: "|u|", unit: "mm" },
      bending: { label: "M_b", unit: "kNm" },
      axial: { label: "|N|", unit: "kN" },
      neutral: { label: "Geometrie", unit: "" },
    };
    const meta = unitMap[resultField];
    const lcFields = analysis?.element_fields?.[activeLoadCaseId] ?? {};
    const summary = analysis?.field_summaries?.[activeLoadCaseId];

    let maxVal = 100;
    if (resultField === "utilization") maxVal = 100;
    else if (resultField === "von_mises") maxVal = Math.max(summary?.max_von_mises_mpa ?? 10, 1);
    else if (resultField === "displacement")
      maxVal = Math.max(summary?.max_displacement_mm ?? 1, 0.1);
    else if (resultField === "bending")
      maxVal = Math.max(summary?.max_bending_moment_knm ?? 1, 0.1);
    else if (resultField === "axial") maxVal = Math.max(summary?.max_axial_force_kn ?? 1, 0.1);

    return { ...meta, maxVal, lcFields, summary };
  }, [analysis, activeLoadCaseId, resultField]);

  // Compute label anchors list for DOM nodes (positions updated directly in RAF loop)
  const labelAnchors = useMemo<LabelAnchor[]>(() => {
    if (!analysis) return [];
    const lcRes =
      analysis.results.load_case_results[activeLoadCaseId] ??
      Object.values(analysis.results.load_case_results)[0];
    const nodeCoords = new Map<string, [number, number, number]>();
    for (const n of analysis.mesh.nodes) nodeCoords.set(n.id, n.coords);

    const deformedPos = (nid: string): THREE.Vector3 => {
      const base = nodeCoords.get(nid) ?? [0, 0, 0];
      const d = lcRes?.displacements[nid];
      if (!d || deformationScale === 0) return toThree(base);
      return toThree([
        base[0] + d.ux * deformationScale,
        base[1] + d.uy * deformationScale,
        base[2] + d.uz * deformationScale,
      ]);
    };

    const items: LabelAnchor[] = [];
    if (showNodeLabels) {
      for (const n of analysis.mesh.nodes) {
        if (!n.is_topology_node) continue;
        const p = deformedPos(n.id);
        items.push({
          id: `node_${n.id}`,
          text: n.id,
          kind: "node",
          worldPos: p.clone().add(new THREE.Vector3(0, 0.22, 0)),
        });
      }
    }
    if (showSupportLabels) {
      for (const sup of analysis.mesh.supports) {
        items.push({
          id: `sup_${sup.support_id}`,
          text: sup.support_id,
          kind: "support",
          worldPos: toThree(sup.coords).add(new THREE.Vector3(0, -0.36, 0)),
        });
      }
    }
    if (showMaxCallout && resultField !== "neutral" && fieldMeta.summary) {
      let targetPos: THREE.Vector3 | null = null;
      let text = "";
      if (resultField === "displacement" && fieldMeta.summary.max_displacement_node_id) {
        const nid = fieldMeta.summary.max_displacement_node_id;
        targetPos = deformedPos(nid);
        text = `Max |u| = ${fieldMeta.summary.max_displacement_mm.toFixed(2)} mm (${nid})`;
      } else if (resultField === "von_mises" && fieldMeta.summary.max_von_mises_element_id) {
        const eid = fieldMeta.summary.max_von_mises_element_id;
        const el = analysis.mesh.elements.find((e) => e.id === eid);
        if (el) {
          targetPos = deformedPos(el.node_i_id)
            .add(deformedPos(el.node_j_id))
            .multiplyScalar(0.5);
          text = `Max σ_vM = ${fieldMeta.summary.max_von_mises_mpa.toFixed(1)} MPa (${eid})`;
        }
      } else if (resultField === "bending" && fieldMeta.summary.max_bending_element_id) {
        const eid = fieldMeta.summary.max_bending_element_id;
        const el = analysis.mesh.elements.find((e) => e.id === eid);
        if (el) {
          targetPos = deformedPos(el.node_i_id)
            .add(deformedPos(el.node_j_id))
            .multiplyScalar(0.5);
          text = `Max M_b = ${fieldMeta.summary.max_bending_moment_knm.toFixed(2)} kNm (${eid})`;
        }
      } else if (resultField === "utilization" && analysis.code_check.governing_element_id) {
        const eid = analysis.code_check.governing_element_id;
        const el = analysis.mesh.elements.find((e) => e.id === eid);
        if (el) {
          targetPos = deformedPos(el.node_i_id)
            .add(deformedPos(el.node_j_id))
            .multiplyScalar(0.5);
          text = `Max η = ${(analysis.code_check.max_utilization * 100).toFixed(1)} % (${eid})`;
        }
      }
      if (targetPos && text) {
        items.push({
          id: "max_callout",
          text,
          kind: "max",
          worldPos: targetPos.clone().add(new THREE.Vector3(0, 0.45, 0)),
        });
      }
    }
    return items;
  }, [
    analysis,
    activeLoadCaseId,
    deformationScale,
    resultField,
    showNodeLabels,
    showSupportLabels,
    showMaxCallout,
    fieldMeta,
  ]);

  labelAnchorsRef.current = labelAnchors;

  const fitCamera = (mode: ViewMode = viewModeRef.current) => {
    const group = modelGroupRef.current;
    const persp = perspCamRef.current;
    const ortho = orthoCamRef.current;
    const controls = controlsRef.current;
    const container = containerRef.current;
    if (!group || !persp || !ortho || !controls || !container || group.children.length === 0) {
      return;
    }

    const box = new THREE.Box3().setFromObject(group);
    if (box.isEmpty()) return;
    const center = box.getCenter(new THREE.Vector3());
    const size = box.getSize(new THREE.Vector3());
    const maxDim = Math.max(size.x, size.y, size.z, 1.0);
    const dist = maxDim * 1.48;
    const aspect = container.clientWidth / Math.max(container.clientHeight, 1);

    if (mode === "3d") {
      activeCamRef.current = persp;
      persp.aspect = aspect;
      persp.up.set(0, 1, 0);
      persp.position.set(center.x + dist * 0.72, center.y + dist * 0.58, center.z + dist * 0.92);
      persp.updateProjectionMatrix();
      controls.object = persp;
      controls.enableRotate = true;
    } else {
      activeCamRef.current = ortho;
      const halfH = maxDim * 0.72;
      orthoHalfHRef.current = halfH;
      ortho.left = -halfH * aspect;
      ortho.right = halfH * aspect;
      ortho.top = halfH;
      ortho.bottom = -halfH;
      ortho.zoom = 1;
      if (mode === "xy") {
        // Draufsicht (X right, Engineering Y up = Three -Z)
        ortho.up.set(0, 0, -1);
        ortho.position.set(center.x, center.y + dist, center.z);
      } else if (mode === "xz") {
        // Frontansicht (X right, Engineering Z up = Three +Y)
        ortho.up.set(0, 1, 0);
        ortho.position.set(center.x, center.y, center.z + dist);
      } else {
        // Seitenansicht (Engineering Y right, Engineering Z up)
        ortho.up.set(0, 1, 0);
        ortho.position.set(center.x + dist, center.y, center.z);
      }
      ortho.updateProjectionMatrix();
      controls.object = ortho;
      controls.enableRotate = false;
    }
    controls.target.copy(center);
    controls.update();
  };

  useEffect(() => {
    fitCamera(viewMode);
  }, [viewMode]);

  // Update theme background & grid reactively
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return;
    const isLight = theme === "light";
    scene.background = new THREE.Color(isLight ? "#f8fafc" : "#0b1120");
    if (gridRef.current) {
      scene.remove(gridRef.current);
      gridRef.current.geometry.dispose();
    }
    const grid = new THREE.GridHelper(
      28,
      28,
      isLight ? "#94a3b8" : "#334155",
      isLight ? "#e2e8f0" : "#1e293b"
    );
    grid.position.y = -0.02;
    scene.add(grid);
    gridRef.current = grid;
  }, [theme]);

  // Initialize Three.js scene once
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(theme === "light" ? "#f8fafc" : "#0b1120");
    sceneRef.current = scene;

    const initAspect = container.clientWidth / Math.max(container.clientHeight, 1);
    const persp = new THREE.PerspectiveCamera(40, initAspect, 0.05, 250);
    persp.position.set(8, 6, 10);
    perspCamRef.current = persp;

    const halfH = orthoHalfHRef.current;
    const ortho = new THREE.OrthographicCamera(
      -halfH * initAspect,
      halfH * initAspect,
      halfH,
      -halfH,
      -250,
      250
    );
    orthoCamRef.current = ortho;
    activeCamRef.current = persp;

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(container.clientWidth, container.clientHeight);
    container.appendChild(renderer.domElement);

    const controls = new OrbitControls(persp, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controlsRef.current = controls;

    // Crisp CAD studio lighting
    scene.add(new THREE.AmbientLight(0xffffff, 0.78));
    const keyLight = new THREE.DirectionalLight(0xffffff, 0.85);
    keyLight.position.set(14, 22, 16);
    scene.add(keyLight);
    const fillLight = new THREE.DirectionalLight(0xdbeafe, 0.45);
    fillLight.position.set(-12, 8, -14);
    scene.add(fillLight);

    const grid = new THREE.GridHelper(28, 28, "#94a3b8", "#e2e8f0");
    grid.position.y = -0.02;
    scene.add(grid);
    gridRef.current = grid;

    const modelGroup = new THREE.Group();
    scene.add(modelGroup);
    modelGroupRef.current = modelGroup;

    // Click picking (prefer supports over pipe elements)
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    let downX = 0;
    let downY = 0;
    const onPointerDown = (ev: PointerEvent) => {
      downX = ev.clientX;
      downY = ev.clientY;
    };
    const onPointerUp = (ev: PointerEvent) => {
      if (Math.hypot(ev.clientX - downX, ev.clientY - downY) > 5) return;
      const cam = activeCamRef.current;
      if (!cam) return;
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, cam);
      const hits = raycaster.intersectObjects(pickableRef.current, false);
      if (hits.length > 0) {
        const supHit = hits.find((h) => h.object.userData.supportId);
        if (supHit) {
          onSelectSupportRef.current(supHit.object.userData.supportId as string);
          return;
        }
        const eid = hits[0].object.userData.elementId as string | undefined;
        onSelectElementRef.current(eid ?? null);
      } else {
        onSelectElementRef.current(null);
        onSelectSupportRef.current(null);
      }
    };
    renderer.domElement.addEventListener("pointerdown", onPointerDown);
    renderer.domElement.addEventListener("pointerup", onPointerUp);

    const resizeObserver = new ResizeObserver(() => {
      const w = container.clientWidth;
      const h = Math.max(container.clientHeight, 1);
      const aspect = w / h;
      persp.aspect = aspect;
      persp.updateProjectionMatrix();
      const curHalfH = orthoHalfHRef.current;
      ortho.left = -curHalfH * aspect;
      ortho.right = curHalfH * aspect;
      ortho.top = curHalfH;
      ortho.bottom = -curHalfH;
      ortho.updateProjectionMatrix();
      renderer.setSize(w, h);
    });
    resizeObserver.observe(container);

    // Direct-DOM projection helper for labels & triad
    const proj = new THREE.Vector3();
    const camInvQuat = new THREE.Quaternion();
    const axisX = new THREE.Vector3();
    const axisY = new THREE.Vector3();
    const axisZ = new THREE.Vector3();

    let rafId = 0;
    const animate = () => {
      rafId = requestAnimationFrame(animate);
      const cam = activeCamRef.current ?? persp;
      controls.update();
      renderer.render(scene, cam);

      const w = container.clientWidth;
      const h = container.clientHeight;
      for (const anchor of labelAnchorsRef.current) {
        const el = labelDomRefs.current.get(anchor.id);
        if (!el) continue;
        proj.copy(anchor.worldPos).project(cam);
        if (proj.z < -1 || proj.z > 1) {
          el.style.display = "none";
        } else {
          const sx = (proj.x * 0.5 + 0.5) * w;
          const sy = (-proj.y * 0.5 + 0.5) * h;
          el.style.display = "block";
          el.style.transform = `translate(${sx}px, ${sy}px) translate(-50%, -50%)`;
        }
      }

      // Sync Z-up engineering triad with camera orientation
      const svg = triadSvgRef.current;
      if (svg) {
        camInvQuat.copy(cam.quaternion).invert();
        // Engineering X -> Three X, Engineering Y -> Three -Z, Engineering Z -> Three Y
        axisX.set(1, 0, 0).applyQuaternion(camInvQuat);
        axisY.set(0, 0, -1).applyQuaternion(camInvQuat);
        axisZ.set(0, 1, 0).applyQuaternion(camInvQuat);
        const cx = 42;
        const cy = 42;
        const L = 26;
        const setLine = (id: string, v: THREE.Vector3) => {
          const ln = svg.getElementById(`triad-l-${id}`);
          const tx = svg.getElementById(`triad-t-${id}`);
          if (ln) {
            ln.setAttribute("x2", (cx + v.x * L).toFixed(1));
            ln.setAttribute("y2", (cy - v.y * L).toFixed(1));
          }
          if (tx) {
            tx.setAttribute("x", (cx + v.x * (L + 10)).toFixed(1));
            tx.setAttribute("y", (cy - v.y * (L + 10) + 3.5).toFixed(1));
          }
        };
        setLine("x", axisX);
        setLine("y", axisY);
        setLine("z", axisZ);
      }
    };
    animate();

    return () => {
      cancelAnimationFrame(rafId);
      resizeObserver.disconnect();
      renderer.domElement.removeEventListener("pointerdown", onPointerDown);
      renderer.domElement.removeEventListener("pointerup", onPointerUp);
      disposeObjectTree(modelGroup);
      controls.dispose();
      renderer.dispose();
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, []);

  // Rebuild piping geometry when analysis / field / display settings change
  useEffect(() => {
    const group = modelGroupRef.current;
    if (!group) return;
    disposeObjectTree(group);
    pickableRef.current = [];
    if (!analysis) return;

    const lcRes: LoadCaseResult | undefined =
      analysis.results.load_case_results[activeLoadCaseId] ??
      Object.values(analysis.results.load_case_results)[0];

    const nodeCoords = new Map<string, [number, number, number]>();
    for (const n of analysis.mesh.nodes) nodeCoords.set(n.id, n.coords);

    const deformed = (nodeId: string): THREE.Vector3 => {
      const base = nodeCoords.get(nodeId) ?? [0, 0, 0];
      const disp = lcRes?.displacements[nodeId];
      if (!disp || deformationScale === 0) return toThree(base);
      return toThree([
        base[0] + disp.ux * deformationScale,
        base[1] + disp.uy * deformationScale,
        base[2] + disp.uz * deformationScale,
      ]);
    };

    const lcFields = fieldMeta.lcFields;

    // 1. Undeformed ghost centerline / pipe
    if (showGhost && deformationScale > 0) {
      const ghostColor = theme === "light" ? "#94a3b8" : "#64748b";
      for (const el of analysis.mesh.elements) {
        const p1 = nodeCoords.get(el.node_i_id);
        const p2 = nodeCoords.get(el.node_j_id);
        if (!p1 || !p2) continue;
        const r =
          renderStyle === "line" ? 0.01 : Math.max(el.outer_diameter_m * 0.42, 0.028);
        const mesh = buildCylinder(
          toThree(p1),
          toThree(p2),
          r,
          new THREE.MeshBasicMaterial({
            color: ghostColor,
            transparent: true,
            opacity: theme === "light" ? 0.28 : 0.22,
          }),
          10
        );
        if (mesh) group.add(mesh);
      }
    }

    // 2. Deformed pipes + smooth joint spheres
    const jointAdded = new Set<string>();
    const nodePipeRadius = new Map<string, number>();

    for (const el of analysis.mesh.elements) {
      const p1 = deformed(el.node_i_id);
      const p2 = deformed(el.node_j_id);
      const r =
        renderStyle === "line" ? 0.018 : Math.max(el.outer_diameter_m * 0.5, 0.042);
      nodePipeRadius.set(el.node_i_id, Math.max(el.outer_diameter_m * 0.5, 0.042));
      nodePipeRadius.set(el.node_j_id, Math.max(el.outer_diameter_m * 0.5, 0.042));

      const f = lcFields[el.id];
      let baseColor = new THREE.Color("#cbd5e1");
      if (resultField === "neutral") {
        baseColor = new THREE.Color(el.is_bend ? "#94a3b8" : "#cbd5e1");
      } else if (f) {
        let val = 0;
        if (resultField === "utilization") val = f.utilization_pct;
        else if (resultField === "von_mises") val = f.von_mises_mpa;
        else if (resultField === "displacement") val = f.displacement_mm;
        else if (resultField === "bending") val = f.bending_moment_knm;
        else if (resultField === "axial") val = f.axial_force_kn;
        baseColor = jetColor(val / Math.max(fieldMeta.maxVal, 1e-6));
      }

      const isSelected = el.id === selectedElementId;
      const mat = new THREE.MeshStandardMaterial({
        color: baseColor,
        roughness: 0.36,
        metalness: resultField === "neutral" ? 0.42 : 0.22,
        emissive: isSelected ? new THREE.Color("#0284c7") : new THREE.Color("#000000"),
        emissiveIntensity: isSelected ? 0.4 : 0.0,
      });

      const cyl = buildCylinder(p1, p2, r, mat);
      if (cyl) {
        cyl.userData.elementId = el.id;
        group.add(cyl);
        pickableRef.current.push(cyl);
      }

      // Thin black technical edge rings at bend/segment boundaries
      for (const [nid, pt] of [
        [el.node_i_id, p1],
        [el.node_j_id, p2],
      ] as [string, THREE.Vector3][]) {
        if (jointAdded.has(nid)) continue;
        jointAdded.add(nid);
        const sp = new THREE.Mesh(
          new THREE.SphereGeometry(renderStyle === "line" ? 0.036 : r * 1.01, 14, 12),
          renderStyle === "line"
            ? new THREE.MeshStandardMaterial({
                color: theme === "light" ? "#0f172a" : "#e2e8f0",
                roughness: 0.4,
              })
            : mat.clone()
        );
        sp.position.copy(pt);
        group.add(sp);
      }

      // Soil springs under buried segments
      if (showSoilSprings && el.has_soil) {
        const mid = new THREE.Vector3().addVectors(p1, p2).multiplyScalar(0.5);
        group.add(buildSoilSpringSymbol(mid, r));
      }
    }

    // 3. Detailed engineering 3D support assemblies
    if (showSupports) {
      for (const sup of analysis.mesh.supports) {
        const pipeR = nodePipeRadius.get(sup.node_id) ?? 0.06;
        const supGrp = buildSupportAssembly(sup, pipeR, sup.support_id === selectedSupportId);
        tagSupportGroup(supGrp, sup.support_id, pickableRef.current);
        group.add(supGrp);
      }
    }

    // 4. Reaction force arrows
    if (showReactions && lcRes) {
      let maxF = 0;
      for (const r of Object.values(lcRes.support_reactions)) {
        maxF = Math.max(maxF, Math.hypot(r.fx, r.fy, r.fz));
      }
      if (maxF > 1e-3) {
        for (const sup of analysis.mesh.supports) {
          const reac = lcRes.support_reactions[sup.support_id];
          if (!reac) continue;
          const fVec = toThree([reac.fx, reac.fy, reac.fz]);
          const mag = fVec.length();
          if (mag < 1e-2) continue;
          const len = 0.45 + 0.95 * (mag / maxF);
          const color =
            sup.support_id === selectedSupportId
              ? 0xeab308
              : theme === "light"
              ? 0x0369a1
              : 0x22d3ee;
          group.add(new THREE.ArrowHelper(fVec.normalize(), toThree(sup.coords), len, color, 0.2, 0.1));
        }
      }
    }

    if (lastProjectRef.current !== analysis.results.project_id) {
      lastProjectRef.current = analysis.results.project_id;
      fitCamera();
    }
  }, [
    analysis,
    activeLoadCaseId,
    resultField,
    renderStyle,
    theme,
    deformationScale,
    showGhost,
    showSupports,
    showSoilSprings,
    showReactions,
    selectedElementId,
    selectedSupportId,
    fieldMeta,
  ]);

  const selectedElemInfo =
    selectedElementId && analysis
      ? {
          elem: analysis.mesh.elements.find((e) => e.id === selectedElementId),
          field: fieldMeta.lcFields[selectedElementId],
          checks: analysis.code_check.element_checks.filter(
            (c) => c.element_id === selectedElementId
          ),
        }
      : null;

  const selectedSupInfo =
    selectedSupportId && analysis
      ? (() => {
          const sup = analysis.mesh.supports.find((s) => s.support_id === selectedSupportId);
          if (!sup) return null;
          const activeReac =
            analysis.results.load_case_results[activeLoadCaseId]?.support_reactions[
              selectedSupportId
            ] ?? null;
          const envCheck =
            analysis.code_check.support_checks.find((sc) => sc.support_id === selectedSupportId) ??
            null;
          const allLcRows = Object.entries(analysis.results.load_case_results).map(
            ([lcId, lcData]) => {
              const lcName = loadCases.find((l) => l.id === lcId)?.name ?? lcId;
              const r = lcData.support_reactions[selectedSupportId];
              const fMag = r ? Math.hypot(r.fx, r.fy, r.fz) : 0;
              return { lcId, lcName, r, fMag };
            }
          );
          return { sup, activeReac, envCheck, allLcRows };
        })()
      : null;

  const ticks = useMemo(() => {
    const res: number[] = [];
    const steps = 10;
    for (let i = steps; i >= 0; i--) {
      res.push((fieldMeta.maxVal * i) / steps);
    }
    return res;
  }, [fieldMeta.maxVal]);

  return (
    <div className="viewport-wrapper">
      <div ref={containerRef} className="viewport-canvas" />

      {/* Direct-DOM projected 2D CAD labels overlay */}
      <div className="labels-overlay">
        {labelAnchors.map((a) => (
          <div
            key={a.id}
            ref={(el) => {
              if (el) labelDomRefs.current.set(a.id, el);
              else labelDomRefs.current.delete(a.id);
            }}
            className={`cad-label cad-label-${a.kind}`}
            onClick={
              a.kind === "support"
                ? () => onSelectSupport(a.id.replace(/^sup_/, ""))
                : undefined
            }
          >
            {a.text}
          </div>
        ))}
      </div>

      {/* Scientific KPI Strip */}
      {fieldMeta.summary && (
        <div className="kpi-strip">
          <div className="kpi-item">
            <span className="kpi-label">Max σ_vM</span>
            <strong>{fieldMeta.summary.max_von_mises_mpa.toFixed(1)} MPa</strong>
          </div>
          <div className="kpi-item">
            <span className="kpi-label">Max |u|</span>
            <strong>{fieldMeta.summary.max_displacement_mm.toFixed(2)} mm</strong>
          </div>
          <div className="kpi-item">
            <span className="kpi-label">Max M_b</span>
            <strong>{fieldMeta.summary.max_bending_moment_knm.toFixed(2)} kNm</strong>
          </div>
          <div className="kpi-item">
            <span className="kpi-label">Max η</span>
            <strong
              className={
                (analysis?.code_check.max_utilization ?? 0) > 1.0 ? "txt-fail" : "txt-pass"
              }
            >
              {((analysis?.code_check.max_utilization ?? 0) * 100).toFixed(1)} %
            </strong>
          </div>
        </div>
      )}

      <div className="viewport-toolbar">
        <div className="segmented-group" role="group" aria-label="Ansicht">
          {(
            [
              ["3d", "3D"],
              ["xy", "2D XY"],
              ["xz", "2D XZ"],
              ["yz", "2D YZ"],
            ] as [ViewMode, string][]
          ).map(([mode, label]) => (
            <button
              key={mode}
              type="button"
              className={`seg-btn ${viewMode === mode ? "active" : ""}`}
              onClick={() => onChangeViewMode(mode)}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="segmented-group" role="group" aria-label="Darstellungsart">
          <button
            type="button"
            className={`seg-btn ${renderStyle === "3d" ? "active" : ""}`}
            onClick={() => onChangeRenderStyle("3d")}
          >
            Volumen
          </button>
          <button
            type="button"
            className={`seg-btn ${renderStyle === "line" ? "active" : ""}`}
            onClick={() => onChangeRenderStyle("line")}
          >
            Linien (1D)
          </button>
        </div>
        <button type="button" className="btn-ghost" onClick={() => fitCamera()}>
          Zoom Fit
        </button>
      </div>

      {/* ROHR2-style 20-step vertical rainbow colorbar */}
      {resultField !== "neutral" && (
        <div className="colorbar-widget">
          <div className="colorbar-title">
            {fieldMeta.label} [{fieldMeta.unit}]
          </div>
          <div className="colorbar-body">
            <div className="colorbar-swatches">
              {[...COLOR_STOPS].reverse().map(([r, g, b], i) => (
                <div
                  key={i}
                  className="colorbar-bin"
                  style={{ background: `rgb(${r},${g},${b})` }}
                />
              ))}
            </div>
            <div className="colorbar-ticks">
              {ticks.map((v, i) => (
                <span key={i}>
                  {fieldMeta.maxVal >= 10 ? v.toFixed(0) : v.toFixed(2)}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Synchronized Z-up engineering Coordinate Triad */}
      <div className="triad-widget" title="Globales Koordinatensystem (Z oben)">
        <svg ref={triadSvgRef} width="84" height="84" viewBox="0 0 84 84">
          <line id="triad-l-x" x1="42" y1="42" x2="68" y2="42" stroke="#dc2626" strokeWidth="2.2" />
          <line id="triad-l-y" x1="42" y1="42" x2="42" y2="20" stroke="#16a34a" strokeWidth="2.2" />
          <line id="triad-l-z" x1="42" y1="42" x2="42" y2="16" stroke="#2563eb" strokeWidth="2.2" />
          <circle cx="42" cy="42" r="2.5" fill="#475569" />
          <text id="triad-t-x" x="76" y="45" fill="#dc2626" fontSize="11" fontWeight="700">X</text>
          <text id="triad-t-y" x="42" y="14" fill="#16a34a" fontSize="11" fontWeight="700">Y</text>
          <text id="triad-t-z" x="42" y="10" fill="#2563eb" fontSize="11" fontWeight="700">Z</text>
        </svg>
      </div>

      {/* Support Inspector Card */}
      {selectedSupInfo && (
        <div className="inspect-card inspect-card-wide">
          <div className="inspect-header">
            <strong>
              Lager {selectedSupInfo.sup.support_id} ({selectedSupInfo.sup.support_type})
            </strong>
            <button type="button" onClick={() => onSelectSupport(null)}>
              ×
            </button>
          </div>
          <div className="inspect-meta">
            Knoten: {selectedSupInfo.sup.node_id} · (
            {selectedSupInfo.sup.coords.map((v) => v.toFixed(2)).join(", ")}) m
            <br />
            Reibung μ = {selectedSupInfo.sup.friction_mu.toFixed(2)}
          </div>
          <div className="dof-grid">
            {(["ux", "uy", "uz", "rx", "ry", "rz"] as const).map((dof) => (
              <div key={dof} className="dof-chip">
                <span>{dof}:</span>{" "}
                <strong>{formatDofSpec(selectedSupInfo.sup.restraints[dof])}</strong>
              </div>
            ))}
          </div>

          {selectedSupInfo.activeReac && (
            <div className="inspect-block">
              <div className="inspect-subtitle">Aktiver Lastfall ({activeLoadCaseId})</div>
              <div className="force-grid">
                <span>Fx: {(selectedSupInfo.activeReac.fx / 1e3).toFixed(2)} kN</span>
                <span>Fy: {(selectedSupInfo.activeReac.fy / 1e3).toFixed(2)} kN</span>
                <span>Fz: {(selectedSupInfo.activeReac.fz / 1e3).toFixed(2)} kN</span>
                <span>Mx: {(selectedSupInfo.activeReac.mx / 1e3).toFixed(2)} kNm</span>
                <span>My: {(selectedSupInfo.activeReac.my / 1e3).toFixed(2)} kNm</span>
                <span>Mz: {(selectedSupInfo.activeReac.mz / 1e3).toFixed(2)} kNm</span>
              </div>
              <div className="force-totals">
                |F| ={" "}
                <strong>
                  {(
                    Math.hypot(
                      selectedSupInfo.activeReac.fx,
                      selectedSupInfo.activeReac.fy,
                      selectedSupInfo.activeReac.fz
                    ) / 1e3
                  ).toFixed(2)}{" "}
                  kN
                </strong>{" "}
                · |M| ={" "}
                <strong>
                  {(
                    Math.hypot(
                      selectedSupInfo.activeReac.mx,
                      selectedSupInfo.activeReac.my,
                      selectedSupInfo.activeReac.mz
                    ) / 1e3
                  ).toFixed(2)}{" "}
                  kNm
                </strong>
              </div>
            </div>
          )}

          {selectedSupInfo.envCheck?.allowable_force_n && (
            <div className="inspect-block">
              <div className="inspect-check-row" style={{ borderTop: "none" }}>
                <span>
                  Zul. F: (
                  {selectedSupInfo.envCheck.allowable_force_n
                    .map((v) => (v / 1e3).toFixed(1))
                    .join(" / ")}
                  ) kN
                </span>
                <span
                  className={
                    selectedSupInfo.envCheck.status === "FAIL" ? "txt-fail" : "txt-pass"
                  }
                >
                  η = {(selectedSupInfo.envCheck.utilization * 100).toFixed(1)} % (
                  {selectedSupInfo.envCheck.load_case_id})
                </span>
              </div>
            </div>
          )}

          <div className="inspect-block">
            <div className="inspect-subtitle">Alle Lastfälle (kN)</div>
            <table className="mini-table">
              <thead>
                <tr>
                  <th>LF</th>
                  <th>Fx</th>
                  <th>Fy</th>
                  <th>Fz</th>
                  <th>|F|</th>
                </tr>
              </thead>
              <tbody>
                {selectedSupInfo.allLcRows.map((row) => (
                  <tr
                    key={row.lcId}
                    className={row.lcId === activeLoadCaseId ? "row-selected" : ""}
                  >
                    <td>{row.lcId}</td>
                    <td>{row.r ? (row.r.fx / 1e3).toFixed(2) : "—"}</td>
                    <td>{row.r ? (row.r.fy / 1e3).toFixed(2) : "—"}</td>
                    <td>{row.r ? (row.r.fz / 1e3).toFixed(2) : "—"}</td>
                    <td>{(row.fMag / 1e3).toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Element Inspector Card */}
      {!selectedSupInfo && selectedElemInfo?.elem && (
        <div className="inspect-card">
          <div className="inspect-header">
            <strong>{selectedElemInfo.elem.id}</strong>
            <button type="button" onClick={() => onSelectElement(null)}>
              ×
            </button>
          </div>
          <div className="inspect-meta">
            Segment: {selectedElemInfo.elem.segment_id} · OD:{" "}
            {(selectedElemInfo.elem.outer_diameter_m * 1000).toFixed(1)} mm
            <br />
            k = {selectedElemInfo.elem.flexibility_factor.toFixed(2)} · SIF i ={" "}
            {selectedElemInfo.elem.sif.toFixed(2)}
          </div>
          {selectedElemInfo.field && (
            <div className="force-grid" style={{ marginBottom: 6 }}>
              <span>σ_vM: {selectedElemInfo.field.von_mises_mpa.toFixed(1)} MPa</span>
              <span>|u|: {selectedElemInfo.field.displacement_mm.toFixed(2)} mm</span>
              <span>M_b: {selectedElemInfo.field.bending_moment_knm.toFixed(2)} kNm</span>
            </div>
          )}
          <div className="inspect-checks">
            {selectedElemInfo.checks.map((c) => (
              <div key={c.check_name} className="inspect-check-row">
                <span>{c.check_name}</span>
                <span className={c.status === "FAIL" ? "txt-fail" : "txt-pass"}>
                  {c.check_name === "deflection"
                    ? `${(c.stress_pa * 1000).toFixed(2)} / ${(c.allowable_pa * 1000).toFixed(2)} mm`
                    : `${(c.stress_pa / 1e6).toFixed(1)} / ${(c.allowable_pa / 1e6).toFixed(1)} MPa`}{" "}
                  ({(c.utilization * 100).toFixed(0)}%)
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
