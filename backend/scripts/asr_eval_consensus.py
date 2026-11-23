"""raw/ çıktılarından konsensüs + dinlenecek + özet (API yok)."""

from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
BENCHMARK_DIR = BACKEND_DIR / "benchmark"
if str(BENCHMARK_DIR) not in sys.path:
    sys.path.insert(0, str(BENCHMARK_DIR))

from wer import normalize_text_for_align, normalize_token, tokenize_words  # noqa: E402

BASELINE_PATH = BENCHMARK_DIR / "phase19-baseline-20261122T141945Z.json"
EVAL_ROOT = BENCHMARK_DIR / "asr_eval"
RAW_ROOT = EVAL_ROOT / "raw"
REF_ROOT = EVAL_ROOT / "ref"
AUDIO_ROOT = EVAL_ROOT / "audio"
ZOR_VALID_CALLS = frozenset({"C-010", "C-005", "C-011"})
MAX_UNCERTAIN_S = 15.0
LISTEN_PAD_S = 1.0
CONTROL_PER_WINDOW = 3
CONTROL_LEN_S = 4.0
RNG = random.Random(4912)


def _load_baseline() -> dict[str, dict]:
    data = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    return {row["callId"]: row for row in data.get("calls") or []}


def _segments(call_id: str, baseline: dict[str, dict]) -> list[dict]:
    row = baseline.get(call_id)
    if not row:
        return []
    segs = list(row.get("segments") or [])
    segs.sort(key=lambda s: (s.get("order") or 0, str(s.get("segmentId") or "")))
    return [
        {
            "startTime": float(s.get("startTime") or 0.0),
            "endTime": float(s.get("endTime") or 0.0),
            "text": str(s.get("text") or "").strip(),
            "speakerLabel": str(s.get("speakerLabel") or ""),
        }
        for s in segs
    ]


def _map_hyp_to_ref(ref_norm: list[str], hyp_norm: list[str]) -> list[int | None]:
    if not ref_norm:
        return []
    if not hyp_norm:
        return [None] * len(ref_norm)
    matcher = SequenceMatcher(None, ref_norm, hyp_norm)
    ref_to_hyp: list[int | None] = [None] * len(ref_norm)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                ref_to_hyp[i1 + k] = j1 + k
        elif tag == "replace":
            span = min(i2 - i1, j2 - j1)
            for k in range(span):
                ref_to_hyp[i1 + k] = j1 + k
    return ref_to_hyp


def _word_times(
    segments: list[dict],
    window_start: float,
    window_end: float,
    anchor_words: list[str],
) -> list[tuple[float, float]]:
    timed: list[tuple[float, float, str]] = []
    for seg in segments:
        if seg["endTime"] <= window_start or seg["startTime"] >= window_end:
            continue
        words = tokenize_words(seg["text"])
        if not words:
            continue
        start = max(window_start, seg["startTime"])
        end = min(window_end, seg["endTime"])
        span = max(end - start, 0.01)
        step = span / len(words)
        for i, word in enumerate(words):
            timed.append((start + i * step, start + (i + 1) * step, word))
    if len(timed) >= len(anchor_words) and anchor_words:
        return [(t[0], t[1]) for t in timed[: len(anchor_words)]]
    duration = max(window_end - window_start, 0.01)
    step = duration / max(len(anchor_words), 1)
    return [(window_start + i * step, window_start + (i + 1) * step) for i in range(len(anchor_words))]


def _pick_surface(forms: list[str]) -> str:
    for item in forms:
        if item and item.strip():
            return item.strip()
    return ""


def _consensus_words(
    mlx: str,
    v3: str,
    gem: str,
    segments: list[dict],
    w_start: float,
    w_end: float,
) -> tuple[list[dict], dict]:
    mlx_w = tokenize_words(mlx)
    v3_w = tokenize_words(v3)
    gem_w = tokenize_words(gem)
    anchor = mlx_w if mlx_w else (v3_w if v3_w else gem_w)
    times = _word_times(segments, w_start, w_end, anchor)
    anchor_norm = [normalize_token(w) for w in anchor]
    v3_norm = [normalize_token(w) for w in v3_w]
    gem_norm = [normalize_token(w) for w in gem_w]
    anchor_source = "mlx"
    if not mlx_w:
        anchor_source = "v3" if v3_w else "gem"
    v_map = _map_hyp_to_ref(anchor_norm, v3_norm)
    g_map = _map_hyp_to_ref(anchor_norm, gem_norm)

    rows: list[dict] = []
    agree_three = 0
    for i, token in enumerate(anchor):
        nm = anchor_norm[i]
        vi, gi = v_map[i], g_map[i]
        nv = v3_norm[vi] if vi is not None and vi < len(v3_norm) else ""
        ng = gem_norm[gi] if gi is not None and gi < len(gem_norm) else ""
        m_s = mlx_w[i] if i < len(mlx_w) else ""
        v_s = v3_w[vi] if vi is not None and vi < len(v3_w) else ""
        g_s = gem_w[gi] if gi is not None and gi < len(gem_w) else ""
        forms = (m_s, v_s, g_s)
        active = [x for x in (nm, nv, ng) if x]
        counts: dict[str, int] = defaultdict(int)
        for n in active:
            counts[n] += 1
        best = max(counts.values()) if counts else 0
        if len(active) == 3 and nm == nv == ng and nm:
            agree_three += 1
        uncertain = len(active) >= 2 and best < 2
        if len(active) == 1:
            uncertain = False
        ws, we = times[i] if i < len(times) else (w_start, w_end)
        pick_forms = [m_s, v_s, g_s]
        rows.append(
            {
                "start": ws,
                "end": we,
                "text": _pick_surface(pick_forms) if not uncertain else "",
                "uncertain": uncertain,
                "forms": forms,
                "norms": (nm, nv, ng),
            }
        )

    total = len(anchor) or 1
    stats = {
        "anchorWords": len(anchor),
        "tripleAgreeWords": agree_three,
        "tripleAgreeRatio": round(agree_three / total, 4),
    }
    return rows, stats


def _chunks_uncertain(rows: list[dict], window_id: str) -> list[dict]:
    spans: list[dict] = []
    block: list[dict] = []

    def flush_block() -> None:
        nonlocal block
        if not block:
            return
        cursor = 0
        while cursor < len(block):
            sub = [block[cursor]]
            j = cursor + 1
            while j < len(block):
                gap = block[j]["start"] - sub[-1]["end"]
                span = block[j]["end"] - sub[0]["start"]
                if gap > 2.0 or span > MAX_UNCERTAIN_S:
                    break
                sub.append(block[j])
                j += 1
            forms_m, forms_v, forms_g = [], [], []
            for item in sub:
                m, v, g = item["forms"]
                if m:
                    forms_m.append(m)
                if v:
                    forms_v.append(v)
                if g:
                    forms_g.append(g)
            spans.append(
                {
                    "window": window_id,
                    "start": sub[0]["start"],
                    "end": sub[-1]["end"],
                    "forms": (forms_m, forms_v, forms_g),
                }
            )
            cursor = j
        block = []

    for row in rows:
        if row["uncertain"]:
            block.append(row)
        else:
            flush_block()
    flush_block()
    return spans


def _short(text: str, width: int = 40) -> str:
    text = text.replace("\n", " ").strip()
    return text if len(text) <= width else text[: width - 1] + "…"


def _ref_body(rows: list[dict], window_id: str) -> list[str]:
    del window_id
    parts: list[str] = []
    buf: list[str] = []
    i = 0
    while i < len(rows):
        row = rows[i]
        if not row["uncertain"]:
            if row.get("text"):
                buf.append(row["text"])
            i += 1
            continue
        if buf:
            parts.append(" ".join(buf))
            buf = []
        block = [row]
        j = i + 1
        while j < len(rows) and rows[j]["uncertain"]:
            gap = rows[j]["start"] - block[-1]["end"]
            span = rows[j]["end"] - block[0]["start"]
            if gap > 2.0 or span > MAX_UNCERTAIN_S:
                break
            block.append(rows[j])
            j += 1
        forms_m, forms_v, forms_g = [], [], []
        for item in block:
            m, v, g = item["forms"]
            if m:
                forms_m.append(m)
            if v:
                forms_v.append(v)
            if g:
                forms_g.append(g)
        parts.append(f"[?: {' '.join(forms_m)} | {' '.join(forms_v)} | {' '.join(forms_g)}]")
        i = j
    if buf:
        parts.append(" ".join(buf))
    return parts if parts else ["(boş)"]


def _listen_rows(uncertain_spans: list[dict], raw: dict) -> list[str]:
    w_start = float(raw["windowStart"])
    rows: list[str] = []
    for span in uncertain_spans:
        if not span.get("window"):
            continue
        inner_lo = max(0.0, span["start"] - w_start - LISTEN_PAD_S)
        inner_hi = span["end"] - w_start + LISTEN_PAD_S
        m, v, g = span["forms"]
        rows.append(
            f"- **{span['window']}** | pencere içi {inner_lo:.1f}–{inner_hi:.1f} s | "
            f"mlx: `{_short(' '.join(m))}` | v3: `{_short(' '.join(v))}` | gemini: `{_short(' '.join(g))}`"
        )
    return rows


def _control_rows(rows: list[dict], window_id: str, w_start: float, w_end: float) -> list[str]:
    agree = [
        r
        for r in rows
        if not r["uncertain"]
        and len([n for n in r["norms"] if n])
        == 3
        and r["norms"][0] == r["norms"][1] == r["norms"][2]
    ]
    if len(agree) < CONTROL_PER_WINDOW:
        return []
    picks = RNG.sample(agree, CONTROL_PER_WINDOW)
    out: list[str] = []
    for pick in picks:
        inner = pick["start"] - w_start
        out.append(
            f"- **KONTROL** | {window_id} | {inner:.1f}–{inner + CONTROL_LEN_S:.1f} s (±1) | "
            f"`{_short(pick['text'], 52)}`"
        )
    return out


def _rms_dbfs(wav_path: Path) -> float | None:
    sys.path.insert(0, str(BACKEND_DIR))
    from workers import speech  # noqa: WPS433

    try:
        samples = speech._load_wav(wav_path)
    except Exception:
        return None
    import numpy as np

    rms = float(np.sqrt(np.mean(np.square(samples.astype(np.float64)))))
    if rms <= 1e-12:
        return float("-inf")
    return round(20.0 * np.log10(rms), 2)


def main() -> None:
    baseline = _load_baseline()
    keys: set[str] = set()
    for cid in ZOR_VALID_CALLS:
        row = baseline.get(cid)
        if row:
            meta = row.get("meta") or {}
            rep = str(meta.get("representativeName") or "")
            if rep:
                keys.add(rep.split()[0])

    summary_rows: list[dict] = []
    listen_all: list[str] = []
    control_all: list[str] = []
    total_listen = 0.0
    total_control = 0.0

    for raw_path in sorted(RAW_ROOT.glob("*.json")):
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        call_id = raw["callId"]
        kind = raw["window"]
        window_id = f"{call_id}_{kind}"
        mlx = str(raw.get("mlx") or "")
        v3 = str(raw.get("groq_v3") or "")
        gem = str(raw.get("gemini") or "")
        w_start = float(raw["windowStart"])
        w_end = float(raw["windowEnd"])
        segs = _segments(call_id, baseline)
        word_rows, cstats = _consensus_words(mlx, v3, gem, segs, w_start, w_end)

        uncertain_spans = _chunks_uncertain(word_rows, window_id)
        q_count = len(uncertain_spans)

        for span in uncertain_spans:
            total_listen += (span["end"] - span["start"]) + 2 * LISTEN_PAD_S

        listen_all.extend(_listen_rows(uncertain_spans, raw))
        controls = _control_rows(word_rows, window_id, w_start, w_end)
        control_all.extend(controls)
        total_control += len(controls) * (CONTROL_LEN_S + 2 * LISTEN_PAD_S)

        header_keys = sorted(keys)[:12]
        ref_path = REF_ROOT / f"{window_id}.txt"
        body = _ref_body(word_rows, window_id)
        header = [
            "# DURUM: TASLAK",
            f"# ANAHTAR_ISIMLER: {', '.join(header_keys) if header_keys else '—'}",
            "",
        ]
        ref_path.write_text("\n".join(header + body) + "\n", encoding="utf-8")

        wav = AUDIO_ROOT / f"{window_id}.wav"
        transitions: int | str = "—"
        if segs:
            transitions = 0
            prev = None
            for seg in segs:
                mid = (seg["startTime"] + seg["endTime"]) / 2.0
                if w_start <= mid < w_end:
                    sp = seg["speakerLabel"]
                    if not sp:
                        continue
                    if prev and sp != prev:
                        transitions += 1
                    prev = sp

        sha = {"C-010": "ec240594", "C-014": "e5a9c961", "C-016": "78e7888e", "C-005": "1dffb3c9", "C-011": "75f49580"}
        summary_rows.append(
            {
                "callId": call_id,
                "sha8": sha.get(call_id, "?"),
                "kind": kind,
                "start": w_start,
                "end": w_end,
                "transitions": transitions if segs else "—",
                "rmsDbfs": _rms_dbfs(wav),
                "file": wav.name,
                "qCount": q_count,
                "tripleRatio": cstats["tripleAgreeRatio"],
                "zorValid": call_id in ZOR_VALID_CALLS,
            }
        )

        raw["consensus"] = {
            "uncertainSpans": q_count,
            "tripleAgreeRatio": cstats["tripleAgreeRatio"],
            "tripleAgreeWords": cstats["tripleAgreeWords"],
            "anchorWords": cstats["anchorWords"],
        }
        raw_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")

    dinle_lines = ["# Dinlenecek (belirsiz)", ""]
    dinle_lines.extend(listen_all or ["- (Belirsiz aralık yok.)"])
    dinle_lines.extend(["", "## KONTROL (üç motor aynı, normalize)", ""])
    dinle_lines.extend(control_all or ["- (Uygun aralık yok.)"])
    (EVAL_ROOT / "dinlenecek.md").write_text("\n".join(dinle_lines) + "\n", encoding="utf-8")

    triple_avg = round(
        sum(r["tripleRatio"] for r in summary_rows) / max(len(summary_rows), 1),
        4,
    )
    ozet = [
        "# ASR eval özet",
        "",
        "> **ZOR/TİPİK ayrımı yalnız 3 çağrıda geçerli** (C-010, C-005, C-011; baseline segment + diyarizasyon). "
        "C-014/C-016'da baseline yok; listedeki geçiş sayıları **—** (veri eksikliği, gerçek sıfır değil).",
        "",
        "> **C-014** ort RMS ~−27/−28 dBFS (diğerlerine göre ~10 dB düşük); kısık kayıt adayı — **ses kısıklığı ≠ düşük kalite** "
        "(SNR ölçülmedi; dinlemede netlik kontrol edilmeli).",
        "",
        "> **Gemini:** bu batch'te 1× HTTP 429, Retry-After ile tamamlandı; ücretsiz katmanda ~10 unary istek sınıra yakın — "
        "canlı Gemini Transcribe için **rate limit riski**.",
        "",
        "> **Groq:** 7 yeni istek, 0 hata; önceki 42 kesitte 22×429'a kıyasla küçük batch — **canlı hat kanıtı değil**.",
        "",
        "## Pencere tablosu",
        "",
        "| çağrı | sha8 | pencere | başlangıç | bitiş | geçiş | ort RMS dBFS | [?] adet | 3'lü uyum oranı | dosya |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in summary_rows:
        rms = row["rmsDbfs"]
        rms_s = "—" if rms is None else (f"{rms}" if rms > float("-inf") else "−∞")
        tr = row["transitions"] if row["transitions"] != "—" else "—"
        if not row["zorValid"] and row["kind"] == "ZOR":
            tr = "—*"
        ozet.append(
            f"| {row['callId']} | {row['sha8']} | {row['kind']} | {row['start']} | {row['end']} | {tr} | "
            f"{rms_s} | {row['qCount']} | {row['tripleRatio']:.2%} | {row['file']} |"
        )
    ozet.extend(
        [
            "",
            "## Süre ve konsensüs",
            f"- Dinlenecek ([?] birleşik aralık): **{total_listen:.0f} s** (pencere içi ±{LISTEN_PAD_S:.0f} s)",
            f"- KONTROL: **{total_control:.0f} s**",
            f"- Normalize sonrası **üç motor aynı** kelime oranı (pencere ort.): **{triple_avg:.2%}**",
            "",
            "Normalizasyon: `benchmark/wer.py` → `normalize_text_for_align` (küçük harf İ/ı, noktalama, "
            "1.000→bin, hnm→hanım).",
        ]
    )
    (EVAL_ROOT / "ozet.md").write_text("\n".join(ozet) + "\n", encoding="utf-8")
    print(f"Güncellendi: {EVAL_ROOT}")


if __name__ == "__main__":
    main()