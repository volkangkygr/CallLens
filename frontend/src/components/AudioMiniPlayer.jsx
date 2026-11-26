import { Pause, Play } from "lucide-react";

function clock(value) {
  const total = Math.max(0, Math.floor(Number(value) || 0));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

export default function AudioMiniPlayer({ visible, playing, disabled, time, duration, onToggle }) {
  if (!visible) {
    return null;
  }
  const ratio = duration > 0 ? time / duration : 0;
  return (
    <div className="audio-mini no-print" role="region" aria-label="Mini ses oynatıcı">
      <button
        type="button"
        className="btn-primary size-9 shrink-0 rounded-full p-0"
        onClick={onToggle}
        disabled={disabled}
        aria-label={playing ? "Duraklat" : "Oynat"}
      >
        {playing ? <Pause size={14} aria-hidden="true" /> : <Play size={14} aria-hidden="true" />}
      </button>
      <div className="audio-mini-track" aria-hidden="true">
        <span className="audio-mini-fill" style={{ width: `${Math.min(100, ratio * 100)}%` }} />
      </div>
      <p className="audio-mini-time tabular-nums">
        {clock(time)} / {clock(duration)}
      </p>
    </div>
  );
}