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
  if (status === "final") {
    return processingStatus === "Completed" && call?.evaluationStatus === "Final";
  }
  if (status === "review") {
    return (
      processingStatus === "Role Review"
      || processingStatus === "Failed"
      || call?.evaluationStatus === "Provisional"
    );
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

const PRIORITY_REASONS = [
  { rank: 1, reason: "Kritik İhlal", match: (call) => call?.knockoutFailed === true },
  { rank: 2, reason: "Eskalasyon Riski", match: (call) => call?.escalationRisk === true },
  { rank: 3, reason: "CSAT–Rubrik Çelişkisi", match: (call) => call?.csatMismatchFlag === true },
  {
    rank: 4,
    reason: "Geçici İnceleme",
    match: (call) => call?.evaluationStatus === "Provisional",
  },
  { rank: 5, reason: "Rol İncelemesi", match: (call) => call?.processingStatus === "Role Review" },
  { rank: 6, reason: "İşlem Başarısız", match: (call) => call?.processingStatus === "Failed" },
];

export const REVIEW_PRIORITY_LIMIT = 5;

function priorityOf(call) {
  if (!call || call.processingStatus === "Deleting") {
    return null;
  }
  return PRIORITY_REASONS.find((entry) => entry.match(call)) ?? null;
}

function priorityDate(call) {
  return isIsoDate(call?.callDate) ? call.callDate : "9999-99-99";
}

export function prioritizeCalls(calls, limit = REVIEW_PRIORITY_LIMIT) {
  const ranked = [];
  for (const call of Array.isArray(calls) ? calls : []) {
    const priority = priorityOf(call);
    if (!priority) {
      continue;
    }
    ranked.push({ call, rank: priority.rank, reason: priority.reason });
  }
  ranked.sort((left, right) => {
    if (left.rank !== right.rank) {
      return left.rank - right.rank;
    }
    const leftDate = priorityDate(left.call);
    const rightDate = priorityDate(right.call);
    if (leftDate !== rightDate) {
      return leftDate < rightDate ? -1 : 1;
    }
    return String(left.call?.callId ?? "").localeCompare(String(right.call?.callId ?? ""), "tr");
  });
  const cap = Number.isInteger(limit) && limit > 0 ? limit : REVIEW_PRIORITY_LIMIT;
  return ranked.slice(0, cap);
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

export function summarizeCalls(calls) {
  const list = (Array.isArray(calls) ? calls : []).filter((call) => call?.processingStatus !== "Deleting");
  let finalCount = 0;
  let knockoutCount = 0;
  let escalationCount = 0;
  let reviewCount = 0;
  for (const call of list) {
    if (call.knockoutFailed === true) {
      knockoutCount += 1;
    }
    if (call.escalationRisk === true) {
      escalationCount += 1;
    }
    if (call.processingStatus === "Completed" && call.evaluationStatus === "Final") {
      finalCount += 1;
    }
    if (
      call.processingStatus === "Role Review"
      || call.processingStatus === "Failed"
      || call.evaluationStatus === "Provisional"
    ) {
      reviewCount += 1;
    }
  }
  return {
    total: list.length,
    finalCount,
    knockoutCount,
    escalationCount,
    reviewCount,
  };
}

function sortValue(call, key) {
  if (key === "date") {
    return isIsoDate(call?.callDate) ? call.callDate : null;
  }
  if (key === "score") {
    return typeof call?.currentScore === "number" && !Number.isNaN(call.currentScore) ? call.currentScore : null;
  }
  if (key === "csat") {
    if (!call?.csatCount || typeof call.csatScore !== "number" || Number.isNaN(call.csatScore)) {
      return null;
    }
    return call.csatScore;
  }
  if (key === "gap") {
    if (call?.csatMismatchFlag !== true || !call?.csatCount) {
      return null;
    }
    if (typeof call.currentScore !== "number" || Number.isNaN(call.currentScore)) {
      return null;
    }
    if (typeof call.csatScore !== "number" || Number.isNaN(call.csatScore)) {
      return null;
    }
    return Math.abs(call.currentScore - call.csatScore * 20);
  }
  return null;
}

export function sortCalls(calls, sort) {
  const list = Array.isArray(calls) ? [...calls] : [];
  const key = sort?.key;
  if (key !== "date" && key !== "score" && key !== "csat" && key !== "gap") {
    return list;
  }
  const direction = sort?.direction === "desc" ? -1 : 1;
  list.sort((left, right) => {
    const leftValue = sortValue(left, key);
    const rightValue = sortValue(right, key);
    if (leftValue === null && rightValue === null) {
      return String(left?.callId ?? "").localeCompare(String(right?.callId ?? ""), "tr");
    }
    if (leftValue === null) {
      return 1;
    }
    if (rightValue === null) {
      return -1;
    }
    if (leftValue < rightValue) {
      return -1 * direction;
    }
    if (leftValue > rightValue) {
      return 1 * direction;
    }
    return String(left?.callId ?? "").localeCompare(String(right?.callId ?? ""), "tr");
  });
  return list;
}
