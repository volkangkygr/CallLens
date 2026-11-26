const SECTIONS = [
  { id: "section-audio", label: "Ses" },
  { id: "section-transcript", label: "Transkript" },
  { id: "section-evaluation", label: "Değerlendirme" },
  { id: "section-csat", label: "Müşteri bağlantısı" },
  { id: "section-roles", label: "Roller" },
  { id: "section-notes", label: "Notlar" },
];

export default function SectionNav({ visibleIds }) {
  const allowed = visibleIds ? new Set(visibleIds) : null;
  const items = allowed ? SECTIONS.filter((item) => allowed.has(item.id)) : SECTIONS;

  if (items.length < 3) {
    return null;
  }

  function scrollTo(id) {
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  return (
    <nav className="section-nav no-print" aria-label="Sayfa bölümleri">
      {items.map((item) => (
        <button key={item.id} type="button" className="section-nav-link" onClick={() => scrollTo(item.id)}>
          {item.label}
        </button>
      ))}
    </nav>
  );
}