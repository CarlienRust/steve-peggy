"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Alert,
  Box,
  FormControl,
  FormControlLabel,
  Paper,
  Radio,
  RadioGroup,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import { PageHeader } from "@/components/PageHeader";
import { peggyApi } from "@/lib/api";
import { getTableStorageMode, setTableStorageMode, type TableStorageMode } from "@/lib/tableStoragePref";

export function SecuritySettingsFeature() {
  const [mode, setMode] = useState<TableStorageMode>(() => getTableStorageMode());
  const events = useQuery({
    queryKey: ["ai-events"],
    queryFn: () => peggyApi.listAiEvents(80),
  });

  return (
    <Box sx={{ maxWidth: 960, mx: "auto", p: { xs: 2, md: 3 } }}>
      <PageHeader title="Security" description="Data location and AI audit metadata." />
      <Stack spacing={2.5} sx={{ mt: 2 }}>
        <Paper variant="outlined" sx={{ p: 2 }}>
          <Typography fontWeight={600} sx={{ mb: 1 }}>
            Analysis tables
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
            Corpus PDFs and ethics files always use the server. JWT stays in cookies.
          </Typography>
          <FormControl>
            <RadioGroup
              value={mode}
              onChange={(_, v) => {
                const next = v as TableStorageMode;
                setMode(next);
                setTableStorageMode(next);
              }}
            >
              <FormControlLabel value="browser" control={<Radio />} label="Keep sample tables in this browser (IndexedDB)" />
              <FormControlLabel value="session" control={<Radio />} label="Session only — clear tables when the tab closes" />
            </RadioGroup>
          </FormControl>
        </Paper>
        <Paper variant="outlined" sx={{ p: 2 }}>
          <Typography fontWeight={600} sx={{ mb: 1 }}>
            AI activity (metadata)
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
            No prompt or response text is stored.
          </Typography>
          {events.isError ? <Alert severity="error">Could not load audit log.</Alert> : null}
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Time</TableCell>
                <TableCell>Kind</TableCell>
                <TableCell>Action</TableCell>
                <TableCell>Chars</TableCell>
                <TableCell>Saved to</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {(events.data?.events ?? []).length === 0 ? (
                <TableRow>
                  <TableCell colSpan={5}>
                    <Typography variant="body2" color="text.secondary">
                      No events yet.
                    </Typography>
                  </TableCell>
                </TableRow>
              ) : (
                (events.data?.events ?? []).map((row) => (
                  <TableRow key={String(row.id)}>
                    <TableCell>{String(row.created_at ?? "").slice(0, 19)}</TableCell>
                    <TableCell>{String(row.kind ?? "")}</TableCell>
                    <TableCell>{String(row.action ?? "")}</TableCell>
                    <TableCell>{row.char_count ?? 0}</TableCell>
                    <TableCell>{row.saved_to ? String(row.saved_to) : row.saved ? "yes" : "—"}</TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </Paper>
      </Stack>
    </Box>
  );
}