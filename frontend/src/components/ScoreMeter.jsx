import { scoreMeterModel, scoreThreshold } from "../present";
import AnimatedNumber from "./AnimatedNumber";

export default function ScoreMeter({
  score,
  empty = "Henüz yok",
  delay = 0,
  hero = false,
  compact = false,
  barOnly = false,
  inline = false,
  numericOnly = false,
  colored = false,
  target = null,
  targetLabel = "",
  title = "",
}) {
  const model = scoreMeterModel(score, empty);
  const tone = colored ? scoreThreshold(score) : null;
  const fillClass = tone ? `meter-fill is-${tone}` : "meter-fill";
  const notch = typeof target === "number" && !Number.isNaN(target) ? (
    <span
      className="meter-target"
      style={{ left: `${Math.max(0, Math.min(100, target))}%` }}
      title={targetLabel || "85,0 Hedef"}
    />
  ) : null;

  if (model.percent === null) {
    if (inline || numericOnly) {
      return <span className="inline-block text-sm tabular-nums text-muted">{model.label}</span>;
    }
    return <span className="text-sm text-muted">{model.label}</span>;
  }

  if (numericOnly) {
    const toneClass =
      tone === "success" ? "text-positive" : tone === "warning" ? "text-warning" : tone === "danger" ? "text-danger" : "text-ink";
    const hint = title || targetLabel;
    return (
      <span className={`text-sm font-semibold tabular-nums ${toneClass}`} title={hint || undefined}>
        {model.label}
      </span>
    );
  }

  const track = (
    <div className={`meter-track ${hero ? "is-hero" : ""} ${barOnly || compact || inline ? "" : "mt-2"}`} aria-hidden="true">
      <div
        className={fillClass}
        style={{
          width: `${model.percent}%`,
          "--meter": `${model.percent}%`,
          animationDelay: `${delay}ms`,
        }}
      />
      {notch}
    </div>
  );

  if (inline) {
    return (
      <div className="flex items-center gap-3">
        <span className="w-12 shrink-0 text-right text-sm font-medium tabular-nums text-ink">{model.label}</span>
        <div className="w-24 shrink-0">{track}</div>
      </div>
    );
  }

  let figure = <AnimatedNumber value={score} className="text-sm font-medium tabular-nums text-ink" />;
  if (barOnly) {
    figure = null;
  } else if (hero) {
    figure = <AnimatedNumber value={score} className="metric-hero" />;
  }

  return (
    <div className={compact ? "min-w-28" : ""}>
      {figure}
      <div className={barOnly || compact ? "mt-1" : ""}>{track}</div>
      {targetLabel ? <p className="mt-1 text-[10px] text-muted">{targetLabel}</p> : null}
    </div>
  );
}
