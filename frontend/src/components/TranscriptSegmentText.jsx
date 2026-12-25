import { transcriptDisplayParts } from "../present";

export default function TranscriptSegmentText({ text, corrections, mode = "original" }) {
  const parts = transcriptDisplayParts(text, corrections, mode);
  if (mode === "corrected") {
    return <span className="text-ink">{parts[0]?.text ?? ""}</span>;
  }
  return (
    <span className="text-ink">
      {parts.map((part, index) => {
        if (part.type === "plain") {
          return <span key={`plain-${index}`}>{part.text}</span>;
        }
        const label = `Orijinal: ${part.text}, AI okuması: ${part.corrected}`;
        const title = part.reason
          ? `${part.corrected} — ${part.reason}`
          : `Bağlama göre: ${part.corrected}`;
        return (
          <span
            key={`corr-${index}`}
            className="transcript-correction group/corr relative inline"
            title={title}
            aria-label={label}
          >
            <span className="transcript-correction__original">{part.text}</span>
            <span className="transcript-correction__chip ml-0.5 inline-flex">
              → {part.corrected}
            </span>
          </span>
        );
      })}
    </span>
  );
}