export default function EmptyState({ title, variant = "generic", action = null }) {
  return (
    <div className="mt-10 flex flex-col items-center text-center">
      <EmptyArt variant={variant} />
      <p className="mt-3 max-w-sm text-sm text-muted">{title}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

function EmptyArt({ variant }) {
  if (variant === "calls") {
    return (
      <svg width="88" height="56" viewBox="0 0 88 56" aria-hidden="true">
        <rect x="8" y="10" width="72" height="36" rx="8" fill="none" stroke="var(--line)" />
        <path d="M20 28h28M20 36h18" stroke="var(--ink)" strokeWidth="2" strokeLinecap="round" />
        <circle cx="64" cy="28" r="6" fill="none" stroke="var(--muted)" />
      </svg>
    );
  }
  if (variant === "questions") {
    return (
      <svg width="88" height="56" viewBox="0 0 88 56" aria-hidden="true">
        <rect x="16" y="8" width="56" height="40" rx="8" fill="none" stroke="var(--line)" />
        <path d="M32 24h24M32 32h16" stroke="var(--ink)" strokeWidth="2" strokeLinecap="round" />
      </svg>
    );
  }
  return (
    <svg width="88" height="56" viewBox="0 0 88 56" aria-hidden="true">
      <circle cx="44" cy="28" r="16" fill="none" stroke="var(--line)" />
      <path d="M44 20v10" stroke="var(--ink)" strokeWidth="2" strokeLinecap="round" />
      <circle cx="44" cy="36" r="1.5" fill="var(--ink)" />
    </svg>
  );
}