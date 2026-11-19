import assert from "node:assert/strict";
import { test } from "node:test";
import { filterCalls, representativeOptions } from "./callFilter.js";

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
