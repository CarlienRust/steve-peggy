import { QueryClient } from "@tanstack/react-query";

/** Lists and project metadata. */
export const STALE_TIME_LIST = 60_000;
/** Health / config. */
export const STALE_TIME_STATIC = 5 * 60_000;
export const GC_TIME = 5 * 60_000;

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: STALE_TIME_LIST,
        gcTime: GC_TIME,
        retry: 2,
        networkMode: "always",
        refetchOnWindowFocus: false,
        refetchOnReconnect: true,
      },
    },
  });
}
