"use client";

import { useMemo } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Box, Tab, Tabs } from "@mui/material";
import { PageHeader } from "@/components/PageHeader";
import { SecuritySettingsPanel } from "@/features/settings/SecuritySettingsPanel";
import { SetupChecksPanel } from "@/features/settings/SetupChecksPanel";

type SettingsTab = "security" | "setup";

export function SettingsFeature() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const tab: SettingsTab = useMemo(() => {
    const t = searchParams.get("tab");
    return t === "setup" ? "setup" : "security";
  }, [searchParams]);

  const setTab = (next: SettingsTab) => {
    router.replace(next === "security" ? "/settings" : `/settings?tab=${next}`);
  };

  return (
    <Box sx={{ maxWidth: 960, mx: "auto", p: { xs: 2, md: 3 } }}>
      <PageHeader title="Settings" description="Security and environment checks." />
      <Tabs value={tab} onChange={(_, v) => setTab(v as SettingsTab)} sx={{ mt: 2, mb: 2 }}>
        <Tab value="security" label="Security" sx={{ textTransform: "none" }} />
        <Tab value="setup" label="Setup check" sx={{ textTransform: "none" }} />
      </Tabs>
      {tab === "security" ? <SecuritySettingsPanel /> : <SetupChecksPanel />}
    </Box>
  );
}