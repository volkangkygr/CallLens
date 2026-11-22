import { useEffect, useState } from "react";
import { formatScore, scoreMeterModel } from "../present";
import { useReducedMotion } from "../motion";

const CX = 100;
const CY = 108;
const RADIUS = 78;

function point(score, radius) {
  const angle = Math.PI * (1 - Math.max(0, Math.min(100, score)) / 100);
  return {
    x: CX + radius * Math.cos(angle),
    y: CY - radius * Math.sin(angle),
  };
}

export default function ScoreGauge({ score, originalScore = null, empty = "Henüz yok" }) {
  const reduced = useReducedMotion();
  const model = scoreMeterModel(score, empty);
  const original = scoreMeterModel(originalScore, empty);
  const target = model.percent ?? 0;
  const [shown, setShown] = useState(reduced || model.percent === null ? target : 0);

  useEffect(() => {
    if (model.percent === null || reduced) {
      return undefined;
    }
    const start = performance.now();
    let frame = 0;
    function tick(now) {
      const progress = Math.min(1, (now - start) / 600);
      const eased = 1 - (1 - progress) ** 3;
      setShown(target * eased);
      if (progress < 1) {
        frame = requestAnimationFrame(tick);
      } else {
        setShown(target);
      }
    }
    frame = requestAnimationFrame(tick);
    function finish() {
      setShown(target);
    }
    window.addEventListener("beforeprint", finish);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("beforeprint", finish);
    };
  }, [model.percent, reduced, target]);

  const visible = model.percent === null ? 0 : reduced ? target : shown;
  const needle = point(visible, RADIUS - 18);
  const showOriginal = original.percent !== null && model.percent !== null && original.percent !== model.percent;
  const marker = showOriginal ? point(original.percent, RADIUS) : null;
  const arc = `M ${CX - RADIUS} ${CY} A ${RADIUS} ${RADIUS} 0 0 1 ${CX + RADIUS} ${CY}`;
  const length = Math.PI * RADIUS;
  const dash = model.percent === null ? 0 : (visible / 100) * length;

  return (
    <div className="gauge">
      <svg viewBox="0 0 200 128" role="img" aria-label={model.percent === null ? empty : `Güncel puan ${model.label}`}>
        <path d={arc} className="gauge-track" pathLength={length} />
        {model.percent === null ? null : (
          <path d={arc} className="gauge-value" pathLength={length} strokeDasharray={`${dash} ${length}`} />
        )}
        {marker ? <circle cx={marker.x} cy={marker.y} r="4.5" className="gauge-marker" /> : null}
        {model.percent === null ? null : (
          <line x1={CX} y1={CY} x2={needle.x} y2={needle.y} className="gauge-needle" />
        )}
        <circle cx={CX} cy={CY} r="4" className="gauge-hub" />
      </svg>
      <div className="gauge-readout">
        {model.percent === null ? (
          <p className="text-sm text-muted">{model.label}</p>
        ) : (
          <p className="gauge-score tabular-nums">{model.label}</p>
        )}
        <p className="text-xs text-muted">güncel</p>
        {showOriginal ? <p className="mt-1 text-xs text-muted">AI {formatScore(originalScore)}</p> : null}
      </div>
    </div>
  );
}
