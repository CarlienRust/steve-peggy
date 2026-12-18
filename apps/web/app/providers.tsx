"use client";

import { QueryClientProvider } from "@tanstack/react-query";
import { CssBaseline, ThemeProvider } from "@mui/material";
import { ReactNode, useEffect, useMemo, useState } from "react";
import { MuiEmotionCache } from "@/components/MuiEmotionCache";
import { createPeggyTheme } from "@/theme/peggyTheme";
import { AuthSessionBridge } from "@/lib/authContext";
import { makeQueryClient } from "@/lib/queryClient";
import { setupQueryVisibilityRecovery } from "@/lib/queryVisibilityRecovery";

export function Providers({
  children,
  initialUserId,
}: {
  children: ReactNode;
  initialUserId?: string | null;
}) {
  const theme = useMemo(() => createPeggyTheme(), []);
  const [client] = useState(() => makeQueryClient());

  useEffect(() => setupQueryVisibilityRecovery(client), [client]);

  return (
    <QueryClientProvider client={client}>
      <MuiEmotionCache>
        <ThemeProvider theme={theme}>
          <CssBaseline />
          <AuthSessionBridge initialUserId={initialUserId}>{children}</AuthSessionBridge>
        </ThemeProvider>
      </MuiEmotionCache>
    </QueryClientProvider>
  );
}
