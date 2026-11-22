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

function foldName(value) {
  return String(value ?? "").toLocaleLowerCase("tr-TR");
}

function isLetter(char) {
  return char !== "" && char.toLocaleLowerCase("tr-TR") !== char.toLocaleUpperCase("tr-TR");
}

function boundedIncludes(haystack, needle) {
  if (!needle) {
    return false;
  }
  let from = 0;
  while (from <= haystack.length) {
    const index = haystack.indexOf(needle, from);
    if (index < 0) {
      return false;
    }
    const before = index === 0 ? "" : haystack[index - 1];
    const afterIndex = index + needle.length;
    const after = afterIndex >= haystack.length ? "" : haystack[afterIndex];
    if (!isLetter(before) && !isLetter(after)) {
      return true;
    }
    from = index + 1;
  }
  return false;
}

export function suggestRepresentativeId(files, representatives) {
  const counts = new Map();
  for (const file of Array.isArray(files) ? files : []) {
    const filename = foldName(typeof file === "string" ? file : file?.name);
    let best = null;
    let bestLength = 0;
    for (const item of Array.isArray(representatives) ? representatives : []) {
      const id = item?.representativeId;
      const name = String(item?.fullName || item?.name || "").trim();
      if (typeof id !== "string" || id === "" || name.length < 2) {
        continue;
      }
      if (!boundedIncludes(filename, foldName(name))) {
        continue;
      }
      if (name.length > bestLength) {
        best = id;
        bestLength = name.length;
      }
    }
    if (best) {
      counts.set(best, (counts.get(best) ?? 0) + 1);
    }
  }
  let chosen = "";
  let bestCount = 0;
  for (const [id, count] of counts) {
    if (count > bestCount) {
      chosen = id;
      bestCount = count;
    }
  }
  return chosen;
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
