"use client";

import { useMemo } from "react";
import {
  FormControl,
  InputLabel,
  MenuItem,
  Paper,
  Select,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { InfoTip } from "@/components/InfoTip";
import { computePower, type PowerInputs } from "@/lib/powerCalc";
import type { StudyDesignPower } from "@/lib/studyDesign";

export function PowerPlanPanel({
  expectedN,
  power,
  onChange,
  compact,
}: {
  expectedN?: string;
  power?: StudyDesignPower;
  onChange: (next: StudyDesignPower) => void;
  compact?: boolean;
}) {
  const inputs: PowerInputs = {
    analysisType: power?.analysisType ?? "two_means",
    alpha: Number(power?.alpha ?? "0.05") || 0.05,
    effectSize: Number(power?.effectSize ?? "") || NaN,
    groups: Number(power?.groups ?? "2") || 2,
    expectedN: Number(expectedN ?? "") || NaN,
    baselineRate: power?.baselineRate != null ? Number(power.baselineRate) : undefined,
  };
  const result = useMemo(() => computePower(inputs), [inputs]);

  const patch = (partial: Partial<StudyDesignPower>) =>
    onChange({ ...power, ...partial, computed: { power: result.power, requiredN: result.requiredN, note: result.note } });

  return (
    <Paper variant="outlined" sx={{ p: compact ? 1.5 : 2 }}>
      <Stack direction="row" spacing={0.5} alignItems="center" sx={{ mb: 1 }}>
        <Typography fontWeight={600}>Power</Typography>
        <InfoTip title="Sketch only. Confirm in G*Power or similar." />
      </Stack>
      <Stack direction={{ xs: "column", sm: "row" }} spacing={1} flexWrap="wrap" useFlexGap sx={{ mb: 1.5 }}>
        <FormControl size="small" sx={{ minWidth: 200 }}>
          <InputLabel>Analysis</InputLabel>
          <Select
            label="Analysis"
            value={power?.analysisType ?? "two_means"}
            onChange={(e) => patch({ analysisType: e.target.value as StudyDesignPower["analysisType"] })}
          >
            <MenuItem value="two_means">Two-group means</MenuItem>
            <MenuItem value="proportion">Two proportions</MenuItem>
            <MenuItem value="simple_linear">Simple linear</MenuItem>
          </Select>
        </FormControl>
        <TextField
          size="small"
          label="Alpha"
          value={power?.alpha ?? "0.05"}
          onChange={(e) => patch({ alpha: e.target.value })}
          sx={{ width: 100 }}
        />
        <TextField
          size="small"
          label={power?.analysisType === "simple_linear" ? "f²" : power?.analysisType === "proportion" ? "Risk diff" : "Cohen d"}
          value={power?.effectSize ?? ""}
          onChange={(e) => patch({ effectSize: e.target.value })}
          sx={{ width: 120 }}
        />
        {power?.analysisType === "two_means" ? (
          <TextField
            size="small"
            label="Groups"
            value={power?.groups ?? "2"}
            onChange={(e) => patch({ groups: e.target.value })}
            sx={{ width: 90 }}
          />
        ) : null}
        {power?.analysisType === "proportion" ? (
          <TextField
            size="small"
            label="Baseline rate"
            value={power?.baselineRate ?? "0.5"}
            onChange={(e) => patch({ baselineRate: e.target.value })}
            sx={{ width: 130 }}
          />
        ) : null}
      </Stack>
      <Typography variant="body2" color="text.secondary">
        Planned N: {expectedN?.trim() || "—"} (from Samples).
      </Typography>
      {result.power != null ? (
        <Typography variant="body2" sx={{ mt: 0.5 }}>
          Approx. power {(result.power * 100).toFixed(0)}%. Target N ≈ {result.requiredN}. {result.note}
        </Typography>
      ) : (
        <Typography variant="body2" sx={{ mt: 0.5 }}>
          {result.note}
        </Typography>
      )}
    </Paper>
  );
}