import { formatSeconds, talkParts } from "../present";

const TONES = ["talk-rep", "talk-customer", "talk-overlap", "talk-silence"];

export default function TalkStack({ call }) {
  const parts = talkParts(call);
  return (
    <div>
      <p className="text-sm font-medium text-ink">Konuşma dağılımı</p>
      {parts ? (
        <div className="mt-2 flex h-2 overflow-hidden rounded-full" aria-hidden="true">
          {parts.map((part, index) => (
            <span
              key={part.label}
              className="h-full"
              style={{ width: `${part.share * 100}%`, background: `var(--${TONES[index] ?? "talk-silence"})` }}
              title={`${part.label} ${formatSeconds(part.value)}`}
            />
          ))}
        </div>
      ) : null}
      <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        <div>
          <dt className="inline">Temsilci </dt>
          <dd className="inline text-ink">{formatSeconds(call?.representativeTalkSeconds)}</dd>
        </div>
        <div>
          <dt className="inline">Müşteri </dt>
          <dd className="inline text-ink">{formatSeconds(call?.customerTalkSeconds)}</dd>
        </div>
        <div>
          <dt className="inline">Örtüşme </dt>
          <dd className="inline text-ink">{formatSeconds(call?.overlapSeconds)}</dd>
        </div>
        <div>
          <dt className="inline">Sessizlik </dt>
          <dd className="inline text-ink">{formatSeconds(call?.silenceSeconds)}</dd>
        </div>
      </dl>
    </div>
  );
}
