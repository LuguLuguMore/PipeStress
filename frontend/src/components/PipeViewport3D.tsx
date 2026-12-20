import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type {
  AnalysisResponse,
  BucklingModeInfo,
  ForceDisplayMode,
  LoadCase,
  LoadCaseResult,
  MeshSupportDTO,
  PipingProject,
  ResultField,
  SupportConfig,
} from "../types";
import { computeAnchorLoad } from "../utils/anchorForces";
import { SpaceMouseController, type SpaceMouseStatus } from "../utils/spaceMouse";
import { SupportLoadTransferCard } from "./SupportLoadTransferCard";

export type ViewMode = "3d" | "xy" | "xz" | "yz";
export type RenderStyle = "3d" | "line";

interface PipeViewport3DProps {
  analysis: AnalysisResponse | null;
  project?: PipingProject | null;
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
  forceMode: ForceDisplayMode;
  onChangeForceMode: (mode: ForceDisplayMode) => void;
  showForceLabels: boolean;
  showNodeLabels: boolean;
  showSupportLabels: boolean;
  showMaxCallout: boolean;
  selectedElementId: string | null;
  selectedSupportId: string | null;
  onSelectElement: (elementId: string | null) => void;
  onSelectSupport: (supportId: string | null) => void;
  onSelectLoadCase: (lcId: string) => void;
  onUpdateSupport?: (updated: SupportConfig) => void;
  onDeleteSupport?: (supportId: string) => void;
  activeBucklingMode?: BucklingModeInfo | null;
  onClearBucklingMode?: () => void;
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

function orientExtrusion(mesh: THREE.Object3D, p1: THREE.Vector3, p2: THREE.Vector3): boolean {
  const dir = new THREE.Vector3().subVectors(p2, p1);
  const length = dir.length();
  if (length < 1e-6) return false;
  const eZ = dir.clone().normalize();
  const upRef = Math.abs(eZ.y) > 0.99 ? new THREE.Vector3(0, 0, 1) : new THREE.Vector3(0, 1, 0);
  const eX = new THREE.Vector3().crossVectors(upRef, eZ).normalize();
  const eY = new THREE.Vector3().crossVectors(eZ, eX).normalize();
  const basis = new THREE.Matrix4().makeBasis(eX, eY, eZ);
  mesh.position.copy(p1);
  mesh.quaternion.setFromRotationMatrix(basis);
  return true;
}

function buildExtrudedBeam(
  shape: THREE.Shape,
  p1: THREE.Vector3,
  p2: THREE.Vector3,
  material: THREE.Material,
  withEdges: boolean,
  curveSegments = 20
): THREE.Mesh | null {
  const length = p1.distanceTo(p2);
  if (length < 1e-6) return null;
  const geom = new THREE.ExtrudeGeometry(shape, {
    depth: length,
    bevelEnabled: false,
    curveSegments,
  });
  const mesh = new THREE.Mesh(geom, material);
  if (!orientExtrusion(mesh, p1, p2)) {
    geom.dispose();
    return null;
  }
  if (withEdges) {
    const edges = new THREE.EdgesGeometry(geom, 24);
    const lineMat = new THREE.LineBasicMaterial({
      color: 0x1e293b,
      transparent: true,
      opacity: 0.42,
    });
    mesh.add(new THREE.LineSegments(edges, lineMat));
  }
  return mesh;
}

function buildHollowPipe(
  p1: THREE.Vector3,
  p2: THREE.Vector3,
  outerRadius: number,
  wallThickness: number,
  material: THREE.Material
): THREE.Mesh | null {
  const rOut = Math.max(outerRadius, 0.015);
  const rIn = Math.max(rOut - Math.max(wallThickness, rOut * 0.08), rOut * 0.25);
  const shape = new THREE.Shape();
  shape.absarc(0, 0, rOut, 0, Math.PI * 2, false);
  const hole = new THREE.Path();
  hole.absarc(0, 0, rIn, 0, Math.PI * 2, true);
  shape.holes.push(hole);
  return buildExtrudedBeam(shape, p1, p2, material, false, 20);
}

function buildHollowBox(
  p1: THREE.Vector3,
  p2: THREE.Vector3,
  width: number,
  height: number,
  wallThickness: number,
  material: THREE.Material
): THREE.Mesh | null {
  const hw = width * 0.5;
  const hh = height * 0.5;
  const t = Math.min(Math.max(wallThickness, Math.min(width, height) * 0.08), hw * 0.65, hh * 0.65);
  const shape = new THREE.Shape();
  shape.moveTo(-hw, -hh);
  shape.lineTo(hw, -hh);
  shape.lineTo(hw, hh);
  shape.lineTo(-hw, hh);
  shape.closePath();
  const hole = new THREE.Path();
  hole.moveTo(-(hw - t), -(hh - t));
  hole.lineTo(-(hw - t), hh - t);
  hole.lineTo(hw - t, hh - t);
  hole.lineTo(hw - t, -(hh - t));
  hole.closePath();
  shape.holes.push(hole);
  return buildExtrudedBeam(shape, p1, p2, material, true, 4);
}

function buildIBeam(
  p1: THREE.Vector3,
  p2: THREE.Vector3,
  width: number,
  height: number,
  flangeT: number,
  webT: number,
  material: THREE.Material
): THREE.Mesh | null {
  const hw = width * 0.5;
  const hh = height * 0.5;
  const tf = Math.min(Math.max(flangeT, height * 0.05), hh * 0.45);
  const htw = Math.min(Math.max(webT, width * 0.04) * 0.5, hw * 0.45);
  const shape = new THREE.Shape();
  // 12-vertex authentic I-/H-beam profile (horizontal flanges top & bottom, vertical web)
  shape.moveTo(-hw, -hh);
  shape.lineTo(hw, -hh);
  shape.lineTo(hw, -hh + tf);
  shape.lineTo(htw, -hh + tf);
  shape.lineTo(htw, hh - tf);
  shape.lineTo(hw, hh - tf);
  shape.lineTo(hw, hh);
  shape.lineTo(-hw, hh);
  shape.lineTo(-hw, hh - tf);
  shape.lineTo(-htw, hh - tf);
  shape.lineTo(-htw, -hh + tf);
  shape.lineTo(-hw, -hh + tf);
  shape.closePath();
  return buildExtrudedBeam(shape, p1, p2, material, true, 4);
}

function buildCompensatorBellows(
  p1: THREE.Vector3,
  p2: THREE.Vector3,
  outerRadius: number
): THREE.Group | null {
  const dir = new THREE.Vector3().subVectors(p2, p1);
  const length = dir.length();
  if (length < 1e-6) return null;

  const grp = new THREE.Group();
  const flangeMat = new THREE.MeshStandardMaterial({
    color: "#334155",
    roughness: 0.35,
    metalness: 0.65,
  });
  const bellowsMat = new THREE.MeshStandardMaterial({
    color: "#94a3b8",
    roughness: 0.25,
    metalness: 0.85,
  });
  const ringMat = new THREE.MeshStandardMaterial({
    color: "#e2e8f0",
    roughness: 0.22,
    metalness: 0.9,
  });

  // Twin end flanges (extruded along local +Z)
  const flangeT = Math.min(length * 0.14, 0.032);
  const flangeGeom = new THREE.CylinderGeometry(outerRadius * 1.45, outerRadius * 1.45, flangeT, 22);
  flangeGeom.rotateX(Math.PI / 2);
  const f1 = new THREE.Mesh(flangeGeom, flangeMat);
  f1.position.z = flangeT * 0.5;
  const f2 = new THREE.Mesh(flangeGeom.clone(), flangeMat.clone());
  f2.position.z = length - flangeT * 0.5;
  grp.add(f1, f2);

  // Inner sleeve
  const innerLen = Math.max(length - 2 * flangeT, length * 0.2);
  const coreGeom = new THREE.CylinderGeometry(outerRadius * 1.05, outerRadius * 1.05, innerLen, 20);
  coreGeom.rotateX(Math.PI / 2);
  const core = new THREE.Mesh(coreGeom, bellowsMat);
  core.position.z = length * 0.5;
  grp.add(core);

  // 6 corrugated stainless-steel bellows convolutions
  const nRings = 6;
  const pitch = innerLen / nRings;
  const ringGeom = new THREE.TorusGeometry(outerRadius * 1.15, Math.min(pitch * 0.36, outerRadius * 0.18), 10, 22);
  for (let i = 0; i < nRings; i++) {
    const ring = new THREE.Mesh(ringGeom.clone(), ringMat.clone());
    ring.position.z = flangeT + pitch * (i + 0.5);
    grp.add(ring);
  }
  ringGeom.dispose();

  orientExtrusion(grp, p1, p2);
  return grp;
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
    const isCeiling = sup.support_id.startsWith("ANC_");
    const sgn = isCeiling ? 1 : -1;
    // Pipe clamp collar + welded stanchion + wide anchor baseplate + 4 anchor bolts
    const collar = new THREE.Mesh(
      new THREE.CylinderGeometry(pipeRadius * 1.18, pipeRadius * 1.18, 0.1 * scale, 20),
      steelMat("#b91c1c")
    );
    collar.rotation.z = Math.PI / 2;
    grp.add(collar);

    const pedH = pipeRadius + (isCeiling ? 0.16 : 0.24) * scale;
    const ped = new THREE.Mesh(
      new THREE.BoxGeometry(0.11 * scale, pedH, 0.11 * scale),
      steelMat("#991b1b")
    );
    ped.position.set(0, sgn * pedH * 0.5, 0);
    grp.add(ped);

    const plate = new THREE.Mesh(
      new THREE.BoxGeometry(0.36 * scale, 0.04 * scale, 0.36 * scale),
      steelMat("#dc2626")
    );
    plate.position.set(0, sgn * pedH, 0);
    grp.add(plate);

    const boltGeom = new THREE.CylinderGeometry(0.018 * scale, 0.018 * scale, 0.06 * scale, 8);
    const boltMat = steelMat("#334155");
    for (const bx of [-0.13, 0.13]) {
      for (const bz of [-0.13, 0.13]) {
        const bolt = new THREE.Mesh(boltGeom.clone(), boltMat.clone());
        bolt.position.set(bx * scale, sgn * (pedH - 0.01 * scale), bz * scale);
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
  } else if (sup.support_type === "AxialStop") {
    // Amber axial stop collar with twin end stop plates
    const collar = new THREE.Mesh(
      new THREE.CylinderGeometry(pipeRadius * 1.24, pipeRadius * 1.24, 0.08 * scale, 18),
      steelMat("#d97706")
    );
    collar.rotation.z = Math.PI / 2;
    grp.add(collar);
    for (const sx of [-0.14, 0.14]) {
      const stopPlate = new THREE.Mesh(
        new THREE.BoxGeometry(0.03 * scale, pipeRadius * 2.2, 0.22 * scale),
        steelMat("#b45309")
      );
      stopPlate.position.set(sx * scale, 0, 0);
      grp.add(stopPlate);
    }
    const base = new THREE.Mesh(
      new THREE.BoxGeometry(0.34 * scale, 0.035 * scale, 0.28 * scale),
      steelMat("#78350f")
    );
    base.position.set(0, -pipeRadius - 0.11 * scale, 0);
    grp.add(base);
  } else if (sup.support_type === "RodHanger") {
    // Rigid rod hanger: pipe clamp + solid vertical steel rod + ceiling plate
    const clamp = new THREE.Mesh(
      new THREE.CylinderGeometry(pipeRadius * 1.18, pipeRadius * 1.18, 0.08 * scale, 18),
      steelMat("#0f766e")
    );
    clamp.rotation.z = Math.PI / 2;
    grp.add(clamp);
    const rod = new THREE.Mesh(
      new THREE.CylinderGeometry(0.018 * scale, 0.018 * scale, 0.52 * scale, 10),
      steelMat("#334155")
    );
    rod.position.set(0, pipeRadius + 0.26 * scale, 0);
    grp.add(rod);
    const topPlate = new THREE.Mesh(
      new THREE.BoxGeometry(0.22 * scale, 0.03 * scale, 0.22 * scale),
      steelMat("#1e293b")
    );
    topPlate.position.set(0, pipeRadius + 0.52 * scale, 0);
    grp.add(topPlate);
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
  kind: "node" | "support" | "max" | "load" | "anchor";
  worldPos: THREE.Vector3;
}

export function PipeViewport3D({
  analysis,
  project = null,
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
  forceMode,
  onChangeForceMode,
  showForceLabels,
  showNodeLabels,
  showSupportLabels,
  showMaxCallout,
  selectedElementId,
  selectedSupportId,
  onSelectElement,
  onSelectSupport,
  onSelectLoadCase,
  onUpdateSupport,
  onDeleteSupport,
  activeBucklingMode = null,
  onClearBucklingMode,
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

  const spaceMouseRef = useRef<SpaceMouseController | null>(null);
  const fitCameraRef = useRef<() => void>(() => {});
  const centerPivotRef = useRef<() => void>(() => {});
  const pivotVisibleUntilRef = useRef<number>(0);
  const [spaceMouseStatus, setSpaceMouseStatus] = useState<SpaceMouseStatus>({
    connected: false,
    mode: "none",
    deviceName: "",
  });
  const [spaceMouseError, setSpaceMouseError] = useState<string | null>(null);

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

    const activeLcKind = loadCases.find((l) => l.id === activeLoadCaseId)?.kind ?? "";
    const isEnvLc = activeLcKind === "seismic_spectrum";
    const showApplied = forceMode === "applied" || forceMode === "both";
    const showAnchors = forceMode === "reactions" || forceMode === "both";

    if (showForceLabels && showApplied) {
      const applied = analysis.applied_loads?.[activeLoadCaseId];
      if (applied) {
        applied.nodal_loads.forEach((nl, idx) => {
          const fMag = Math.hypot(...nl.force_n);
          if (fMag < 1e-2) return;
          items.push({
            id: `load_n_${idx}`,
            text: `${nl.node_id}: ${(fMag / 1e3).toFixed(2)} kN`,
            kind: "load",
            worldPos: toThree(nl.coords).add(new THREE.Vector3(0, 0.62, 0)),
          });
        });
        if (applied.element_loads.length > 0) {
          const rep = applied.element_loads[Math.floor(applied.element_loads.length / 2)];
          if (rep.label) {
            items.push({
              id: "load_el_rep",
              text: rep.label,
              kind: "load",
              worldPos: toThree(rep.midpoint).add(new THREE.Vector3(0, 0.68, 0)),
            });
          }
        }
      }
    }

    if (showForceLabels && showAnchors && lcRes) {
      const pm = isEnvLc ? "±" : "";
      for (const sup of analysis.mesh.supports) {
        const reac = lcRes.support_reactions[sup.support_id];
        if (!reac) continue;
        const fMag = Math.hypot(reac.fx, reac.fy, reac.fz);
        const mMag = Math.hypot(reac.mx, reac.my, reac.mz);
        if (fMag < 10 && mMag < 10) continue;
        const parts = [`${pm}${(fMag / 1e3).toFixed(2)} kN`];
        if (mMag >= 50) parts.push(`M ${pm}${(mMag / 1e3).toFixed(2)} kNm`);
        items.push({
          id: `anc_${sup.support_id}`,
          text: `${sup.support_id}: ${parts.join(" · ")}`,
          kind: "anchor",
          worldPos: toThree(sup.coords).add(new THREE.Vector3(0, -0.62, 0)),
        });
      }
    }

    return items;
  }, [
    analysis,
    loadCases,
    activeLoadCaseId,
    deformationScale,
    resultField,
    forceMode,
    showForceLabels,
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

  const centerPivot = () => {
    const controls = controlsRef.current;
    const group = modelGroupRef.current;
    const cam = activeCamRef.current;
    const ortho = orthoCamRef.current;
    if (!controls || !cam) return;

    let target: THREE.Vector3 | null = null;
    if (selectedSupportId && analysis) {
      const sup = analysis.mesh.supports.find((s) => s.support_id === selectedSupportId);
      if (sup) target = toThree(sup.coords);
    } else if (selectedElementId && analysis) {
      const el = analysis.mesh.elements.find((e) => e.id === selectedElementId);
      if (el) {
        const ni = analysis.mesh.nodes.find((n) => n.id === el.node_i_id);
        const nj = analysis.mesh.nodes.find((n) => n.id === el.node_j_id);
        if (ni && nj) {
          target = toThree(ni.coords).add(toThree(nj.coords)).multiplyScalar(0.5);
        }
      }
    }
    if (!target && group && group.children.length > 0) {
      const box = new THREE.Box3().setFromObject(group);
      if (!box.isEmpty()) target = box.getCenter(new THREE.Vector3());
    }
    if (!target) return;

    if (ortho && cam === ortho) {
      const fwd = new THREE.Vector3();
      cam.getWorldDirection(fwd);
      const right = new THREE.Vector3().crossVectors(fwd, cam.up).normalize();
      const up = new THREE.Vector3().crossVectors(right, fwd).normalize();
      const delta = target.clone().sub(controls.target);
      const dx = delta.dot(right);
      const dy = delta.dot(up);
      ortho.position.addScaledVector(right, dx).addScaledVector(up, dy);
      controls.target.addScaledVector(right, dx).addScaledVector(up, dy);
    } else {
      controls.target.copy(target);
    }
    controls.update();
    pivotVisibleUntilRef.current = performance.now() + 1500;
  };

  useEffect(() => {
    fitCamera(viewMode);
  }, [viewMode]);
  fitCameraRef.current = () => fitCamera();
  centerPivotRef.current = () => centerPivot();

  useEffect(() => {
    const ctrl = new SpaceMouseController({
      onStatusChange: (st) => {
        setSpaceMouseStatus(st);
        if (st.connected) setSpaceMouseError(null);
      },
      onFitView: () => fitCameraRef.current(),
      onResetPivot: () => centerPivotRef.current(),
    });
    spaceMouseRef.current = ctrl;
    return () => {
      ctrl.dispose();
      spaceMouseRef.current = null;
    };
  }, []);

  const handleToggleSpaceMouse = async () => {
    const ctrl = spaceMouseRef.current;
    if (!ctrl) return;
    setSpaceMouseError(null);
    if (spaceMouseStatus.connected && spaceMouseStatus.mode === "webhid") {
      await ctrl.disconnect();
      return;
    }
    if (!ctrl.isHidSupported()) {
      setSpaceMouseError(
        "WebHID wird in diesem Browser nicht unterstützt (Brave/Chrome/Edge erforderlich)."
      );
      return;
    }
    try {
      await ctrl.connect();
    } catch (err) {
      setSpaceMouseError(err instanceof Error ? err.message : String(err));
    }
  };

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

    // 3Dconnexion-style pivot indicator (directly on scene, excluded from modelGroup/fitCamera)
    const pivotGroup = new THREE.Group();
    pivotGroup.visible = false;
    const pivotSphereMat = new THREE.MeshBasicMaterial({
      color: "#10b981",
      transparent: true,
      opacity: 0.9,
      depthTest: false,
    });
    const pivotSphere = new THREE.Mesh(new THREE.SphereGeometry(0.42, 16, 12), pivotSphereMat);
    pivotSphere.renderOrder = 999;
    pivotGroup.add(pivotSphere);

    const crossLen = 1.35;
    const crossVerts = new Float32Array([
      -crossLen, 0, 0, crossLen, 0, 0,
      0, -crossLen, 0, 0, crossLen, 0,
      0, 0, -crossLen, 0, 0, crossLen,
    ]);
    const crossGeom = new THREE.BufferGeometry();
    crossGeom.setAttribute("position", new THREE.BufferAttribute(crossVerts, 3));
    const pivotCrossMat = new THREE.LineBasicMaterial({
      color: "#059669",
      transparent: true,
      opacity: 0.9,
      depthTest: false,
    });
    const pivotCross = new THREE.LineSegments(crossGeom, pivotCrossMat);
    pivotCross.renderOrder = 998;
    pivotGroup.add(pivotCross);

    const pivotRingMat = new THREE.MeshBasicMaterial({
      color: "#10b981",
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.85,
      depthTest: false,
    });
    const pivotRing = new THREE.Mesh(new THREE.RingGeometry(0.68, 0.82, 24), pivotRingMat);
    pivotRing.renderOrder = 998;
    pivotGroup.add(pivotRing);
    scene.add(pivotGroup);

    const onControlsChange = () => {
      pivotVisibleUntilRef.current = Math.max(
        pivotVisibleUntilRef.current,
        performance.now() + 900
      );
    };
    controls.addEventListener("change", onControlsChange);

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
    const onDblClick = (ev: MouseEvent) => {
      const cam = activeCamRef.current;
      if (!cam) return;
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, cam);
      const hits = raycaster.intersectObjects(pickableRef.current, false);
      if (hits.length === 0) return;
      const hitPoint = hits[0].point;
      if (cam === ortho) {
        cam.getWorldDirection(smForward);
        smRight.crossVectors(smForward, cam.up).normalize();
        smUp.crossVectors(smRight, smForward).normalize();
        smOffset.copy(hitPoint).sub(controls.target);
        const dx = smOffset.dot(smRight);
        const dy = smOffset.dot(smUp);
        ortho.position.addScaledVector(smRight, dx).addScaledVector(smUp, dy);
        controls.target.addScaledVector(smRight, dx).addScaledVector(smUp, dy);
      } else {
        controls.target.copy(hitPoint);
      }
      controls.update();
      pivotVisibleUntilRef.current = performance.now() + 1500;
    };
    renderer.domElement.addEventListener("pointerdown", onPointerDown);
    renderer.domElement.addEventListener("pointerup", onPointerUp);
    renderer.domElement.addEventListener("dblclick", onDblClick);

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

    // SpaceMouse temporaries (avoid per-frame allocations)
    const smOffset = new THREE.Vector3();
    const smForward = new THREE.Vector3();
    const smRight = new THREE.Vector3();
    const smUp = new THREE.Vector3();
    const smSpherical = new THREE.Spherical();
    let lastTime = performance.now();

    let rafId = 0;
    const animate = () => {
      rafId = requestAnimationFrame(animate);
      const now = performance.now();
      const dt = Math.min(Math.max((now - lastTime) / 1000, 0), 0.05);
      lastTime = now;

      const cam = activeCamRef.current ?? persp;
      const sm = spaceMouseRef.current;
      if (sm && dt > 0) {
        const axes = sm.pollAxes();
        const active =
          axes.tx !== 0 ||
          axes.ty !== 0 ||
          axes.tz !== 0 ||
          axes.rx !== 0 ||
          axes.ry !== 0 ||
          axes.rz !== 0;
        if (active) {
          pivotVisibleUntilRef.current = Math.max(pivotVisibleUntilRef.current, now + 900);
          cam.getWorldDirection(smForward);
          smRight.crossVectors(smForward, cam.up).normalize();
          smUp.crossVectors(smRight, smForward).normalize();

          if (cam === persp) {
            smOffset.copy(persp.position).sub(controls.target);
            if (axes.ty !== 0) {
              const dist = Math.max(0.35, Math.min(180, smOffset.length() * Math.exp(-axes.ty * 1.45 * dt)));
              smOffset.setLength(dist);
            }
            if (axes.rz !== 0 || axes.rx !== 0) {
              smSpherical.setFromVector3(smOffset);
              smSpherical.theta += axes.rz * 1.7 * dt;
              smSpherical.phi = Math.max(
                0.08,
                Math.min(Math.PI - 0.08, smSpherical.phi - axes.rx * 1.35 * dt)
              );
              smOffset.setFromSpherical(smSpherical);
            }
            persp.position.copy(controls.target).add(smOffset);
            if (axes.tx !== 0 || axes.tz !== 0) {
              const panScale = smOffset.length() * 0.85 * dt;
              const dx = -axes.tx * panScale;
              const dz = axes.tz * panScale;
              persp.position.addScaledVector(smRight, dx).addScaledVector(smUp, dz);
              controls.target.addScaledVector(smRight, dx).addScaledVector(smUp, dz);
            }
          } else {
            if (axes.ty !== 0) {
              ortho.zoom = Math.max(0.15, Math.min(25, ortho.zoom * Math.exp(axes.ty * 1.45 * dt)));
              ortho.updateProjectionMatrix();
            }
            if (axes.tx !== 0 || axes.tz !== 0) {
              const panScale = (orthoHalfHRef.current / ortho.zoom) * 1.5 * dt;
              const dx = -axes.tx * panScale;
              const dz = axes.tz * panScale;
              ortho.position.addScaledVector(smRight, dx).addScaledVector(smUp, dz);
              controls.target.addScaledVector(smRight, dx).addScaledVector(smUp, dz);
            }
          }
        }
      }

      controls.update();

      // Update 3D pivot indicator (screen-constant size + smooth fade-out)
      const remaining = pivotVisibleUntilRef.current - now;
      if (remaining > 0) {
        pivotGroup.visible = true;
        pivotGroup.position.copy(controls.target);
        pivotRing.lookAt(cam.position);
        const scale =
          cam === persp
            ? persp.position.distanceTo(controls.target) * 0.016
            : (orthoHalfHRef.current / ortho.zoom) * 0.032;
        pivotGroup.scale.setScalar(Math.max(scale, 0.01));
        const alpha = remaining < 350 ? Math.max(0, remaining / 350) : 1;
        pivotSphereMat.opacity = 0.9 * alpha;
        pivotCrossMat.opacity = 0.9 * alpha;
        pivotRingMat.opacity = 0.85 * alpha;
      } else {
        pivotGroup.visible = false;
      }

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
      renderer.domElement.removeEventListener("dblclick", onDblClick);
      controls.removeEventListener("change", onControlsChange);
      disposeObjectTree(pivotGroup);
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
    let minX = Infinity,
      maxX = -Infinity,
      minY = Infinity,
      maxY = -Infinity,
      minZ = Infinity,
      maxZ = -Infinity;
    for (const n of analysis.mesh.nodes) {
      nodeCoords.set(n.id, n.coords);
      minX = Math.min(minX, n.coords[0]);
      maxX = Math.max(maxX, n.coords[0]);
      minY = Math.min(minY, n.coords[1]);
      maxY = Math.max(maxY, n.coords[1]);
      minZ = Math.min(minZ, n.coords[2]);
      maxZ = Math.max(maxZ, n.coords[2]);
    }
    const modelExtent = Math.max(maxX - minX, maxY - minY, maxZ - minZ, 1.0);
    const buckleAmp =
      activeBucklingMode && deformationScale > 0
        ? Math.max(0.12, modelExtent * 0.04) * (deformationScale / 10)
        : 0;

    const deformed = (nodeId: string): THREE.Vector3 => {
      const base = nodeCoords.get(nodeId) ?? [0, 0, 0];
      if (activeBucklingMode) {
        const bs = activeBucklingMode.mode_shape[nodeId];
        if (!bs || buckleAmp === 0) return toThree(base);
        return toThree([
          base[0] + bs[0] * buckleAmp,
          base[1] + bs[1] * buckleAmp,
          base[2] + bs[2] * buckleAmp,
        ]);
      }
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

    // 2. Deformed extruded profiles (hollow pipes, box channels, authentic I-/H-beams)
    const jointAdded = new Set<string>();
    const nodePipeRadius = new Map<string, number>();
    const nodeDegree = new Map<string, number>();
    for (const el of analysis.mesh.elements) {
      nodeDegree.set(el.node_i_id, (nodeDegree.get(el.node_i_id) ?? 0) + 1);
      nodeDegree.set(el.node_j_id, (nodeDegree.get(el.node_j_id) ?? 0) + 1);
    }

    for (const el of analysis.mesh.elements) {
      const p1 = deformed(el.node_i_id);
      const p2 = deformed(el.node_j_id);
      const r =
        renderStyle === "line" ? 0.018 : Math.max(el.outer_diameter_m * 0.5, 0.042);
      const shape = el.profile_shape ?? (el.is_structural ? "box" : "pipe");
      nodePipeRadius.set(el.node_i_id, Math.max(el.outer_diameter_m * 0.5, 0.042));
      nodePipeRadius.set(el.node_j_id, Math.max(el.outer_diameter_m * 0.5, 0.042));

      const f = lcFields[el.id];
      let baseColor = new THREE.Color("#cbd5e1");
      if (resultField === "neutral") {
        baseColor = new THREE.Color(
          shape === "i_beam"
            ? "#64748b"
            : el.is_structural
            ? "#94a3b8"
            : el.is_bend
            ? "#94a3b8"
            : "#cbd5e1"
        );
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
        roughness: el.is_structural ? 0.34 : 0.36,
        metalness:
          el.is_structural && resultField === "neutral"
            ? 0.55
            : resultField === "neutral"
            ? 0.42
            : 0.22,
        emissive: isSelected ? new THREE.Color("#0284c7") : new THREE.Color("#000000"),
        emissiveIntensity: isSelected ? 0.4 : 0.0,
      });

      let beamMesh: THREE.Object3D | null = null;
      if (renderStyle === "line") {
        beamMesh = buildCylinder(p1, p2, r, mat);
      } else if (el.is_compensator) {
        const rOut = Math.max(el.outer_diameter_m * 0.5, 0.04);
        beamMesh = buildCompensatorBellows(p1, p2, rOut);
        mat.dispose();
      } else if (shape === "i_beam") {
        const bw = el.width_m ?? el.outer_diameter_m;
        const bh = el.height_m ?? el.outer_diameter_m;
        const tf = el.flange_thickness_m ?? el.wall_thickness_m ?? bh * 0.08;
        const tw = el.web_thickness_m ?? tf * 0.6;
        beamMesh = buildIBeam(p1, p2, bw, bh, tf, tw, mat);
      } else if (shape === "box") {
        const bw = el.width_m ?? el.outer_diameter_m;
        const bh = el.height_m ?? el.outer_diameter_m;
        const wt = el.wall_thickness_m ?? Math.min(bw, bh) * 0.08;
        beamMesh = buildHollowBox(p1, p2, bw, bh, wt, mat);
      } else {
        const rOut = Math.max(el.outer_diameter_m * 0.5, 0.032);
        const wt = el.wall_thickness_m ?? rOut * 0.14;
        beamMesh = buildHollowPipe(p1, p2, rOut, wt, mat);
      }

      if (beamMesh) {
        beamMesh.traverse((child) => {
          child.userData.elementId = el.id;
          if (child instanceof THREE.Mesh) pickableRef.current.push(child);
        });
        group.add(beamMesh);
      }

      // Skip cap spheres at open pipe ends (degree 1) so hollow wall thickness is visible!
      // Skip corner spheres on i_beam and compensator elements.
      for (const [nid, pt] of [
        [el.node_i_id, p1],
        [el.node_j_id, p2],
      ] as [string, THREE.Vector3][]) {
        if (jointAdded.has(nid)) continue;
        if (renderStyle === "3d" && (shape === "i_beam" || el.is_compensator)) continue;
        if (renderStyle === "3d" && shape === "pipe" && (nodeDegree.get(nid) ?? 0) < 2) continue;
        jointAdded.add(nid);
        const cornerGeom =
          shape === "box" && renderStyle === "3d"
            ? (() => {
                const w = Math.max(el.width_m ?? el.outer_diameter_m, 0.042);
                return new THREE.BoxGeometry(w, w, w);
              })()
            : new THREE.SphereGeometry(renderStyle === "line" ? 0.036 : r * 1.01, 14, 12);
        const sp = new THREE.Mesh(
          cornerGeom,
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

    // 4a. Mode 1: Applied external load case forces (Lastfall / Einwirkungen)
    const showApplied = forceMode === "applied" || forceMode === "both";
    const showAnchors = forceMode === "reactions" || forceMode === "both";
    const activeLcKind = loadCases.find((l) => l.id === activeLoadCaseId)?.kind ?? "";
    const isEnvLc = activeLcKind === "seismic_spectrum";

    if (showApplied) {
      const applied = analysis.applied_loads?.[activeLoadCaseId];
      if (applied) {
        const loadColor = theme === "light" ? 0xea580c : 0xf97316;
        const elemLoads = applied.element_loads;
        const stride = Math.max(1, Math.ceil(elemLoads.length / 16));
        const sampled = elemLoads.filter((_, i) => i % stride === 0 || i === elemLoads.length - 1);

        const distTailPts: THREE.Vector3[] = [];
        for (const elLoad of sampled) {
          const mid = toThree(elLoad.midpoint);
          const tan = toThree(elLoad.tangent).normalize();

          if (elLoad.load_kind === "distributed_force") {
            const qVec = toThree(elLoad.vector_n_per_m);
            const qMag = qVec.length();
            if (qMag < 1e-3) continue;
            const qDir = qVec.clone().normalize();
            const arrowLen = 0.55;
            const tail = mid.clone().sub(qDir.clone().multiplyScalar(arrowLen));
            group.add(new THREE.ArrowHelper(qDir, tail, arrowLen, loadColor, 0.14, 0.08));
            distTailPts.push(tail);
          } else if (elLoad.load_kind === "thermal_strain") {
            const isCooling = elLoad.scalar_value < 0;
            const thColor = isCooling ? 0x0284c7 : loadColor;
            const arrowLen = 0.28;
            const offset = 0.16;
            const pPlus = mid.clone().add(tan.clone().multiplyScalar(offset));
            const pMinus = mid.clone().sub(tan.clone().multiplyScalar(offset));
            if (isCooling) {
              group.add(
                new THREE.ArrowHelper(
                  tan.clone().negate(),
                  pPlus.clone().add(tan.clone().multiplyScalar(arrowLen)),
                  arrowLen,
                  thColor,
                  0.11,
                  0.06
                )
              );
              group.add(
                new THREE.ArrowHelper(
                  tan.clone(),
                  pMinus.clone().sub(tan.clone().multiplyScalar(arrowLen)),
                  arrowLen,
                  thColor,
                  0.11,
                  0.06
                )
              );
            } else {
              group.add(new THREE.ArrowHelper(tan.clone(), pPlus, arrowLen, thColor, 0.11, 0.06));
              group.add(
                new THREE.ArrowHelper(tan.clone().negate(), pMinus, arrowLen, thColor, 0.11, 0.06)
              );
            }
          } else if (elLoad.load_kind === "internal_pressure" && elLoad.scalar_value > 0) {
            const pColor = 0x9333ea;
            const ref =
              Math.abs(tan.y) > 0.9 ? new THREE.Vector3(1, 0, 0) : new THREE.Vector3(0, 1, 0);
            const u = new THREE.Vector3().crossVectors(tan, ref).normalize();
            const v = new THREE.Vector3().crossVectors(tan, u).normalize();
            for (const dir of [u, u.clone().negate(), v, v.clone().negate()]) {
              const start = mid.clone().add(dir.clone().multiplyScalar(0.08));
              group.add(new THREE.ArrowHelper(dir, start, 0.26, pColor, 0.09, 0.055));
            }
          }
        }

        if (distTailPts.length >= 2) {
          const envGeom = new THREE.BufferGeometry().setFromPoints(distTailPts);
          const envMat = new THREE.LineBasicMaterial({
            color: loadColor,
            transparent: true,
            opacity: 0.55,
          });
          group.add(new THREE.Line(envGeom, envMat));
        }

        // Nodal applied forces (e.g., water hammer thrusts, point loads)
        let maxNf = 0;
        for (const nl of applied.nodal_loads) {
          maxNf = Math.max(maxNf, Math.hypot(...nl.force_n));
        }
        if (maxNf > 1e-3) {
          for (const nl of applied.nodal_loads) {
            const fVec = toThree(nl.force_n);
            const mag = fVec.length();
            if (mag < 1e-2) continue;
            const len = 0.5 + 0.9 * (mag / maxNf);
            const dir = fVec.clone().normalize();
            group.add(new THREE.ArrowHelper(dir, toThree(nl.coords), len, loadColor, 0.22, 0.12));
          }
        }
      }
    }

    // 4b. Mode 2: Resulting support & anchor loads transferred into structure (F_anchor = -R_pipe)
    if (showAnchors && lcRes) {
      let maxF = 0;
      for (const r of Object.values(lcRes.support_reactions)) {
        maxF = Math.max(maxF, Math.hypot(r.fx, r.fy, r.fz));
      }
      if (maxF > 1e-3) {
        for (const sup of analysis.mesh.supports) {
          const reac = lcRes.support_reactions[sup.support_id];
          if (!reac) continue;
          // Load transferred from pipe into building/anchor = -R_pipe
          const anchor = computeAnchorLoad(
            reac,
            sup.support_type,
            160,
            isEnvLc,
            sup.support_id
          );
          const fVec = toThree([anchor.fx, anchor.fy, anchor.fz]);
          const mag = fVec.length();
          const origin = toThree(sup.coords);
          const color =
            sup.support_id === selectedSupportId ? 0xeab308 : 0xdc2626;

          if (mag >= 1e-2) {
            const dir = fVec.clone().normalize();
            const len = 0.48 + 0.95 * (mag / maxF);
            group.add(new THREE.ArrowHelper(dir, origin, len, color, 0.22, 0.115));
            if (isEnvLc) {
              group.add(
                new THREE.ArrowHelper(
                  dir.clone().negate(),
                  origin,
                  len * 0.8,
                  color,
                  0.16,
                  0.09
                )
              );
            }
          }

          // Subtle ring moment indicator around anchor base when |M_anchor| > 10 Nm
          if (anchor.mTotalNm > 10) {
            const ring = new THREE.Mesh(
              new THREE.TorusGeometry(0.24, 0.018, 8, 28, Math.PI * 1.55),
              new THREE.MeshBasicMaterial({ color })
            );
            ring.rotation.x = Math.PI / 2;
            ring.position.copy(origin).add(new THREE.Vector3(0, -0.14, 0));
            group.add(ring);
          }
        }
      }
    }

    if (lastProjectRef.current !== analysis.results.project_id) {
      lastProjectRef.current = analysis.results.project_id;
      fitCamera();
    }
  }, [
    analysis,
    loadCases,
    activeLoadCaseId,
    resultField,
    renderStyle,
    theme,
    deformationScale,
    showGhost,
    showSupports,
    showSoilSprings,
    forceMode,
    selectedElementId,
    selectedSupportId,
    fieldMeta,
    activeBucklingMode,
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
              const lcObj = loadCases.find((l) => l.id === lcId);
              const lcName = lcObj?.name ?? lcId;
              const lcKind = lcObj?.kind ?? "";
              const r = lcData.support_reactions[selectedSupportId];
              return { lcId, lcName, lcKind, r };
            }
          );
          const activeLcKind = loadCases.find((l) => l.id === activeLoadCaseId)?.kind ?? "";
          return { sup, activeReac, activeLcKind, envCheck, allLcRows };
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
                : a.kind === "anchor"
                ? () => onSelectSupport(a.id.replace(/^anc_/, ""))
                : undefined
            }
          >
            {a.text}
          </div>
        ))}
      </div>

      {/* Active Buckling Mode Banner */}
      {activeBucklingMode && (
        <div
          className="buckle-banner"
          style={{
            borderColor: activeBucklingMode.load_factor <= 1.5 ? "var(--fail)" : "var(--warn)",
          }}
        >
          <span>
            <strong>Knickfigur Mode #{activeBucklingMode.mode_number}</strong> (
            {activeBucklingMode.load_case_id}) · λ_cr ={" "}
            <strong>{activeBucklingMode.load_factor.toFixed(2)}</strong> · N_cr ={" "}
            {(activeBucklingMode.critical_force_n / 1e3).toFixed(1)} kN
          </span>
          {onClearBucklingMode && (
            <button type="button" onClick={onClearBucklingMode}>
              ×
            </button>
          )}
        </div>
      )}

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
        <div className="segmented-group" role="group" aria-label="Kräfte-Modus">
          {(
            [
              ["applied", "1: Lastfall"],
              ["reactions", "2: Ankerkräfte"],
              ["both", "Beide"],
              ["none", "Aus"],
            ] as [ForceDisplayMode, string][]
          ).map(([mode, label]) => (
            <button
              key={mode}
              type="button"
              className={`seg-btn ${forceMode === mode ? "active" : ""}`}
              onClick={() => onChangeForceMode(mode)}
            >
              {label}
            </button>
          ))}
        </div>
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
        <button
          type="button"
          className="btn-ghost"
          onClick={() => centerPivot()}
          title="Dreh-/Translationszentrum auf Auswahl oder Modellmitte setzen (Doppelklick auf Rohr/Lager setzt Pivot frei)"
        >
          ⊙ Pivot
        </button>
        <button
          type="button"
          className={`btn-ghost btn-spacemouse ${spaceMouseStatus.connected ? "connected" : ""}`}
          onClick={() => void handleToggleSpaceMouse()}
          title={
            spaceMouseError
              ? `SpaceMouse-Fehler: ${spaceMouseError}`
              : spaceMouseStatus.connected
              ? `Verbunden (${spaceMouseStatus.mode === "webhid" ? "WebHID" : "Gamepad"}): ${spaceMouseStatus.deviceName} · Doppelklick: Pivot · Taste 1: Zoom Fit · Taste 2: Pivot zentrieren — Klicken zum Trennen`
              : "3Dconnexion SpaceMouse verbinden (WebHID in Brave/Chrome/Edge + Gamepad-Fallback) · Doppelklick setzt Pivot · Taste 1: Zoom Fit · Taste 2: Pivot"
          }
        >
          <span
            className={`status-led ${spaceMouseStatus.connected ? "online" : "offline"}`}
          />
          SpaceMouse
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

      {/* Force Legend & Active Load Case Summary */}
      {forceMode !== "none" && analysis && (
        <div className="force-legend">
          <div className="force-legend-keys">
            {(forceMode === "applied" || forceMode === "both") && (
              <span className="legend-chip">
                <span className="legend-swatch" style={{ background: "#ea580c" }} />
                1: Einwirkung auf Rohr
              </span>
            )}
            {(forceMode === "reactions" || forceMode === "both") && (
              <span className="legend-chip">
                <span className="legend-swatch" style={{ background: "#dc2626" }} />
                2: Ankerlast (Rohr → Bauwerk)
              </span>
            )}
          </div>
          {analysis.applied_loads?.[activeLoadCaseId]?.summary && (
            <div className="force-legend-summary">
              {analysis.applied_loads[activeLoadCaseId].summary}
            </div>
          )}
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

      {/* Support & Anchor Load-Transfer Inspector Card */}
      {selectedSupInfo && (
        <SupportLoadTransferCard
          support={selectedSupInfo.sup}
          project={project}
          supportConfig={
            project?.supports.find((s) => s.id === selectedSupInfo.sup.support_id) ?? null
          }
          canDelete={(project?.supports.length ?? 0) > 1}
          onUpdateSupport={onUpdateSupport}
          onDeleteSupport={onDeleteSupport}
          activeLoadCaseId={activeLoadCaseId}
          activeLoadCaseKind={selectedSupInfo.activeLcKind}
          activeReaction={selectedSupInfo.activeReac}
          envCheck={selectedSupInfo.envCheck}
          allLcRows={selectedSupInfo.allLcRows}
          loadCases={loadCases}
          onSelectLoadCase={onSelectLoadCase}
          onClose={() => onSelectSupport(null)}
        />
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
