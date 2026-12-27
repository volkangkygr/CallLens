import { Star } from "lucide-react";
import { csatLabel, formatOneDecimal } from "../present";

function Stars({ fills }) {
  return (
    <span className="inline-flex gap-0.5" aria-hidden="true">
      {fills.map((fill, index) => (
        <span key={index} className="relative inline-flex text-muted/40">
          <Star size={14} strokeWidth={1.75} />
          <span className="absolute inset-y-0 left-0 overflow-hidden text-warning" style={{ width: `${fill * 100}%` }}>
            <Star size={14} strokeWidth={1.75} className="fill-warning" />
          </span>
        </span>
      ))}
    </span>
  );
}

export default function CsatMeter({
  average,
  voteCount,
  empty = "Henüz yok",
  showSample = false,
  inline = false,
  compact = false,
}) {
  const model = csatLabel(average, voteCount, empty);
  if (!model.fills) {
    return compact ? <span className="inline-block w-10 text-muted" aria-hidden="true" /> : <span className="text-sm text-muted">{model.label}</span>;
  }
  const lowSample = showSample && voteCount < 5;
  if (compact) {
    const short = formatOneDecimal(average);
    return (
      <span
        className="inline-flex items-center gap-1 text-sm font-medium tabular-nums text-ink"
        title={`${model.label} · ${model.votes}`}
      >
        <Star size={14} className="shrink-0 text-warning" strokeWidth={1.75} aria-hidden="true" />
        {short}
      </span>
    );
  }
  if (inline) {
    const short = formatOneDecimal(average);
    return (
      <div className="rep-csat-inline flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
        <span className="text-sm font-medium tabular-nums text-ink" title={`${model.label} · ${model.votes}`}>
          {short}
        </span>
        <Stars fills={model.fills} />
        <span className="text-xs text-muted">{model.votes}</span>
      </div>
    );
  }
  return (
    <div className={lowSample ? "opacity-60" : ""}>
      <p className="text-sm font-medium tabular-nums text-ink">
        {model.label}
        <span className="ml-2 text-xs font-normal text-muted"> · {model.votes}</span>
      </p>
      <div className="mt-1">
        <Stars fills={model.fills} />
      </div>
      {lowSample ? (
        <span className="mt-1 inline-flex rounded-full border border-line px-2 py-0.5 text-[11px] text-muted">
          Düşük örnek (n={voteCount})
        </span>
      ) : null}
    </div>
  );
}
