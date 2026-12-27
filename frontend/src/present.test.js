import assert from "node:assert/strict";
import test from "node:test";
import {
  arrangeRepresentatives,
  auditStatus,
  comparisonSeries,
  csatFills,
  dotRowLayout,
  formatScore,
  formatSummaryClipboard,
  knockoutCount,
  attentionItems,
  mismatchText,
  placeUnscoredLast,
  clampIsoDayToToday,
  rollingRange,
  todayIsoDay,
  scoreMeterModel,
  scoreThreshold,
  shareOfCount,
  signalLabels,
  signalLayers,
  csatPublicOrigin,
  speakerRoleName,
  uncertaintyBadgeLabel,
  targetGapSentence,
  correctionsForSegment,
  applyTranscriptCorrections,
  transcriptDisplayParts,
} from "./present.js";

test("ScoreMeter null puanda çubuk çizmez ve 0 yazmaz", () => {
  const empty = scoreMeterModel(null);
  assert.equal(empty.percent, null);
  assert.equal(empty.label, "Henüz yok");
  assert.equal(empty.label.includes("0"), false);

  const missing = scoreMeterModel(undefined, "Gösterilecek veri yok");
  assert.equal(missing.percent, null);
  assert.equal(missing.label, "Gösterilecek veri yok");

  const zero = scoreMeterModel(0);
  assert.equal(zero.percent, 0);
  assert.equal(zero.label, "0,0");
});

test("CSAT beş dilimde kalır ve 100 ölçeğine gerilmez", () => {
  const fills = csatFills(4);
  assert.deepEqual(fills, [1, 1, 1, 1, 0]);
  assert.equal(fills.reduce((sum, value) => sum + value, 0), 4);
  assert.ok(fills.every((value) => value <= 1));

  const series = comparisonSeries([
    {
      representativeId: "R-1",
      name: "Ayşe",
      average: 80,
      csatAverage: 4,
      csatVoteCount: 2,
    },
  ]);
  assert.equal(series[0].rubricPercent, 80);
  assert.deepEqual(series[0].csatFills, [1, 1, 1, 1, 0]);
  assert.equal(Object.hasOwn(series[0], "csatPercent"), false);
  assert.equal(series[0].csatText, "4,0 / 5");
});

test("çağrı puanı yerleşiminde çizgi yoktur ve aynı gün ayrı durur", () => {
  const layout = dotRowLayout([
    { callId: "C-001", callDate: "2026-11-01", currentScore: 80 },
    { callId: "C-002", callDate: "2026-11-01", currentScore: 40 },
    { callId: "C-003", callDate: "2026-11-02", currentScore: 100 },
  ]);
  assert.equal(layout.polyline, null);
  assert.equal(JSON.stringify(layout).includes("polyline points"), false);
  const sameDay = layout.points.filter((point) => point.callDate === "2026-11-01");
  assert.equal(sameDay.length, 2);
  assert.notEqual(sameDay[0].slot, sameDay[1].slot);
  assert.equal(sameDay[0].dateIndex, sameDay[1].dateIndex);
  assert.equal(layout.points.find((point) => point.callId === "C-003").title.includes("C-003"), true);
  assert.equal(layout.points[0].knockoutFailed, false);
  const flagged = dotRowLayout([
    {
      callId: "C-9",
      callDate: "2026-11-03",
      currentScore: 10,
      knockoutFailed: true,
      representativeName: "Ayşe",
    },
  ]);
  assert.equal(flagged.polyline, null);
  assert.equal(flagged.points[0].knockoutFailed, true);
  assert.equal(flagged.points[0].representativeName, "Ayşe");
});

test("kritik ihlal ve eskalasyon riski gergin etiketin önünde kalır", () => {
  const labels = signalLabels({
    knockoutFailed: true,
    escalationRisk: true,
    sentiment: "angry",
    csatMismatchFlag: true,
  }).map((row) => row.label);
  assert.deepEqual(labels, ["Kritik İhlal", "Eskalasyon Riski"]);
  assert.equal(labels.includes("Öfkeli"), false);
});

test("belirsizlik kodu rozet metnini üretir", () => {
  assert.equal(uncertaintyBadgeLabel("asr_name_conflict"), "ASR isim çakışması");
  assert.equal(uncertaintyBadgeLabel("evidence_invalid"), "");
});

test("CSAT QR kökü localhost yerine dış adresi kullanır", () => {
  assert.equal(
    csatPublicOrigin("https://demo.trycloudflare.com/", "http://127.0.0.1:5173"),
    "https://demo.trycloudflare.com",
  );
  assert.equal(csatPublicOrigin("", "http://127.0.0.1:5173"), "");
  assert.equal(csatPublicOrigin("", "https://demo.trycloudflare.com"), "https://demo.trycloudflare.com");
  assert.equal(
    csatPublicOrigin("https://eski.trycloudflare.com", "https://yeni.trycloudflare.com/"),
    "https://yeni.trycloudflare.com",
  );
});

test("konuşma özeti ham etiketi çözümlenmiş role çevirir", () => {
  const singleCustomerLabels = ["SPEAKER_00", "SPEAKER_01"];
  const singleCustomerRoles = {
    SPEAKER_00: "Customer",
    SPEAKER_01: "Representative",
  };
  assert.equal(speakerRoleName("SPEAKER_01", singleCustomerRoles, singleCustomerLabels), "Temsilci");
  assert.equal(speakerRoleName("SPEAKER_00", singleCustomerRoles, singleCustomerLabels), "Müşteri");

  const labels = ["SPEAKER_00", "SPEAKER_01", "SPEAKER_02"];
  const roles = {
    SPEAKER_00: "Customer",
    SPEAKER_01: "Representative",
    SPEAKER_02: "Customer",
  };
  assert.equal(speakerRoleName("SPEAKER_01", roles, labels), "Temsilci");
  assert.equal(speakerRoleName("SPEAKER_00", roles, labels), "Müşteri 1");
  assert.equal(speakerRoleName("SPEAKER_02", roles, labels), "Müşteri 2");
  assert.equal(speakerRoleName("SPEAKER_00", {}, ["SPEAKER_00"]), "Konuşmacı atanmadı");
});

test("denetim şeridi ihlal, belirsiz madde ve kesin durumu ayırır", () => {
  assert.equal(auditStatus({ knockoutFailed: true, evaluationStatus: "Final" }).label, "Kritik İhlal Tespit Edildi");
  assert.equal(auditStatus({ evaluationStatus: "Provisional" }).tone, "warning");
  assert.equal(auditStatus({ evaluationStatus: "Final" }).label, "Denetim Kesinleşti");
  assert.equal(auditStatus({ processingStatus: "Pending" }).label, "Değerlendirme Bekleniyor");
});

test("uyumsuzluk oranı kesin çağrı sayısına bölünür", () => {
  assert.equal(shareOfCount(1, 4), 25);
  assert.equal(shareOfCount(0, 2), 0);
  assert.equal(shareOfCount(3, 0), null);
});

test("dönem kısayolu bugünü dahil eder", () => {
  assert.deepEqual(rollingRange(7, new Date(2026, 10, 20)), {
    from: "2026-11-14",
    to: "2026-11-20",
  });
  assert.deepEqual(rollingRange(30, new Date(2026, 2, 1)), {
    from: "2026-01-31",
    to: "2026-03-01",
  });
});

test("gelecek ISO günü bugüne kısıtlanır", () => {
  const today = todayIsoDay();
  assert.equal(clampIsoDayToToday("2099-12-31"), today);
  assert.equal(clampIsoDayToToday("1999-01-01"), "1999-01-01");
  assert.equal(clampIsoDayToToday(""), "");
});

test("temsilci listesi aktifleri üste alır, eklenme sırasına göre dizer ve ad ile sicili arar", () => {
  const items = [
    { representativeId: "R-003", fullName: "Zeynep", employeeCode: "10", isActive: false, createdAt: "2026-01-03T10:00:00Z" },
    { representativeId: "R-001", fullName: "Ayşe", employeeCode: "22", isActive: true, createdAt: "2026-01-01T10:00:00Z" },
    { representativeId: "R-002", fullName: "Mehmet", employeeCode: "22", isActive: true, createdAt: "2026-01-02T10:00:00Z" },
  ];
  assert.deepEqual(
    arrangeRepresentatives(items).map((item) => item.representativeId),
    ["R-001", "R-002", "R-003"],
  );
  assert.deepEqual(
    arrangeRepresentatives(items, "22").map((item) => item.representativeId),
    ["R-001", "R-002"],
  );
  assert.deepEqual(arrangeRepresentatives(items, "zey"), [{ ...items[0] }]);
});

test("eşik rengi 85 ve 50 sınırlarında yeşil, kehribar ve kırmızı döner", () => {
  assert.equal(scoreThreshold(85), "success");
  assert.equal(scoreThreshold(100), "success");
  assert.equal(scoreThreshold(84.9), "warning");
  assert.equal(scoreThreshold(50), "warning");
  assert.equal(scoreThreshold(49.9), "danger");
  assert.equal(scoreThreshold(null), null);
});

test("hedef cümlesi puan farkını bir ondalık yazar", () => {
  assert.equal(targetGapSentence(68.3), "Hedefin 16,7 puan altında");
  assert.equal(targetGapSentence(90), "Hedefin 5,0 puan üstünde");
  assert.equal(targetGapSentence(85), "Hedefte");
  assert.equal(targetGapSentence(null), "");
});

test("boş tablo puanı tire olur ve 0 yazmaz", () => {
  assert.equal(formatScore(null, "—"), "—");
  assert.equal(formatScore(null, "—").includes("0"), false);
  assert.equal(mismatchText({
    csatMismatchFlag: true,
    csatCount: 1,
    currentScore: 16.7,
    csatScore: 5,
  }), "Puan 16,7 ↔ CSAT 5,0");
  assert.equal(mismatchText({ currentScore: 80, csatScore: 4, csatCount: 1 }), "");
});

test("özet panoya beş satır yazar", () => {
  const text = formatSummaryClipboard(
    {
      companyAverage: 68.3,
      companyCsatMismatchCount: 2,
      criteria: [
        { label: "S-001 / v1", success: 40, text: "Karşılama" },
        { label: "S-003 / v1", success: 90 },
        { label: "S-002 / v1", success: 20, text: "Kapanış" },
      ],
    },
    { knockoutCount: 3 },
  );
  assert.equal(
    text,
    [
      "Şirket ortalaması: 68,3",
      "Hedefin 16,7 puan altında",
      "En zayıf ölçütler: Kapanış (20,0), Karşılama (40,0)",
      "Kritik ihlal: 3",
      "Uyumsuzluk: 2",
    ].join("\n"),
  );
  assert.equal(formatSummaryClipboard({ companyAverage: null, criteria: [] }).split("\n")[3], "Kritik ihlal: —");
});

test("dikkat listesi iş akışını önceliklendirir", () => {
  const failed = attentionItems({
    processingStatus: "Failed",
    knockoutFailed: true,
    csatMismatchFlag: true,
    csatCount: 1,
    currentScore: 10,
    csatScore: 5,
  });
  assert.equal(failed[0].id, "failed");
  const calm = attentionItems({
    processingStatus: "Completed",
    evaluationStatus: "Final",
    knockoutFailed: true,
  });
  assert.deepEqual(calm.map((item) => item.id), ["knockout"]);
  const quiet = attentionItems({ processingStatus: "Completed", evaluationStatus: "Final" });
  assert.equal(quiet.length, 0);
});

test("işaret katmanları ihlal, risk ve duyguyu ayrı tutar", () => {
  const layers = signalLayers({
    knockoutFailed: true,
    escalationRisk: true,
    csatMismatchFlag: true,
    sentiment: "angry",
  });
  assert.equal(layers.violation, "Kritik İhlal");
  assert.deepEqual(layers.risk.map((item) => item.label), ["Eskalasyon Riski", "Uyumsuz"]);
  assert.equal(layers.sentiment, "Öfkeli");
});

test("puanı olmayan temsilci listenin sonunda kalır", () => {
  const rows = placeUnscoredLast([
    { representativeId: "R-2", average: null },
    { representativeId: "R-1", average: 80 },
  ]);
  assert.deepEqual(rows.map((item) => item.representativeId), ["R-1", "R-2"]);
  assert.equal(knockoutCount([]), null);
  assert.equal(knockoutCount([{ knockoutFailed: true, processingStatus: "Completed", callDate: "2026-01-02" }], { dateFrom: "2026-01-01" }), 1);
  assert.equal(knockoutCount([{ knockoutFailed: true, processingStatus: "Deleting" }]), 0);
});

test("transkript düzeltmeleri segmente göre filtrelenir ve metne uygulanır", () => {
  const rows = [
    { segmentId: "SEG-1", original: "faizsiz iyade", corrected: "faizsiz iade", reason: "Finans bağlamı" },
    { segmentId: "SEG-2", original: "iptal", corrected: "iptali", reason: "" },
  ];
  assert.equal(correctionsForSegment(rows, "SEG-1").length, 1);
  const text = "Müşteri faizsiz iyade talep etti.";
  assert.equal(
    applyTranscriptCorrections(text, correctionsForSegment(rows, "SEG-1")),
    "Müşteri faizsiz iade talep etti.",
  );
  const parts = transcriptDisplayParts(text, correctionsForSegment(rows, "SEG-1"), "original");
  assert.equal(parts.length, 3);
  assert.equal(parts[1].type, "correction");
  assert.equal(parts[1].corrected, "faizsiz iade");
  assert.equal(applyTranscriptCorrections(text, [{ segmentId: "SEG-1", original: "olmayan", corrected: "x" }]), text);
});
