const FORMULA_START = new Set(["=", "+", "-", "@", "\t", "\r"]);

const PROCESSING_LABELS = {
  Pending: "Beklemede",
  Processing: "İşleniyor",
  "Role Review": "Rol İncelemesi",
  Failed: "Başarısız",
  Deleting: "Siliniyor",
};

export const CALL_CSV_HEADERS = [
  "Çağrı ID",
  "Tarih",
  "Temsilci Adı",
  "Temsilci Kimliği",
  "Durum",
  "Güncel Rubrik Puanı",
  "Özgün AI Puanı",
  "Manuel Düzenlendi",
  "CSAT Ortalaması",
  "CSAT Oy Sayısı",
  "Uyumsuzluk Bayrağı",
];

export const PERFORMANCE_CSV_HEADERS = [
  "Temsilci Adı",
  "Temsilci Kimliği",
  "Kesin Değerlendirme Sayısı",
  "Rubrik Ortalaması",
  "CSAT Ortalaması",
  "CSAT Oy Sayısı",
  "Uyumsuzluk Sayısı",
];

export function escapeCsvCell(value) {
  let text = value == null ? "" : String(value);
  if (text.length > 0 && FORMULA_START.has(text[0])) {
    text = `'${text}`;
  }
  return `"${text.replaceAll('"', '""')}"`;
}

export function toCsv(rows) {
  const lines = (Array.isArray(rows) ? rows : []).map((row) =>
    (Array.isArray(row) ? row : []).map(escapeCsvCell).join(";"),
  );
  return `\uFEFF${lines.join("\r\n")}`;
}

function oneDecimal(score) {
  if (typeof score !== "number" || Number.isNaN(score)) {
    return "";
  }
  return score.toLocaleString("tr-TR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
}

function yesNo(flag) {
  return flag ? "Evet" : "Hayır";
}

export function callStatusLabel(call) {
  if (call?.processingStatus === "Completed") {
    if (call.evaluationStatus === "Final") {
      return "Kesinleşti";
    }
    if (call.evaluationStatus === "Provisional") {
      return "Geçici";
    }
    return "";
  }
  return PROCESSING_LABELS[call?.processingStatus] ?? "";
}

function csatAverage(call) {
  if (!call?.csatCount || typeof call.csatScore !== "number" || Number.isNaN(call.csatScore)) {
    return "";
  }
  return oneDecimal(call.csatScore);
}

function callRow(call) {
  return [
    call?.callId ?? "",
    call?.callDate ?? "",
    call?.representativeName ?? "",
    call?.representativeId ?? "",
    callStatusLabel(call),
    oneDecimal(call?.currentScore),
    oneDecimal(call?.originalScore),
    yesNo(call?.isManuallyOverridden),
    csatAverage(call),
    call?.csatCount ? String(call.csatCount) : "",
    yesNo(call?.csatMismatchFlag),
  ];
}

export function callCsvRows(calls) {
  const list = Array.isArray(calls) ? calls : [];
  return [CALL_CSV_HEADERS, ...list.map(callRow)];
}

export function callsToCsv(calls) {
  return toCsv(callCsvRows(calls));
}

function performanceRow(item) {
  const voteCount = item?.csatVoteCount;
  return [
    item?.name ?? "",
    item?.representativeId ?? "",
    item?.eligibleCallCount == null ? "" : String(item.eligibleCallCount),
    oneDecimal(item?.average),
    oneDecimal(item?.csatAverage),
    voteCount ? String(voteCount) : "",
    item?.csatMismatchCount == null ? "" : String(item.csatMismatchCount),
  ];
}

export function performanceCsvRows(representatives) {
  const list = Array.isArray(representatives) ? representatives : [];
  return [PERFORMANCE_CSV_HEADERS, ...list.map(performanceRow)];
}

export function performanceToCsv(representatives) {
  return toCsv(performanceCsvRows(representatives));
}

export function downloadCsv(filename, csvText) {
  const blob = new Blob([csvText], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
