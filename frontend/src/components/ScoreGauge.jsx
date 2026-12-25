import { formatDeviation, formatScore } from "../present";

export default function ScoreGauge({ score, originalScore = null, empty = "Henüz yok" }) {
  const currentKnown = typeof score === "number" && !Number.isNaN(score);
  const originalKnown = typeof originalScore === "number" && !Number.isNaN(originalScore);
  const delta = currentKnown && originalKnown && score !== originalScore ? formatDeviation(score - originalScore, "") : "";

  return (
    <div className="flex flex-wrap items-end gap-x-6 gap-y-2">
      <div>
        <p className="text-xs text-muted">Güncel</p>
        <p className="text-[40px] font-semibold leading-none tracking-tight tabular-nums">{formatScore(score, empty)}</p>
      </div>
      <div>
        <p className="text-xs text-muted">AI</p>
        <p className="text-2xl font-semibold leading-none tabular-nums">{formatScore(originalScore, empty)}</p>
      </div>
      {delta ? <p className="pb-1 text-sm tabular-nums text-muted">{delta}</p> : null}
    </div>
  );
}
