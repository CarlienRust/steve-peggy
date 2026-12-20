/** Simple power sketches (Cohen 1988; normal approx). Not a substitute for specialist software. */

export type PowerInputs = {
  analysisType: "two_means" | "proportion" | "simple_linear";
  alpha: number;
  effectSize: number;
  groups: number;
  expectedN: number;
  baselineRate?: number;
};

export type PowerResult = {
  power?: number;
  requiredN?: number;
  note: string;
};

function normalCdf(z: number): number {
  const t = 1 / (1 + 0.2316419 * Math.abs(z));
  const d = 0.3989423 * Math.exp((-z * z) / 2);
  const p =
    d *
    t *
    (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274))));
  return z > 0 ? 1 - p : p;
}

export function computePower(inputs: PowerInputs): PowerResult {
  const n = inputs.expectedN;
  if (!Number.isFinite(n) || n < 4) {
    return { note: "Set expected N on Samples." };
  }
  const alpha = inputs.alpha > 0 && inputs.alpha < 1 ? inputs.alpha : 0.05;
  const zAlpha = 1.96;
  const d = inputs.effectSize;
  if (inputs.analysisType === "two_means") {
    const groups = Math.max(2, inputs.groups || 2);
    const nPer = n / groups;
    if (!Number.isFinite(d) || d <= 0) {
      return { note: "Enter Cohen's d (e.g. 0.5)." };
    }
    const ncp = d * Math.sqrt(nPer / 2);
    const power = 1 - normalCdf(zAlpha - ncp) + normalCdf(-zAlpha - ncp);
    const requiredN = Math.ceil(groups * 2 * ((zAlpha + 0.84) / d) ** 2);
    return {
      power: Math.min(0.999, Math.max(0, power)),
      requiredN,
      note: "Two-group mean difference (equal n, approximate).",
    };
  }
  if (inputs.analysisType === "proportion") {
    const p0 = inputs.baselineRate ?? 0.5;
    if (p0 <= 0 || p0 >= 1 || !Number.isFinite(d)) {
      return { note: "Enter baseline rate (0–1) and effect (risk difference)." };
    }
    const p1 = Math.min(0.99, Math.max(0.01, p0 + d));
    const se = Math.sqrt((p0 * (1 - p0) + p1 * (1 - p1)) / n);
    if (se <= 0) return { note: "Check baseline rate and N." };
    const z = Math.abs(p1 - p0) / se;
    const power = 1 - normalCdf(zAlpha - z) + normalCdf(-zAlpha - z);
    const requiredN = Math.ceil(
      ((zAlpha + 0.84) ** 2 * (p0 * (1 - p0) + p1 * (1 - p1))) / (p1 - p0) ** 2
    );
    return { power: Math.min(0.999, power), requiredN, note: "Two-proportion comparison (normal approx)." };
  }
  if (!Number.isFinite(d) || d <= 0) {
    return { note: "Enter Cohen's f² for the regression model." };
  }
  const f2 = d;
  const lambda = n * f2;
  const power = 1 - normalCdf(zAlpha - Math.sqrt(lambda));
  const requiredN = Math.ceil(((zAlpha + 0.84) ** 2) / f2);
  return {
    power: Math.min(0.999, Math.max(0, power)),
    requiredN,
    note: "Single predictor linear model (f² approx).",
  };
}