import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { paletteItems, readCatalog, subscribeCatalog } from "../catalog";

export default function CommandPalette({ open, onClose }) {
  const navigate = useNavigate();
  const inputRef = useRef(null);
  const [query, setQuery] = useState("");
  const [catalog, setCatalog] = useState(readCatalog);
  const [active, setActive] = useState(0);
  const items = useMemo(() => paletteItems(query, catalog), [query, catalog]);
  const activeIndex = items.length === 0 ? 0 : Math.min(active, items.length - 1);

  useEffect(() => subscribeCatalog(setCatalog), []);

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const frame = requestAnimationFrame(() => inputRef.current?.focus());
    return () => cancelAnimationFrame(frame);
  }, [open]);

  if (!open) {
    return null;
  }

  function choose(item) {
    if (!item) {
      return;
    }
    onClose();
    navigate(item.to);
  }

  function onKeyDown(event) {
    if (event.key === "Escape") {
      event.preventDefault();
      onClose();
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActive((current) => (items.length === 0 ? 0 : (Math.min(current, items.length - 1) + 1) % items.length));
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((current) => {
        const index = items.length === 0 ? 0 : Math.min(current, items.length - 1);
        return items.length === 0 ? 0 : (index - 1 + items.length) % items.length;
      });
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      choose(items[activeIndex]);
    }
  }

  const activeId = items[activeIndex]?.id ?? "";

  return (
    <div className="fixed inset-0 z-40 grid place-items-start justify-center bg-canvas/55 px-4 pt-[12vh] backdrop-blur-sm" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Komut paleti"
        className="w-full max-w-xl overflow-hidden rounded-2xl border border-line bg-[var(--glass-bg-strong)] shadow-[var(--glass-shadow)]"
        onMouseDown={(event) => event.stopPropagation()}
        onKeyDown={onKeyDown}
      >
        <input
          ref={inputRef}
          role="combobox"
          aria-expanded="true"
          aria-controls="palette-list"
          aria-activedescendant={activeId || undefined}
          aria-autocomplete="list"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Sayfa, çağrı veya temsilci"
          className="w-full border-b border-line bg-transparent px-4 py-3 text-sm text-ink outline-none"
        />
        <ul id="palette-list" role="listbox" className="max-h-80 overflow-y-auto py-2">
          {items.length === 0 ? (
            <li className="px-4 py-3 text-sm text-muted">Eşleşme yok</li>
          ) : (
            items.map((item, index) => (
              <li key={item.id} role="presentation">
                <button
                  id={item.id}
                  type="button"
                  role="option"
                  aria-selected={index === activeIndex}
                  className={`flex w-full items-baseline justify-between px-4 py-2 text-left text-sm ${
                    index === activeIndex ? "bg-accent text-accent-ink" : "text-ink"
                  }`}
                  onMouseEnter={() => setActive(index)}
                  onClick={() => choose(item)}
                >
                  <span>{item.label}</span>
                  {item.hint ? <span className={index === activeIndex ? "text-accent-ink" : "text-muted"}>{item.hint}</span> : null}
                </button>
              </li>
            ))
          )}
        </ul>
      </div>
    </div>
  );
}
