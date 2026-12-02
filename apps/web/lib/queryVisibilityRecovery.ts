import { focusManager, type QueryClient } from "@tanstack/react-query";

function recoverActiveQueries(queryClient: QueryClient) {
  if (typeof document !== "undefined" && document.hidden) return;
  focusManager.setFocused(true);
  const active = queryClient.getQueryCache().findAll({ type: "active" });
  for (const query of active) {
    if (query.state.fetchStatus === "fetching") continue;
    const needsRefetch =
      query.state.status !== "success" || query.state.data === undefined || query.isStale();
    if (needsRefetch) {
      void queryClient.refetchQueries({ queryKey: query.queryKey, type: "active" });
    }
  }
}

export function setupQueryVisibilityRecovery(queryClient: QueryClient) {
  if (typeof document === "undefined") return () => {};

  const onVisible = () => {
    if (document.hidden) return;
    setTimeout(() => recoverActiveQueries(queryClient), 0);
  };

  document.addEventListener("visibilitychange", onVisible);
  window.addEventListener("pageshow", onVisible);
  return () => {
    document.removeEventListener("visibilitychange", onVisible);
    window.removeEventListener("pageshow", onVisible);
  };
}
