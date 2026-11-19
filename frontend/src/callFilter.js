const DATE_PATTERN = /^(\d{4})-(\d{2})-(\d{2})$/;

export const EMPTY_FILTERS = {
  query: "",
  status: "all",
  representativeId: "",
  dateFrom: "",
  dateTo: "",
};

function asText(value) {
  return typeof value === "string" ? value : "";
}

function fold(value) {
  return asText(value).toLocaleLowerCase("tr-TR");
}

function matchesQuery(call, query) {
  const needle = fold(query).trim();
  if (!needle) {
    return true;
  }
  const haystack = [call?.callId, call?.representativeName, call?.representativeId]
    .map(fold)
    .join("\n");
  return haystack.includes(needle);
}

function matchesStatus(call, status) {
  if (!status || status === "all") {
    return true;
  }
  const processingStatus = call?.processingStatus;
  if (status === "completed") {
    return processingStatus === "Completed";
  }
  if (status === "queue") {
    return processingStatus === "Pending" || processingStatus === "Processing";
  }
  if (status === "roleReview") {
    return processingStatus === "Role Review";
  }
  if (status === "failed") {
    return processingStatus === "Failed";
  }
  if (status === "mismatch") {
    return call?.csatMismatchFlag === true;
  }
  if (status === "knockout") {
    return call?.knockoutFailed === true;
  }
  if (status === "escalation") {
    return call?.escalationRisk === true;
  }
  return true;
}

function matchesRepresentative(call, representativeId) {
  if (!representativeId) {
    return true;
  }
  return call?.representativeId === representativeId;
}

function isIsoDate(value) {
  return typeof value === "string" && DATE_PATTERN.test(value);
}

function matchesDate(call, dateFrom, dateTo) {
  const from = isIsoDate(dateFrom) ? dateFrom : "";
  const to = isIsoDate(dateTo) ? dateTo : "";
  if (from && to && from > to) {
    return false;
  }
  if (!from && !to) {
    return true;
  }
  if (!isIsoDate(call?.callDate)) {
    return false;
  }
  if (from && call.callDate < from) {
    return false;
  }
  if (to && call.callDate > to) {
    return false;
  }
  return true;
}

export function filterCalls(calls, filters = {}) {
  const list = Array.isArray(calls) ? calls : [];
  return list.filter(
    (call) =>
      matchesQuery(call, filters.query ?? "") &&
      matchesStatus(call, filters.status ?? "all") &&
      matchesRepresentative(call, filters.representativeId ?? "") &&
      matchesDate(call, filters.dateFrom ?? "", filters.dateTo ?? ""),
  );
}

function sameIdentity(name, id) {
  const label = typeof name === "string" ? name.trim() : "";
  const key = typeof id === "string" ? id.trim() : "";
  return label !== "" && label === key;
}

export function representativeOptions(calls) {
  const seen = new Map();
  for (const call of Array.isArray(calls) ? calls : []) {
    const id = call?.representativeId;
    if (typeof id !== "string" || id.trim() === "" || seen.has(id)) {
      continue;
    }
    const stored = typeof call.representativeName === "string" ? call.representativeName.trim() : "";
    const name = stored || id;
    const label = sameIdentity(name, id) ? name : `${name} (${id})`;
    seen.set(id, { representativeId: id, name, label });
  }
  return [...seen.values()].sort((left, right) => left.name.localeCompare(right.name, "tr"));
}
