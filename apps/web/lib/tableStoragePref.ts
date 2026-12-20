export type TableStorageMode = "session" | "browser";

const KEY = "peggy.tableStorage";

export function getTableStorageMode(): TableStorageMode {
  if (typeof window === "undefined") return "browser";
  const v = window.localStorage.getItem(KEY);
  return v === "session" ? "session" : "browser";
}

export function setTableStorageMode(mode: TableStorageMode): void {
  window.localStorage.setItem(KEY, mode);
}