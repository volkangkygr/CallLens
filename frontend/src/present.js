export const SCORE_EMPTY = "Henüz yok";
export const REPORT_EMPTY = "Gösterilecek veri yok";

const SENTIMENT_TEXT = {
  positive: "Olumlu",
  neutral: "Nötr",
  negative: "Gergin",
  angry: "Öfkeli",
};

export function formatOneDecimal(score) {
  return score.toLocaleString("tr-TR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
}

export function formatScore(score, empty = SCORE_EMPTY) {
  if (typeof score !== "number" || Number.isNaN(score)) {
    return empty;
  }
  return formatOneDecimal(score);
}

export function scoreMeterModel(score, empty = SCORE_EMPTY) {
  if (typeof score !== "number" || Number.isNaN(score)) {
    return { label: empty, percent: null };
  }
  return {
    label: formatOneDecimal(score),
    percent: Math.max(0, Math.min(100, score)),
  };
}

export function rubricBarPercent(success) {
  if (typeof success !== "number" || Number.isNaN(success)) {
    return null;
  }
  return Math.max(0, Math.min(100, success));
}

export function csatFills(average) {
  if (typeof average !== "number" || Number.isNaN(average)) {
    return null;
  }
  const clamped = Math.max(0, Math.min(5, average));
  return Array.from({ length: 5 }, (_, index) => {
    const raw = clamped - index;
    if (raw >= 1) {
      return 1;
    }
    if (raw <= 0) {
      return 0;
    }
    return raw;
  });
}

export function csatLabel(average, voteCount, empty = SCORE_EMPTY) {
  if (typeof average !== "number" || Number.isNaN(average) || !voteCount) {
    return { label: empty, fills: null, votes: "" };
  }
  const votes = voteCount === 1 ? "1 oy" : `${voteCount} oy`;
  return {
    label: `${formatOneDecimal(average)} / 5`,
    fills: csatFills(average),
    votes,
  };
}

export function comparisonSeries(representatives) {
  return (Array.isArray(representatives) ? representatives : []).map((item) => ({
    representativeId: item.representativeId,
    name: item.name,
    rubricPercent: rubricBarPercent(item.average),
    csatFills: item.csatVoteCount ? csatFills(item.csatAverage) : null,
    csatText: csatLabel(item.csatAverage, item.csatVoteCount).label,
  }));
}

export function isLocalHostname(hostname) {
  return hostname === "localhost" || hostname === "127.0.0.1";
}

function normalizePublicOrigin(origin) {
  if (typeof origin !== "string") {
    return "";
  }
  const trimmed = origin.trim();
  if (!trimmed) {
    return "";
  }
  return trimmed.replace(/\/$/, "");
}

export function csatPublicOrigin(envOrigin, windowOrigin = "") {
  const normalizedWindow = normalizePublicOrigin(windowOrigin);
  if (normalizedWindow) {
    try {
      if (!isLocalHostname(new URL(normalizedWindow).hostname)) {
        return normalizedWindow;
      }
    } catch {
      // ignore
    }
  }
  const fromEnv = normalizePublicOrigin(envOrigin);
  if (fromEnv) {
    return fromEnv;
  }
  return "";
}

export function formatCallDate(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) {
    return value ?? "";
  }
  return `${match[3]}.${match[2]}.${match[1]}`;
}

/** Kısa grafik ekseni: gg.aa */
export function shortChartCallDate(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) {
    return formatCallDate(value);
  }
  return `${match[3]}.${match[2]}`;
}

export function formatSeconds(value) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "—";
  }
  return `${formatOneDecimal(value)} sn`;
}

export function formatMinutesSeconds(value) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "—";
  }
  if (value < 60) {
    return `${formatOneDecimal(value)} sn`;
  }
  const minutes = Math.floor(value / 60);
  let seconds = Math.round(value - minutes * 60);
  let wholeMinutes = minutes;
  if (seconds >= 60) {
    wholeMinutes += 1;
    seconds = 0;
  }
  if (seconds === 0) {
    return `${wholeMinutes} dk`;
  }
  return `${wholeMinutes} dk ${seconds} sn`;
}

export function formatShare(value) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "—";
  }
  return `${formatOneDecimal(value * 100)}%`;
}

export function formatPercent(value, empty = REPORT_EMPTY) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return empty;
  }
  return `${formatOneDecimal(value)}%`;
}

export function formatDeviation(value, empty = REPORT_EMPTY) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return empty;
  }
  const text = formatOneDecimal(Math.abs(value));
  if (value > 0) {
    return `+${text}`;
  }
  if (value < 0) {
    return `-${text}`;
  }
  return text;
}

export function sameIdentity(name, id) {
  const label = typeof name === "string" ? name.trim() : "";
  const key = typeof id === "string" ? id.trim() : "";
  return label !== "" && label === key;
}

export function scoreWithAi(call) {
  const current = formatScore(call.currentScore);
  if (!call.isManuallyOverridden || typeof call.originalScore !== "number") {
    return current;
  }
  return `${current} (AI: ${formatScore(call.originalScore)})`;
}

const STATUS_BADGES = {
  Pending: { label: "Beklemede", tone: "neutral" },
  Processing: { label: "İşleniyor", tone: "neutral" },
  "Role Review": { label: "Rol İncelemesi", tone: "warning" },
  Failed: { label: "Başarısız", tone: "danger" },
  Deleting: { label: "Siliniyor", tone: "danger" },
};

export function callBadge(call) {
  if (call.processingStatus === "Completed") {
    if (call.evaluationStatus === "Provisional") {
      return { label: "Geçici", tone: "warning" };
    }
    return null;
  }
  return STATUS_BADGES[call.processingStatus] ?? null;
}

export function scoreThreshold(score) {
  if (typeof score !== "number" || Number.isNaN(score)) {
    return null;
  }
  if (score >= 85) {
    return "success";
  }
  if (score >= 50) {
    return "warning";
  }
  return "danger";
}

export function targetGapSentence(score, target = 85) {
  if (typeof score !== "number" || Number.isNaN(score)) {
    return "";
  }
  const delta = score - target;
  const amount = formatOneDecimal(Math.abs(delta));
  if (delta < -0.049) {
    return `Hedefin ${amount} puan altında`;
  }
  if (delta > 0.049) {
    return `Hedefin ${amount} puan üstünde`;
  }
  return "Hedefte";
}

export function criterionHeadline(item) {
  const text = typeof item?.text === "string" ? item.text.trim() : "";
  return text || item?.label || "Ölçüt";
}

export function formatSummaryClipboard(report, { knockoutCount = null } = {}) {
  const average = report?.companyAverage;
  const weakest = sortCriteria(report?.criteria ?? [])
    .filter((item) => typeof item?.success === "number" && !Number.isNaN(item.success))
    .slice(0, 2);
  const weakText = weakest.length
    ? weakest.map((item) => `${criterionHeadline(item)} (${formatScore(item.success)})`).join(", ")
    : "—";
  const violation = typeof knockoutCount === "number" && !Number.isNaN(knockoutCount) ? String(knockoutCount) : "—";
  const mismatch = typeof report?.companyCsatMismatchCount === "number" ? report.companyCsatMismatchCount : 0;
  return [
    `Şirket ortalaması: ${formatScore(average, "—")}`,
    typeof average === "number" && !Number.isNaN(average) ? targetGapSentence(average) : "Hedef farkı yok",
    `En zayıf ölçütler: ${weakText}`,
    `Kritik ihlal: ${violation}`,
    `Uyumsuzluk: ${mismatch}`,
  ].join("\n");
}

export function signalLayers(call) {
  const risk = [];
  if (call?.escalationRisk) {
    risk.push({ id: "escalation", label: "Eskalasyon Riski" });
  }
  if (call?.csatMismatchFlag) {
    risk.push({ id: "mismatch", label: "Uyumsuz" });
  }
  return {
    violation: call?.knockoutFailed ? "Kritik İhlal" : "",
    risk,
    sentiment: SENTIMENT_TEXT[call?.sentiment] || "",
  };
}

export function mismatchText(call) {
  if (call?.csatMismatchFlag !== true || !call?.csatCount) {
    return "";
  }
  const score = formatScore(call.currentScore, "");
  const csat = formatScore(call.csatScore, "");
  if (!score || !csat) {
    return "";
  }
  return `Puan ${score} ↔ CSAT ${csat}`;
}

const ATTENTION_PRIORITY = {
  failed: 0,
  deleting: 1,
  role: 2,
  pending: 3,
  processing: 4,
  knockout: 5,
  provisional: 6,
  escalation: 7,
  mismatch: 8,
};

export function attentionItems(call) {
  if (!call) {
    return [];
  }
  const items = [];
  const status = call.processingStatus;
  if (status === "Failed") {
    items.push({ id: "failed", label: "Başarısız", tone: "danger" });
  } else if (status === "Deleting") {
    items.push({ id: "deleting", label: "Siliniyor", tone: "danger" });
  } else if (status === "Role Review") {
    items.push({ id: "role", label: "Rol İncelemesi", tone: "warning" });
  } else if (status === "Pending") {
    items.push({ id: "pending", label: "Beklemede", tone: "neutral" });
  } else if (status === "Processing") {
    items.push({ id: "processing", label: "İşleniyor", tone: "neutral" });
  }
  const workflow = callBadge(call);
  if (workflow && status === "Completed") {
    items.push({ id: "provisional", label: workflow.label, tone: workflow.tone });
  }
  if (call.knockoutFailed) {
    items.push({ id: "knockout", label: "Kritik İhlal", tone: "danger" });
  }
  if (call.escalationRisk) {
    items.push({ id: "escalation", label: "Eskalasyon", tone: "warning" });
  }
  if (call.csatMismatchFlag) {
    const detail = mismatchText(call);
    items.push({
      id: "mismatch",
      label: "Uyumsuz",
      tone: "warning",
      title: detail || "Puan ile CSAT ayrışıyor",
    });
  }
  items.sort((left, right) => {
    const delta = (ATTENTION_PRIORITY[left.id] ?? 50) - (ATTENTION_PRIORITY[right.id] ?? 50);
    if (delta !== 0) {
      return delta;
    }
    return left.label.localeCompare(right.label, "tr");
  });
  return items;
}

export function placeUnscoredLast(representatives) {
  const scored = [];
  const empty = [];
  for (const item of Array.isArray(representatives) ? representatives : []) {
    if (typeof item?.average === "number" && !Number.isNaN(item.average)) {
      scored.push(item);
    } else {
      empty.push(item);
    }
  }
  return [...scored, ...empty];
}

export function knockoutCount(calls, { representativeId = "", dateFrom = "", dateTo = "" } = {}) {
  if (!Array.isArray(calls) || calls.length === 0) {
    return null;
  }
  let count = 0;
  for (const call of calls) {
    if (call?.processingStatus === "Deleting" || call?.knockoutFailed !== true) {
      continue;
    }
    if (representativeId && call.representativeId !== representativeId) {
      continue;
    }
    if (dateFrom && (!call.callDate || call.callDate < dateFrom)) {
      continue;
    }
    if (dateTo && (!call.callDate || call.callDate > dateTo)) {
      continue;
    }
    count += 1;
  }
  return count;
}

export function signalLabels(call) {
  const rows = [];
  if (call?.knockoutFailed) {
    rows.push({ id: "knockout", label: "Kritik İhlal", tone: "danger" });
  }
  if (call?.escalationRisk) {
    rows.push({ id: "escalation", label: "Eskalasyon Riski", tone: "warning" });
  }
  if (call?.csatMismatchFlag) {
    rows.push({ id: "mismatch", label: "Uyumsuz", tone: "warning" });
  }
  const sentiment = SENTIMENT_TEXT[call?.sentiment];
  if (sentiment) {
    rows.push({ id: "sentiment", label: sentiment, tone: "neutral" });
  }
  const rank = { knockout: 0, escalation: 1, mismatch: 2, sentiment: 3 };
  rows.sort((left, right) => rank[left.id] - rank[right.id]);
  return rows.slice(0, 2);
}

export function auditStatus(call) {
  if (call?.knockoutFailed) {
    return { label: "Kritik İhlal Tespit Edildi", tone: "danger" };
  }
  if (call?.evaluationStatus === "Provisional") {
    return { label: "İnceleme Bekliyor (Belirsiz Maddeler)", tone: "warning" };
  }
  if (call?.evaluationStatus === "Final") {
    return { label: "Denetim Kesinleşti", tone: "positive" };
  }
  return { label: "Değerlendirme Bekleniyor", tone: "muted" };
}

export function uncertaintyBadgeLabel(code) {
  if (code === "asr_name_conflict") {
    return "ASR isim çakışması";
  }
  return "";
}

export function speakerRoleName(label, roles, labels) {
  const list = Array.isArray(labels) ? labels : [];
  const role = roles?.[label];
  if (role === "Representative") {
    return "Temsilci";
  }
  if (role === "Customer") {
    const customers = list
      .filter((item) => roles?.[item] === "Customer")
      .sort((left, right) => String(left).localeCompare(String(right), "tr"));
    if (customers.length <= 1) {
      return "Müşteri";
    }
    const index = customers.indexOf(label);
    return `Müşteri ${index >= 0 ? index + 1 : customers.length}`;
  }
  const open = list
    .filter((item) => roles?.[item] !== "Customer" && roles?.[item] !== "Representative")
    .sort((left, right) => String(left).localeCompare(String(right), "tr"));
  if (open.length <= 1) {
    return "Konuşmacı atanmadı";
  }
  const index = open.indexOf(label);
  return index >= 0 ? `Konuşmacı ${index + 1}` : "Konuşmacı atanmadı";
}

export function shareOfCount(count, total) {
  if (typeof total !== "number" || Number.isNaN(total) || total <= 0) {
    return null;
  }
  const value = typeof count === "number" && !Number.isNaN(count) ? count : 0;
  return (value / total) * 100;
}

const ISO_DAY = /^(\d{4})-(\d{2})-(\d{2})$/;

export function isoDay(date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function todayIsoDay() {
  return isoDay(new Date());
}

/** Takvimden veya elle girilen ISO günü bugüne kısıtlar (gelecek tarih seçilemez). */
export function clampIsoDayToToday(value) {
  if (typeof value !== "string" || !ISO_DAY.test(value)) {
    return value;
  }
  const max = todayIsoDay();
  return value > max ? max : value;
}

export function rollingRange(dayCount, today = new Date()) {
  const end = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const start = new Date(end);
  const span = Number.isInteger(dayCount) && dayCount > 0 ? dayCount : 1;
  start.setDate(end.getDate() - (span - 1));
  return { from: isoDay(start), to: isoDay(end) };
}

function foldText(value) {
  return String(value ?? "").toLocaleLowerCase("tr-TR");
}

function representativeCreationOrder(left, right) {
  const leftCreated = Date.parse(left?.createdAt ?? "");
  const rightCreated = Date.parse(right?.createdAt ?? "");
  if (!Number.isNaN(leftCreated) && !Number.isNaN(rightCreated) && leftCreated !== rightCreated) {
    return leftCreated - rightCreated;
  }
  return String(left?.representativeId ?? "").localeCompare(String(right?.representativeId ?? ""), "tr", {
    numeric: true,
  });
}

export function arrangeRepresentatives(items, query = "") {
  const needle = foldText(query).trim();
  const list = (Array.isArray(items) ? items : []).filter((item) => {
    if (!needle) {
      return true;
    }
    const haystack = [item?.fullName, item?.name, item?.employeeCode].map(foldText).join("\n");
    return haystack.includes(needle);
  });
  return list.sort((left, right) => {
    const leftActive = left?.isActive === false ? 1 : 0;
    const rightActive = right?.isActive === false ? 1 : 0;
    if (leftActive !== rightActive) {
      return leftActive - rightActive;
    }
    return representativeCreationOrder(left, right);
  });
}

export function sortCriteria(criteria) {
  return [...(Array.isArray(criteria) ? criteria : [])].sort((left, right) => {
    const leftScore = typeof left.success === "number" ? left.success : Number.POSITIVE_INFINITY;
    const rightScore = typeof right.success === "number" ? right.success : Number.POSITIVE_INFINITY;
    if (leftScore !== rightScore) {
      return leftScore - rightScore;
    }
    return String(left.label).localeCompare(String(right.label), "tr");
  });
}

export function criterionMarked(label) {
  return String(label ?? "").includes("Zorunlu");
}

export function dotRowLayout(calls) {
  const dates = [];
  const buckets = new Map();
  for (const call of Array.isArray(calls) ? calls : []) {
    if (typeof call?.currentScore !== "number" || Number.isNaN(call.currentScore)) {
      continue;
    }
    const date = call.callDate ?? "";
    if (!buckets.has(date)) {
      buckets.set(date, []);
      dates.push(date);
    }
    buckets.get(date).push(call);
  }
  const points = [];
  dates.forEach((date, dateIndex) => {
    const group = buckets.get(date);
    group.forEach((call, slot) => {
      points.push({
        callId: call.callId,
        callDate: date,
        score: call.currentScore,
        dateIndex,
        slot,
        slotCount: group.length,
        y: Math.max(0, Math.min(100, call.currentScore)),
        representativeName:
          typeof call.representativeName === "string" && call.representativeName.trim()
            ? call.representativeName.trim()
            : call.representativeId || "",
        knockoutFailed: call.knockoutFailed === true,
        title: `${call.callId}, ${formatCallDate(date)}: ${formatScore(call.currentScore, REPORT_EMPTY)}`,
      });
    });
  });
  return { dates, points, polyline: null };
}

export function talkParts(call) {
  const source = [
    ["Temsilci", call?.representativeTalkSeconds],
    ["Müşteri", call?.customerTalkSeconds],
    ["Örtüşme", call?.overlapSeconds],
    ["Sessizlik", call?.silenceSeconds],
  ];
  const known = source.filter((entry) => typeof entry[1] === "number" && !Number.isNaN(entry[1]) && entry[1] >= 0);
  const total = known.reduce((sum, entry) => sum + entry[1], 0);
  if (total <= 0) {
    return null;
  }
  return known.map(([label, value]) => ({
    label,
    value,
    share: value / total,
  }));
}

function findOriginalSpan(text, original) {
  if (typeof text !== "string" || typeof original !== "string") {
    return null;
  }
  const trimmed = original.trim();
  if (!trimmed) {
    return null;
  }
  if (trimmed && text.includes(trimmed)) {
    const start = text.indexOf(trimmed);
    return { start, end: start + trimmed.length, matched: trimmed };
  }
  const wanted = trimmed.split(/\s+/).filter(Boolean);
  const width = wanted.length;
  if (width === 0) {
    return null;
  }
  const spans = [];
  const tokens = [];
  const pattern = /\S+/g;
  let match = pattern.exec(text);
  while (match) {
    tokens.push(match[0]);
    spans.push({ start: match.index, end: match.index + match[0].length });
    match = pattern.exec(text);
  }
  if (width > tokens.length) {
    return null;
  }
  for (let index = 0; index <= tokens.length - width; index += 1) {
    let same = true;
    for (let offset = 0; offset < width; offset += 1) {
      if (tokens[index + offset] !== wanted[offset]) {
        same = false;
        break;
      }
    }
    if (!same) {
      continue;
    }
    const start = spans[index].start;
    const end = spans[index + width - 1].end;
    return { start, end, matched: text.slice(start, end) };
  }
  return null;
}

export function correctionsForSegment(corrections, segmentId) {
  return (Array.isArray(corrections) ? corrections : []).filter(
    (entry) => entry?.segmentId === segmentId,
  );
}

function resolvedCorrectionSpans(text, corrections) {
  const list = Array.isArray(corrections) ? corrections : [];
  const spans = [];
  for (const entry of list) {
    const span = findOriginalSpan(text, entry?.original);
    if (!span) {
      continue;
    }
    const corrected = typeof entry.corrected === "string" ? entry.corrected.trim() : "";
    if (!corrected || corrected === span.matched) {
      continue;
    }
    spans.push({
      start: span.start,
      end: span.end,
      matched: span.matched,
      corrected,
      reason: typeof entry.reason === "string" ? entry.reason.trim() : "",
    });
  }
  spans.sort((left, right) => left.start - right.start);
  const kept = [];
  for (const span of spans) {
    if (kept.some((existing) => !(span.end <= existing.start || span.start >= existing.end))) {
      continue;
    }
    kept.push(span);
  }
  return kept;
}

export function applyTranscriptCorrections(text, corrections) {
  if (typeof text !== "string" || !text) {
    return typeof text === "string" ? text : "";
  }
  const spans = resolvedCorrectionSpans(text, corrections);
  let output = text;
  for (const span of [...spans].sort((left, right) => right.start - left.start)) {
    output = `${output.slice(0, span.start)}${span.corrected}${output.slice(span.end)}`;
  }
  return output;
}

export function transcriptDisplayParts(text, corrections, mode = "original") {
  if (typeof text !== "string" || !text) {
    return [{ type: "plain", text: "" }];
  }
  if (mode === "corrected") {
    return [{ type: "plain", text: applyTranscriptCorrections(text, corrections) }];
  }
  const spans = resolvedCorrectionSpans(text, corrections);
  if (!spans.length) {
    return [{ type: "plain", text }];
  }
  const parts = [];
  let cursor = 0;
  for (const span of spans) {
    if (span.start > cursor) {
      parts.push({ type: "plain", text: text.slice(cursor, span.start) });
    }
    parts.push({
      type: "correction",
      text: span.matched,
      corrected: span.corrected,
      reason: span.reason,
    });
    cursor = span.end;
  }
  if (cursor < text.length) {
    parts.push({ type: "plain", text: text.slice(cursor) });
  }
  return parts;
}

export function turnLayout(segments, duration) {
  const list = Array.isArray(segments) ? segments : [];
  const ends = list.map((segment) => Number(segment.endTime) || 0);
  const span = Math.max(Number(duration) || 0, ...ends, 0);
  if (span <= 0) {
    return { span: 0, items: [] };
  }
  return {
    span,
    items: list.map((segment) => {
      const start = Number(segment.startTime) || 0;
      const end = Number(segment.endTime) || start;
      return {
        segmentId: segment.segmentId,
        start,
        left: start / span,
        width: Math.max(0.004, (end - start) / span),
      };
    }),
  };
}

export function filtersActive(filters) {
  return Boolean(
    filters?.query
    || (filters?.status && filters.status !== "all")
    || filters?.representativeId
    || filters?.dateFrom
    || filters?.dateTo,
  );
}

export function queueCount(calls) {
  return (Array.isArray(calls) ? calls : []).filter(
    (call) => call.processingStatus === "Pending" || call.processingStatus === "Processing",
  ).length;
}
