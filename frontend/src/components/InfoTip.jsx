import { CircleHelp } from "lucide-react";

export default function InfoTip({ children, label = "Açıklama", placement = "above" }) {
  if (!children) {
    return null;
  }
  const bubbleClass =
    placement === "below"
      ? "top-full mt-1.5"
      : "bottom-full mb-1.5";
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
        className={`info-tip__bubble pointer-events-none absolute right-0 ${bubbleClass} z-50 hidden w-64 max-w-[min(16rem,calc(100vw-2rem))] rounded-xl border border-line bg-canvas p-2.5 text-left text-xs leading-relaxed text-muted shadow-[var(--glass-shadow)] group-hover:block group-focus-within:block`}
      >
        {children}
      </span>
    </span>
  );
}