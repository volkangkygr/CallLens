import assert from "node:assert/strict";
import { test } from "node:test";
import { filterCalls, prioritizeCalls, representativeOptions, sortCalls, summarizeCalls } from "./callFilter.js";

const calls = [
  {
    callId: "C-007",
    representativeName: "Ayşe İstanbul",
    representativeId: "REP-1",
    processingStatus: "Completed",
    evaluationStatus: "Final",
    callDate: "2026-01-15",
    csatMismatchFlag: false,
  },
  {
    callId: "C-008",
    representativeName: "Mehmet",
    representativeId: "rep-istanbul",
    processingStatus: "Pending",
    callDate: "2026-01-31",
    csatMismatchFlag: true,
  },
  {
    callId: "C-009",
    representativeName: "Mehmet",
    representativeId: "REP-2",
    processingStatus: "Processing",
    callDate: "2026-02-01",
    csatMismatchFlag: false,
  },
  {
    callId: "C-010",
    representativeName: "Ayşe İstanbul",
    representativeId: "REP-1",
    processingStatus: "Role Review",
    callDate: "2026-01-01",
    csatMismatchFlag: false,
  },
  {
    callId: "C-011",
    representativeName: "Kemal",
    representativeId: "REP-3",
    processingStatus: "Failed",
    callDate: "not-a-date",
    csatMismatchFlag: false,
  },
  {
    callId: "C-012",
    representativeName: "Kemal",
    representativeId: "REP-3",
    processingStatus: "Completed",
    evaluationStatus: "Provisional",
    callDate: "2026-01-01",
    csatMismatchFlag: true,
  },
];

function ids(list) {
  return list.map((call) => call.callId);
}

test("metin araması kimlik, ad ve temsilci kimliğini büyük-küçük harf duyarsız bulur", () => {
  assert.deepEqual(ids(filterCalls(calls, { query: "c-007" })), ["C-007"]);
  assert.deepEqual(ids(filterCalls(calls, { query: "mehmet" })), ["C-008", "C-009"]);
  assert.deepEqual(ids(filterCalls(calls, { query: "rep-2" })), ["C-009"]);
});

test("Türkçe İ ve i aynı aramada eşleşir", () => {
  assert.deepEqual(ids(filterCalls(calls, { query: "istanbul" })), ["C-007", "C-008", "C-010"]);
  assert.deepEqual(ids(filterCalls(calls, { query: "İSTANBUL" })), ["C-007", "C-008", "C-010"]);
});

test("boş sorgu elemez", () => {
  assert.equal(filterCalls(calls, { query: "   " }).length, calls.length);
});

test("durum süzgeci tamamlanan, kuyruk ve uyumsuzluğu ayırır", () => {
  assert.deepEqual(ids(filterCalls(calls, { status: "completed" })), ["C-007", "C-012"]);
  assert.deepEqual(ids(filterCalls(calls, { status: "final" })), ["C-007"]);
  assert.deepEqual(ids(filterCalls(calls, { status: "review" })), ["C-010", "C-011", "C-012"]);
  assert.deepEqual(ids(filterCalls(calls, { status: "queue" })), ["C-008", "C-009"]);
  assert.deepEqual(ids(filterCalls(calls, { status: "roleReview" })), ["C-010"]);
  assert.deepEqual(ids(filterCalls(calls, { status: "failed" })), ["C-011"]);
  assert.deepEqual(ids(filterCalls(calls, { status: "mismatch" })), ["C-008", "C-012"]);
});

test("kritik ihlal ve eskalasyon bayrakları ayrı süzülür", () => {
  const flagged = [
    { callId: "C-020", knockoutFailed: true, escalationRisk: false, processingStatus: "Completed" },
    { callId: "C-021", knockoutFailed: false, escalationRisk: true, processingStatus: "Completed" },
    { callId: "C-022", knockoutFailed: true, escalationRisk: true, processingStatus: "Completed" },
    { callId: "C-023", processingStatus: "Completed" },
  ];
  assert.deepEqual(ids(filterCalls(flagged, { status: "knockout" })), ["C-020", "C-022"]);
  assert.deepEqual(ids(filterCalls(flagged, { status: "escalation" })), ["C-021", "C-022"]);
  assert.deepEqual(ids(filterCalls(calls, { status: "knockout" })), []);
  assert.deepEqual(ids(filterCalls(calls, { status: "escalation" })), []);
});

test("temsilci kimliği eşitliği ve tarih aralığı birlikte uygulanır", () => {
  assert.deepEqual(
    ids(filterCalls(calls, { representativeId: "REP-1", dateFrom: "2026-01-01", dateTo: "2026-01-31" })),
    ["C-007", "C-010"],
  );
  assert.deepEqual(ids(filterCalls(calls, { dateFrom: "2026-01-31" })), ["C-008", "C-009"]);
  assert.deepEqual(ids(filterCalls(calls, { dateTo: "2026-01-01" })), ["C-010", "C-012"]);
  assert.deepEqual(ids(filterCalls(calls, { dateFrom: "2026-02-01", dateTo: "2026-01-01" })), []);
});

test("tarih sınırı varken biçimsiz çağrı tarihi elenir", () => {
  assert.deepEqual(ids(filterCalls(calls, { dateTo: "2026-12-31" })).includes("C-011"), false);
});

test("birleşik süzgeç AND uygular ve girdi dizisini değiştirmez", () => {
  const snapshot = calls.map((call) => call.callId);
  const filtered = filterCalls(calls, {
    query: "ayşe",
    status: "completed",
    representativeId: "REP-1",
    dateFrom: "2026-01-15",
    dateTo: "2026-01-15",
  });
  assert.deepEqual(ids(filtered), ["C-007"]);
  assert.deepEqual(calls.map((call) => call.callId), snapshot);
  assert.equal(filtered[0], calls[0]);
});

const priorityCalls = [
  { callId: "C-F", processingStatus: "Failed", callDate: "2026-01-01" },
  { callId: "C-R", processingStatus: "Role Review", callDate: "2026-01-02" },
  {
    callId: "C-P",
    processingStatus: "Completed",
    evaluationStatus: "Provisional",
    callDate: "2026-01-03",
  },
  { callId: "C-M", processingStatus: "Completed", evaluationStatus: "Final", csatMismatchFlag: true, callDate: "2026-01-04" },
  { callId: "C-E", processingStatus: "Completed", evaluationStatus: "Final", escalationRisk: true, callDate: "2026-01-05" },
  { callId: "C-K", processingStatus: "Completed", evaluationStatus: "Final", knockoutFailed: true, callDate: "2026-01-06" },
  { callId: "C-OK", processingStatus: "Completed", evaluationStatus: "Final", callDate: "2026-01-07" },
  { callId: "C-DEL", processingStatus: "Deleting", knockoutFailed: true, callDate: "2026-01-01" },
];

test("öncelik sırası kritik ihlalden başarısız işleme doğrudur", () => {
  const ranked = prioritizeCalls(priorityCalls, 6);
  assert.deepEqual(
    ranked.map((item) => [item.call.callId, item.rank, item.reason]),
    [
      ["C-K", 1, "Kritik İhlal"],
      ["C-E", 2, "Eskalasyon Riski"],
      ["C-M", 3, "CSAT–Rubrik Çelişkisi"],
      ["C-P", 4, "Geçici İnceleme"],
      ["C-R", 5, "Rol İncelemesi"],
      ["C-F", 6, "İşlem Başarısız"],
    ],
  );
  assert.equal(prioritizeCalls(priorityCalls).some((item) => item.call.callId === "C-OK"), false);
  assert.equal(prioritizeCalls(priorityCalls).some((item) => item.call.callId === "C-DEL"), false);
});

test("birden fazla bayrakta en yüksek öncelik kazanır ve eşitlikte tarih ile kimlik sırası sabittir", () => {
  const mixed = [
    {
      callId: "C-B",
      processingStatus: "Failed",
      knockoutFailed: true,
      escalationRisk: true,
      csatMismatchFlag: true,
      evaluationStatus: "Provisional",
      callDate: "2026-03-02",
    },
    {
      callId: "C-A",
      processingStatus: "Role Review",
      knockoutFailed: true,
      callDate: "2026-03-02",
    },
    {
      callId: "C-C",
      processingStatus: "Failed",
      knockoutFailed: true,
      callDate: "2026-03-01",
    },
    { callId: "C-D", processingStatus: "Failed", callDate: "tarih-yok" },
    { callId: "C-E2", processingStatus: "Failed", callDate: "2026-04-01" },
  ];
  const snapshot = mixed.map((call) => call.callId);
  const ranked = prioritizeCalls(mixed, 10);
  assert.deepEqual(
    ranked.map((item) => item.call.callId),
    ["C-C", "C-A", "C-B", "C-E2", "C-D"],
  );
  assert.equal(ranked[0].reason, "Kritik İhlal");
  assert.equal(ranked[3].reason, "İşlem Başarısız");
  assert.deepEqual(mixed.map((call) => call.callId), snapshot);
  assert.equal(ranked[0].call, mixed[2]);
  assert.deepEqual(prioritizeCalls(mixed).map((item) => item.call.callId), ["C-C", "C-A", "C-B", "C-E2", "C-D"]);
  assert.deepEqual(prioritizeCalls(null), []);
});

test("temsilci seçenekleri kimliğe göre tekleşir ve ada göre sıralanır", () => {
  const options = representativeOptions(calls);
  assert.deepEqual(
    options.map((item) => item.representativeId),
    ["REP-1", "REP-3", "rep-istanbul", "REP-2"],
  );
  assert.equal(options[0].label, "Ayşe İstanbul (REP-1)");
  const same = representativeOptions([{ representativeId: "Ada", representativeName: "Ada" }]);
  assert.equal(same[0].label, "Ada");
});

test("yönetici özeti kesin, kritik ihlal ve inceleme bekleyeni ayırır", () => {
  const summary = summarizeCalls([
    ...priorityCalls,
    { callId: "C-Q", processingStatus: "Pending", callDate: "2026-01-08" },
  ]);
  assert.deepEqual(summary, {
    total: 8,
    finalCount: 4,
    knockoutCount: 1,
    escalationCount: 1,
    reviewCount: 3,
  });
  assert.deepEqual(summarizeCalls(null), {
    total: 0,
    finalCount: 0,
    knockoutCount: 0,
    escalationCount: 0,
    reviewCount: 0,
  });
  const snapshot = priorityCalls.map((call) => call.callId);
  summarizeCalls(priorityCalls);
  assert.deepEqual(priorityCalls.map((call) => call.callId), snapshot);
});

test("tarih, puan ve müşteri CSAT sıralaması boş değerleri sona alır", () => {
  const rows = [
    { callId: "C-B", callDate: "2026-02-01", currentScore: 40, csatScore: 2, csatCount: 1 },
    { callId: "C-A", callDate: "2026-01-01", currentScore: 90, csatScore: 5, csatCount: 2 },
    { callId: "C-C", callDate: "tarih-yok", currentScore: null, csatScore: 4, csatCount: 0 },
  ];
  const snapshot = rows.map((call) => call.callId);
  assert.deepEqual(sortCalls(rows, { key: "date", direction: "asc" }).map((call) => call.callId), ["C-A", "C-B", "C-C"]);
  assert.deepEqual(sortCalls(rows, { key: "date", direction: "desc" }).map((call) => call.callId), ["C-B", "C-A", "C-C"]);
  assert.deepEqual(sortCalls(rows, { key: "score", direction: "asc" }).map((call) => call.callId), ["C-B", "C-A", "C-C"]);
  assert.deepEqual(sortCalls(rows, { key: "csat", direction: "desc" }).map((call) => call.callId), ["C-A", "C-B", "C-C"]);
  assert.deepEqual(sortCalls(rows, { key: "", direction: "asc" }).map((call) => call.callId), snapshot);
  assert.deepEqual(rows.map((call) => call.callId), snapshot);
  assert.equal(sortCalls(rows, { key: "score", direction: "desc" })[0], rows[1]);
});

test("ayrışma sıralaması rubrik ile CSAT farkının mutlak değerini kullanır", () => {
  const rows = [
    { callId: "C-1", currentScore: 90, csatScore: 1, csatCount: 1, csatMismatchFlag: true },
    { callId: "C-2", currentScore: 20, csatScore: 5, csatCount: 1, csatMismatchFlag: true },
    { callId: "C-3", currentScore: 80, csatScore: 4, csatCount: 1, csatMismatchFlag: false },
  ];
  assert.deepEqual(sortCalls(rows, { key: "gap", direction: "desc" }).map((call) => call.callId), ["C-2", "C-1", "C-3"]);
  assert.deepEqual(sortCalls(rows, { key: "gap", direction: "asc" }).map((call) => call.callId), ["C-1", "C-2", "C-3"]);
});
