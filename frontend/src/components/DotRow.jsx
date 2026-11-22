import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { dotRowLayout, formatCallDate, formatScore } from "../present";

const TICKS = [0, 25, 50, 75, 100];

export default function DotRow({ calls }) {
  const navigate = useNavigate();
  const frameRef = useRef(null);
  const [width, setWidth] = useState(720);
  const [hover, setHover] = useState(null);
  const layout = dotRowLayout(calls);

  useEffect(() => {
    const node = frameRef.current;
    if (!node) {
      return undefined;
    }
    const observer = new ResizeObserver((entries) => {
      const next = entries[0]?.contentRect?.width;
      if (next) {
        setWidth(Math.max(320, Math.floor(next)));
      }
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  if (layout.points.length === 0) {
    return null;
  }

  const height = 240;
  const padLeft = 36;
  const padRight = 16;
  const padTop = 16;
  const padBottom = 36;
  const plotWidth = Math.max(1, width - padLeft - padRight);
  const plotHeight = height - padTop - padBottom;
  const column = plotWidth / layout.dates.length;
  const labelStep = column < 72 ? Math.ceil(72 / column) : 1;
  const yOf = (value) => padTop + ((100 - value) / 100) * plotHeight;

  function open(callId) {
    navigate(`/calls/${callId}`);
  }

  return (
    <div ref={frameRef} className="relative mt-3 w-full">
      <svg
        role="img"
        aria-label="Uygun çağrıların kesin puanları"
        width={width}
        height={height}
        className="block text-muted"
      >
        {TICKS.map((tick) => {
          const y = yOf(tick);
          return (
            <g key={tick}>
              <line x1={padLeft} y1={y} x2={width - padRight} y2={y} stroke="currentColor" strokeOpacity="0.35" />
              <text x={0} y={y + 4} fontSize="11" fill="currentColor">
                {tick}
              </text>
            </g>
          );
        })}
        <line
          x1={padLeft}
          y1={yOf(85)}
          x2={width - padRight}
          y2={yOf(85)}
          stroke="currentColor"
          strokeDasharray="4 4"
        />
        {layout.points.map((point) => {
          const spread = Math.min(18, column * 0.28);
          const offset = point.slotCount > 1 ? (point.slot - (point.slotCount - 1) / 2) * spread : 0;
          const x = padLeft + column * point.dateIndex + column / 2 + offset;
          const y = yOf(point.y);
          return (
            <g
              key={point.callId}
              role="link"
              tabIndex={0}
              className="cursor-pointer"
              onMouseEnter={() => setHover({ ...point, x, y })}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover({ ...point, x, y })}
              onBlur={() => setHover(null)}
              onClick={() => open(point.callId)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  open(point.callId);
                }
              }}
            >
              <circle cx={x} cy={y} r="11" fill="transparent" />
              {point.knockoutFailed ? (
                <circle cx={x} cy={y} r="8" fill="none" stroke="var(--danger)" strokeWidth="1.5" />
              ) : null}
              <circle cx={x} cy={y} r="5" fill="var(--ink)" />
              {point.slot === 0 && point.dateIndex % labelStep === 0 ? (
                <text x={padLeft + column * point.dateIndex + column / 2} y={height - 8} fontSize="11" textAnchor="middle" fill="currentColor">
                  {formatCallDate(point.callDate)}
                </text>
              ) : null}
            </g>
          );
        })}
      </svg>
      {hover ? (
        <div
          className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-xl border border-line bg-surface px-2 py-1 text-xs shadow-none"
          style={{ left: hover.x, top: hover.y - 8 }}
        >
          <p className="font-medium text-ink">{hover.representativeName || "Temsilci"}</p>
          <p className="tabular-nums text-muted">
            {formatScore(hover.score)} · {hover.callId}
          </p>
        </div>
      ) : null}
    </div>
  );
}
