import assert from "node:assert/strict";
import { test } from "node:test";
import { MAX_AUDIO_BYTES, partitionLocalFiles } from "./bulkUpload.js";

test("toplu yükleme biçim ve boyut sınırını dosya dosya ayırır", () => {
  const result = partitionLocalFiles([
    { name: "gorusme.mp3", size: 1024 },
    { name: "kayit.wav", size: MAX_AUDIO_BYTES },
    { name: "not.aac", size: 100 },
    { name: "buyuk.mp3", size: MAX_AUDIO_BYTES + 1 },
    { name: "bos.wav", size: 0 },
  ]);
  assert.deepEqual(
    result.queued.map((item) => item.filename),
    ["gorusme.mp3", "kayit.wav"],
  );
  assert.deepEqual(
    result.rejected.map((item) => item.detail),
    [
      "Yalnızca MP3 veya WAV dosyası kabul edilir.",
      "Dosya boyutu 50 MB sınırını aşıyor.",
      "Bir ses dosyası seçin.",
    ],
  );
});

test("geçerli dosyaların sırası korunur", () => {
  const result = partitionLocalFiles([
    { name: "b.mp3", size: 10 },
    { name: "a.wav", size: 10 },
  ]);
  assert.deepEqual(
    result.queued.map((item) => item.filename),
    ["b.mp3", "a.wav"],
  );
  assert.equal(result.rejected.length, 0);
});
