import { useEffect, useState } from "react";
import { formatOneDecimal } from "../present";
import { useReducedMotion } from "../motion";

export default function AnimatedNumber({ value, format = formatOneDecimal, className = "" }) {
  const reduced = useReducedMotion();
  const numeric = typeof value === "number" && !Number.isNaN(value);
  const [shown, setShown] = useState(0);

  useEffect(() => {
    if (!numeric || reduced) {
      return undefined;
    }
    const start = performance.now();
    let frame = 0;
    function tick(now) {
      const progress = Math.min(1, (now - start) / 600);
      const eased = 1 - (1 - progress) ** 3;
      setShown(value * eased);
      if (progress < 1) {
        frame = requestAnimationFrame(tick);
      } else {
        setShown(value);
      }
    }
    frame = requestAnimationFrame(tick);
    function finish() {
      setShown(value);
    }
    window.addEventListener("beforeprint", finish);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("beforeprint", finish);
    };
  }, [numeric, reduced, value]);

  if (!numeric) {
    return null;
  }
  const label = format(value);
  const visible = reduced ? value : shown;
  return (
    <span className={`tabular-nums ${className}`} aria-label={label}>
      <span aria-hidden="true">{format(visible)}</span>
    </span>
  );
}
