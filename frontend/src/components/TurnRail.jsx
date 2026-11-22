import { turnLayout } from "../present";

export default function TurnRail({ segments, roles, duration, time, activeSegmentId, onSeek }) {
  const layout = turnLayout(segments, duration);
  if (layout.items.length === 0) {
    return null;
  }
  const playhead = layout.span > 0 ? Math.max(0, Math.min(1, (Number(time) || 0) / layout.span)) : 0;
  return (
    <div className="no-print relative mt-3 h-10">
      {layout.items.map((item) => {
        const source = segments.find((segment) => segment.segmentId === item.segmentId);
        const role = roles?.[source?.speakerLabel];
        const tone = role === "Representative" ? "turn-rep" : "turn-customer";
        const active = item.segmentId === activeSegmentId;
        return (
          <button
            key={item.segmentId}
            type="button"
            title={source?.text || item.segmentId}
            aria-label={source?.text || item.segmentId}
            aria-current={active ? "true" : undefined}
            className={`turn-slice absolute top-2 h-6 rounded-sm ${tone} ${active ? "is-active" : "opacity-80"}`}
            style={{ left: `${item.left * 100}%`, width: `${Math.min(item.width, 1 - item.left) * 100}%` }}
            onClick={() => onSeek(item.start)}
          />
        );
      })}
      <span
        className="playhead pointer-events-none absolute top-0 h-full w-0.5"
        style={{ left: `${playhead * 100}%` }}
        aria-hidden="true"
      />
    </div>
  );
}
