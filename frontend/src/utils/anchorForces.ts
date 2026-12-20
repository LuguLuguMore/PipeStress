import type { SupportReaction } from "../types";

export interface AnchorLoadResult {
  fx: number;
  fy: number;
  fz: number;
  mx: number;
  my: number;
  mz: number;
  fTotalN: number;
  vHorizN: number;
  mTotalNm: number;
  verticalMode: "compression" | "tension" | "neutral";
  boltTensionMaxN: number;
  boltShearMaxN: number;
  isEnvelope: boolean;
}

/**
 * Convert solver reaction acting on the pipe (+R) into the resulting load
 * transferred from the pipe into the support/building structure (F_anchor = -R),
 * plus a simplified 4-bolt square baseplate anchor force estimate.
 */
export function computeAnchorLoad(
  reac: SupportReaction | { fx: number; fy: number; fz: number; mx: number; my: number; mz: number },
  supportType: string,
  boltSpacingMm = 160,
  isEnvelope = false,
  supportId = ""
): AnchorLoadResult {
  const fx = isEnvelope ? Math.abs(reac.fx) : -reac.fx;
  const fy = isEnvelope ? Math.abs(reac.fy) : -reac.fy;
  const fz = isEnvelope ? Math.abs(reac.fz) : -reac.fz;
  const mx = isEnvelope ? Math.abs(reac.mx) : -reac.mx;
  const my = isEnvelope ? Math.abs(reac.my) : -reac.my;
  const mz = isEnvelope ? Math.abs(reac.mz) : -reac.mz;

  const vHorizN = Math.hypot(fx, fy);
  const fTotalN = Math.hypot(fx, fy, fz);
  const mTotalNm = Math.hypot(mx, my, mz);

  const isCeiling = supportType === "SpringHanger" || supportId.startsWith("ANC_");

  let verticalMode: "compression" | "tension" | "neutral" = "neutral";
  if (Math.abs(fz) >= 1.0) {
    if (isEnvelope) {
      verticalMode = "tension";
    } else if (isCeiling) {
      // Ceiling hanger or ANC_* anchor: downward load on beam (fz < 0) pulls ceiling in tension
      verticalMode = fz < 0 ? "tension" : "compression";
    } else {
      // Floor / pedestal support: downward load pushes pedestal in compression
      verticalMode = fz < 0 ? "compression" : "tension";
    }
  }

  const a = Math.max(boltSpacingMm / 1000, 0.04);
  const nPull = isEnvelope ? Math.abs(fz) : isCeiling ? -fz : fz;

  const boltTensionMaxN = Math.max(0, nPull / 4 + (Math.abs(mx) + Math.abs(my)) / (2 * a));
  const boltShearMaxN = vHorizN / 4 + Math.abs(mz) / (2 * Math.SQRT2 * a);

  return {
    fx,
    fy,
    fz,
    mx,
    my,
    mz,
    fTotalN,
    vHorizN,
    mTotalNm,
    verticalMode,
    boltTensionMaxN,
    boltShearMaxN,
    isEnvelope,
  };
}
