export const MAX_AUDIO_BYTES = 50 * 1024 * 1024;

const MSG_FILE = "Bir ses dosyası seçin.";
const MSG_FORMAT = "Yalnızca MP3 veya WAV dosyası kabul edilir.";
const MSG_SIZE = "Dosya boyutu 50 MB sınırını aşıyor.";

export function classifyLocalFile(file) {
  const filename = typeof file?.name === "string" ? file.name : "";
  const size = typeof file?.size === "number" ? file.size : 0;
  const suffix = filename.includes(".") ? filename.split(".").pop().toLowerCase() : "";
  if (!filename || size <= 0) {
    return { filename: filename || "dosya", accepted: false, detail: MSG_FILE };
  }
  if (suffix !== "mp3" && suffix !== "wav") {
    return { filename, accepted: false, detail: MSG_FORMAT };
  }
  if (size > MAX_AUDIO_BYTES) {
    return { filename, accepted: false, detail: MSG_SIZE };
  }
  return { filename, accepted: true, detail: null };
}

export function partitionLocalFiles(files) {
  const queued = [];
  const rejected = [];
  for (const file of Array.isArray(files) ? files : []) {
    const row = classifyLocalFile(file);
    if (row.accepted) {
      queued.push(row);
    } else {
      rejected.push(row);
    }
  }
  return { queued, rejected };
}
