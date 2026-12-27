import { formatScore } from "./present";

const PAGES = [
  { id: "page-calls", label: "Çağrılar", to: "/calls", kind: "page" },
  { id: "page-performance", label: "Performans", to: "/performance", kind: "page" },
  { id: "page-representatives", label: "Temsilciler", to: "/representatives", kind: "page" },
  { id: "page-questions", label: "Sorular", to: "/questions", kind: "page" },
  { id: "page-upload", label: "Çağrı Yükle", to: "/calls/upload", kind: "page" },
];

const store = {
  calls: [],
  representatives: [],
};

const listeners = new Set();

function emit() {
  const snapshot = readCatalog();
  for (const listener of listeners) {
    listener(snapshot);
  }
}

export function readCatalog() {
  return {
    calls: store.calls,
    representatives: store.representatives,
  };
}

export function publishCatalog(partial) {
  if (Array.isArray(partial?.calls)) {
    store.calls = partial.calls;
  }
  if (Array.isArray(partial?.representatives)) {
    const byId = new Map(store.representatives.map((item) => [item.representativeId, item]));
    for (const item of partial.representatives) {
      if (!item?.representativeId) {
        continue;
      }
      const previous = byId.get(item.representativeId) ?? {};
      const fullName = item.fullName || item.name || previous.fullName || previous.name || "";
      byId.set(item.representativeId, { ...previous, ...item, fullName });
    }
    store.representatives = [...byId.values()];
  }
  emit();
}

export function subscribeCatalog(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function resetCatalog() {
  store.calls = [];
  store.representatives = [];
  emit();
}

function fold(value) {
  return String(value ?? "").toLocaleLowerCase("tr-TR");
}

function callPaletteHint(call) {
  const parts = [call.callId];
  const score = formatScore(call.currentScore, "");
  if (score) {
    parts.push(score);
  }
  if (call.isManuallyOverridden) {
    parts.push("düzeltildi");
  }
  return parts.join(" · ");
}

export function paletteItems(query, catalog = readCatalog()) {
  const needle = fold(query).trim();
  const pages = PAGES.filter((page) => !needle || fold(page.label).includes(needle));
  const calls = (catalog.calls ?? [])
    .filter((call) => call?.processingStatus !== "Deleting")
    .filter((call) => {
      if (!needle) {
        return true;
      }
      const haystack = [call.callId, call.representativeName, call.representativeId].map(fold).join("\n");
      return haystack.includes(needle);
    })
    .slice(0, needle ? 12 : 8)
    .map((call) => ({
      id: `call-${call.callId}`,
      label: call.representativeName || call.callId,
      hint: callPaletteHint(call),
      to: `/calls/${call.callId}`,
      kind: "call",
    }));
  const representatives = (catalog.representatives ?? [])
    .filter((item) => {
      if (!needle) {
        return false;
      }
      const haystack = [item.fullName, item.name, item.representativeId, item.employeeCode].map(fold).join("\n");
      return haystack.includes(needle);
    })
    .slice(0, 8)
    .map((item) => ({
      id: `rep-${item.representativeId}`,
      label: item.fullName || item.name || item.representativeId,
      hint: "Performans",
      to: `/performance?representativeId=${encodeURIComponent(item.representativeId)}`,
      kind: "representative",
    }));
  return [...pages, ...calls, ...representatives];
}
