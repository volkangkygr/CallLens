import { useEffect, useState } from "react";

const BARS = 88;

function peaksFromBuffer(buffer) {
  const raw = buffer.getChannelData(0);
  const size = Math.max(1, Math.floor(raw.length / BARS));
  const next = [];
  for (let index = 0; index < BARS; index += 1) {
    const start = index * size;
    let peak = 0;
    const step = Math.max(1, Math.floor(size / 24));
    for (let offset = 0; offset < size; offset += step) {
      const sample = Math.abs(raw[start + offset] || 0);
      if (sample > peak) {
        peak = sample;
      }
    }
    next.push(peak);
  }
  const max = Math.max(...next, 0.0001);
  return next.map((value) => Math.max(0.06, value / max));
}

export default function Waveform({ src, audioData, progress = 0, onSeek }) {
  const [peaks, setPeaks] = useState(null);

  useEffect(() => {
    if (!audioData && !src) {
      return undefined;
    }
    let cancelled = false;
    const context = new AudioContext();
    setPeaks(null);

    async function decode() {
      try {
        let bytes = audioData;
        if (!bytes && src) {
          const response = await fetch(src);
          bytes = await response.arrayBuffer();
        }
        if (!bytes || cancelled) {
          return;
        }
        const buffer = await context.decodeAudioData(bytes.slice(0));
        if (!cancelled) {
          setPeaks(peaksFromBuffer(buffer));
        }
      } catch {
        if (!cancelled) {
          setPeaks(null);
        }
      } finally {
        context.close().catch(() => {});
      }
    }

    decode();
    return () => {
      cancelled = true;
    };
  }, [src, audioData]);

  function seek(event) {
    if (!onSeek) {
      return;
    }
    const rect = event.currentTarget.getBoundingClientRect();
    const ratio = rect.width > 0 ? (event.clientX - rect.left) / rect.width : 0;
    onSeek(Math.max(0, Math.min(1, ratio)));
  }

  const clamped = Math.max(0, Math.min(1, progress || 0));

  if (!peaks) {
    return (
      <button type="button" className="wave-fallback" onClick={seek} aria-label="Ses ilerlemesi">
        <span style={{ width: `${clamped * 100}%` }} />
      </button>
    );
  }

  return (
    <button type="button" className="wave" onClick={seek} aria-label="Ses dalgası">
      {peaks.map((peak, index) => {
        const played = (index + 0.5) / peaks.length <= clamped;
        return (
          <span
            key={index}
            className={played ? "is-played" : ""}
            style={{ height: `${Math.round(peak * 100)}%` }}
          />
        );
      })}
    </button>
  );
}