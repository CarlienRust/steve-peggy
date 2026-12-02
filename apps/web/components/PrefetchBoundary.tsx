import { HydrationBoundary } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { prefetchPageState, type PrefetchExtra } from "@/lib/prefetchQueries";

export async function PrefetchBoundary({
  children,
  extra,
}: {
  children: ReactNode;
  extra?: PrefetchExtra;
}) {
  let state;
  try {
    state = await prefetchPageState(extra);
  } catch {
    state = undefined;
  }
  return <HydrationBoundary state={state}>{children}</HydrationBoundary>;
}
