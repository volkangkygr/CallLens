import assert from "node:assert/strict";
import { test } from "node:test";
import { activeSegment } from "./audioSync.js";

const segments = [
  { segmentId: "SEG-001", order: 1, startTime: 0, endTime: 2.5 },
  { segmentId: "SEG-002", order: 2, startTime: 2.5, endTime: 5 },
  { segmentId: "SEG-003", order: 3, startTime: 6, endTime: 8 },
];

test("aralık içindeki zaman o segmenti seçer", () => {
  assert.equal(activeSegment(segments, 1.2)?.segmentId, "SEG-001");
  assert.equal(activeSegment(segments, 3)?.segmentId, "SEG-002");
});

test("endTime sınırında bir sonraki segmente geçer", () => {
  assert.equal(activeSegment(segments, 2.5)?.segmentId, "SEG-002");
  assert.equal(activeSegment(segments, 0)?.segmentId, "SEG-001");
});

test("iki segmentin aralığında null döner", () => {
  assert.equal(activeSegment(segments, 5.4), null);
  assert.equal(activeSegment(segments, 5), null);
});

test("boş liste ve negatif zamanda null döner", () => {
  assert.equal(activeSegment([], 1), null);
  assert.equal(activeSegment(null, 1), null);
  assert.equal(activeSegment(segments, -0.1), null);
});

test("çakışmada daha küçük order kazanır", () => {
  const overlap = [
    { segmentId: "SEG-010", order: 10, startTime: 1, endTime: 4 },
    { segmentId: "SEG-002", order: 2, startTime: 0, endTime: 3 },
  ];
  assert.equal(activeSegment(overlap, 2)?.segmentId, "SEG-002");
});
