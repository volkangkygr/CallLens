import { AlertOctagon, ArrowUpRight, TriangleAlert } from "lucide-react";
import { attentionItems, callBadge, signalLabels, signalLayers } from "../present";

const ICONS = {
  knockout: AlertOctagon,
  escalation: ArrowUpRight,
  mismatch: TriangleAlert,
};

const TONE = {
  positive: "border-positive/40 text-positive",
  warning: "border-warning/40 text-warning",
  danger: "border-danger/40 text-danger",
  neutral: "border-line text-muted",
};

export function StatusBadge({ call }) {
  const badge = callBadge(call);
  if (!badge) {
    return null;
  }
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs ${TONE[badge.tone]}`}>
      {badge.label}
    </span>
  );
}

export function SignalList({ call }) {
  const rows = signalLabels(call);
  if (rows.length === 0) {
    return null;
  }
  return (
    <div className="flex flex-col items-start gap-1">
      {rows.map((row) => {
        const Icon = ICONS[row.id];
        return (
          <span key={row.id} className={`inline-flex items-center gap-1 text-xs ${TONE[row.tone]}`}>
            {Icon ? <Icon size={16} aria-hidden="true" /> : null}
            {row.label}
          </span>
        );
      })}
    </div>
  );
}

export function SignalLayers({ call }) {
  const layers = signalLayers(call);
  if (!layers.violation && layers.risk.length === 0 && !layers.sentiment) {
    return <span className="text-sm text-muted">—</span>;
  }
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 leading-tight">
      {layers.violation ? (
        <span className="inline-flex items-center gap-1 text-[11px] text-danger">
          <AlertOctagon size={13} aria-hidden="true" />
          {layers.violation}
        </span>
      ) : null}
      {layers.risk.map((item) => (
        <span key={item.id} className="inline-flex items-center gap-1 text-[11px] text-warning">
          <TriangleAlert size={13} aria-hidden="true" />
          {item.label}
        </span>
      ))}
      {layers.sentiment ? <span className="text-[11px] text-muted">{layers.sentiment}</span> : null}
    </div>
  );
}

export function AttentionCell({ call }) {
  const items = attentionItems(call);
  if (items.length === 0) {
    return <span className="inline-block min-h-[1.25rem]" aria-hidden="true" />;
  }
  const visible = items.slice(0, 2);
  const overflow = items.length - visible.length;
  const overflowTitle = overflow > 0 ? items.slice(2).map((item) => item.label).join(", ") : "";
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-1.5" role="list" aria-label="Dikkat gerektiren durumlar">
      {visible.map((item) => (
        <span
          key={item.id}
          role="listitem"
          title={item.title || undefined}
          className={`inline-flex max-w-full items-center rounded-full border px-2 py-0.5 text-[11px] leading-none ${TONE[item.tone]}`}
        >
          <span className="truncate">{item.label}</span>
        </span>
      ))}
      {overflow > 0 ? (
        <span className="text-[11px] text-muted" title={overflowTitle}>
          +{overflow}
        </span>
      ) : null}
    </div>
  );
}

export function ManualDot({ call }) {
  if (!call?.isManuallyOverridden) {
    return null;
  }
  return (
    <span className="inline-flex rounded-full border border-line px-2 py-0.5 text-xs text-muted" title="Manuel düzenlendi">
      Düzeltildi
    </span>
  );
}
