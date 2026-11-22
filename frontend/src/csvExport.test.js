import assert from "node:assert/strict";
import { test } from "node:test";
import {
  CALL_CSV_HEADERS,
  PERFORMANCE_CSV_HEADERS,
  callsToCsv,
  escapeCsvCell,
  performanceToCsv,
  toCsv,
} from "./csvExport.js";

test("CSV BOM, noktalı virgül ve satır sonu kullanır", () => {
  const csv = toCsv([
    ["Ad", 'Ali "Bey"'],
    ["Not", "a;b"],
  ]);
  assert.equal(csv.charCodeAt(0), 0xfeff);
  assert.equal(csv.slice(1), '"Ad";"Ali ""Bey"""\r\n"Not";"a;b"');
});

test("formül enjeksiyonu tırnaktan önce kaçışlanır", () => {
  assert.equal(escapeCsvCell("=HYPERLINK(\"http://evil\")"), `"'=HYPERLINK(""http://evil"")"`);
  assert.equal(escapeCsvCell("+1"), `"'+1"`);
  assert.equal(escapeCsvCell("-1"), `"'-1"`);
  assert.equal(escapeCsvCell("@cmd"), `"'@cmd"`);
  assert.equal(escapeCsvCell("\t=1"), `"'\t=1"`);
});

test("çağrı CSV 11 sütun, bir ondalık puan ve bayrak yazar", () => {
  const csv = callsToCsv([
    {
      callId: "C-007",
      callDate: "2026-01-15",
      representativeName: "=Ayşe",
      representativeId: "REP-1",
      processingStatus: "Completed",
      evaluationStatus: "Final",
      currentScore: 80,
      originalScore: 70.5,
      isManuallyOverridden: true,
      csatScore: 4,
      csatCount: 2,
      csatMismatchFlag: true,
      text: "bu transkript dosyaya girmez",
      errorMessage: "gizli hata",
      csatLastComment: "gizli yorum",
    },
    {
      callId: "C-008",
      callDate: "2026-01-16",
      representativeName: "Mehmet",
      representativeId: "REP-2",
      processingStatus: "Pending",
      currentScore: null,
      originalScore: null,
      isManuallyOverridden: false,
      csatCount: 0,
      csatMismatchFlag: false,
    },
  ]);
  assert.equal(csv.charCodeAt(0), 0xfeff);
  const lines = csv.slice(1).split("\r\n");
  assert.equal(lines.length, 3);
  assert.deepEqual(
    lines[0].split(";").map((cell) => cell.slice(1, -1)),
    CALL_CSV_HEADERS,
  );
  assert.equal(lines[0].split(";").length, 11);
  assert.match(lines[1], /"80,0"/);
  assert.match(lines[1], /"70,5"/);
  assert.match(lines[1], /"Evet"/);
  assert.match(lines[1], /"4,0"/);
  assert.match(lines[1], /"Kesinleşti"/);
  assert.match(lines[1], /"'=Ayşe"/);
  assert.match(lines[2], /"Beklemede"/);
  assert.match(lines[2], /"Hayır"/);
  const secondCells = lines[2].split(";");
  assert.equal(secondCells[5], '""');
  assert.equal(secondCells[6], '""');
  assert.equal(secondCells[8], '""');
  assert.equal(secondCells[9], '""');
  assert.equal(csv.includes("bu transkript dosyaya girmez"), false);
  assert.equal(csv.includes("gizli hata"), false);
  assert.equal(csv.includes("gizli yorum"), false);
});

test("performans CSV 7 sütun yazar ve eksik ortalamayı boş bırakır", () => {
  const csv = performanceToCsv([
    {
      name: "Ayşe",
      representativeId: "REP-1",
      eligibleCallCount: 3,
      average: 80,
      csatAverage: null,
      csatVoteCount: 0,
      csatMismatchCount: 1,
      criteria: "ölçüt metni dosyaya girmez",
    },
  ]);
  const lines = csv.slice(1).split("\r\n");
  assert.equal(lines.length, 2);
  const header = lines[0].split(";").map((cell) => cell.slice(1, -1));
  assert.deepEqual(header, PERFORMANCE_CSV_HEADERS);
  assert.equal(header.length, 7);
  const cells = lines[1].split(";");
  assert.equal(cells[3], '"80,0"');
  assert.equal(cells[4], '""');
  assert.equal(cells[5], '""');
  assert.equal(cells[2], '"3"');
  assert.equal(cells[6], '"1"');
  assert.equal(csv.includes("ölçüt metni dosyaya girmez"), false);
});
