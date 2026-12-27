import { CircleHelp } from "lucide-react";

export default function InfoTip({ children, label = "Açıklama", placement = "above", align = "end" }) {
  if (!children) {
    return null;
  }
  const bubbleClass =
    placement === "below"
      ? "top-full mt-1.5"
      : "bottom-full mb-1.5";
  const alignClass =
    align === "start" ? "left-0" : align === "center" ? "left-1/2 -translate-x-1/2" : "right-0";
  return (
    <span className="info-tip group relative z-30 inline-flex shrink-0">
      <button
        type="button"
        className="icon-btn size-7 text-muted hover:text-ink"
        aria-label={label}
        onClick={(event) => event.stopPropagation()}
      >
        <CircleHelp size={14} strokeWidth={2} aria-hidden="true" />
      </button>
      <span
        role="tooltip"
        className={`info-tip__bubble pointer-events-none absolute ${alignClass} ${bubbleClass} z-50 hidden w-64 max-w-[min(16rem,calc(100vw-2rem))] rounded-xl border border-line bg-canvas p-2.5 text-left text-xs leading-relaxed text-muted shadow-[var(--glass-shadow)] group-hover:block group-focus-within:block`}
      >
        {children}
      </span>
    </span>
  );
}