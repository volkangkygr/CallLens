import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { BarChart3, ListChecks, LogOut, Moon, PanelLeft, Phone, Search, Sun, Upload, Users } from "lucide-react";
import CommandPalette from "./CommandPalette";
import { readCatalog, subscribeCatalog } from "../catalog";
import { queueCount } from "../present";
import { applyTheme, readTheme } from "../theme";

const groups = [
  {
    label: "İzleme",
    links: [
      { to: "/calls", label: "Çağrılar", icon: Phone, end: false },
      { to: "/performance", label: "Performans", icon: BarChart3, end: true },
    ],
  },
  {
    label: "Tanım",
    links: [
      { to: "/representatives", label: "Temsilciler", icon: Users, end: true },
      { to: "/questions", label: "Sorular", icon: ListChecks, end: true },
    ],
  },
];

function accountIdentity(user) {
  const email = typeof user?.email === "string" ? user.email : "";
  const display = typeof user?.displayName === "string" ? user.displayName.trim() : "";
  const mailbox = email.includes("@") ? email.slice(0, email.indexOf("@")) : email;
  const name = display || mailbox || "Hesap";
  const parts = name.split(/[\s._-]+/).filter(Boolean);
  const letters = parts.slice(0, 2).map((part) => part.charAt(0)).join("");
  return {
    email,
    name,
    initials: (letters || "C").toLocaleUpperCase("tr-TR"),
  };
}

export default function AppShell({ companyName, onSignOut, user }) {
  const location = useLocation();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [paletteKey, setPaletteKey] = useState(0);
  const [compact, setCompact] = useState(false);
  const [theme, setTheme] = useState(readTheme);
  const [calls, setCalls] = useState(() => readCatalog().calls);

  function openPalette() {
    setPaletteKey((key) => key + 1);
    setPaletteOpen(true);
  }

  useEffect(() => subscribeCatalog((snapshot) => setCalls(snapshot.calls)), []);

  useEffect(() => {
    function onKey(event) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteKey((key) => key + 1);
        setPaletteOpen((open) => !open);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const queued = queueCount(calls);
  const critical = calls.filter((call) => call?.knockoutFailed && call.processingStatus !== "Deleting").length;
  const account = accountIdentity(user);

  return (
    <div className={`shell ${compact ? "is-compact" : ""}`}>
      <aside className={`nav-pill glass no-print ${compact ? "is-compact" : ""}`}>
        <div className="flex items-center gap-2 px-2">
          <button
            type="button"
            className="grid size-8 place-items-center rounded-full text-ink"
            aria-pressed={compact}
            aria-label={compact ? "Menüyü genişlet" : "Menüyü daralt"}
            onClick={() => setCompact((value) => !value)}
          >
            <PanelLeft size={16} aria-hidden="true" />
          </button>
          <div className="nav-meta min-w-0">
            <p className="truncate text-sm font-semibold">CallLens</p>
            <p className="truncate text-xs text-muted">{companyName}</p>
          </div>
        </div>
        <nav className="mt-5 flex flex-1 flex-col gap-4">
          {groups.map((group, groupIndex) => (
            <div key={group.label} className={groupIndex > 0 ? "border-t border-line pt-4" : ""}>
              <p className="nav-group px-3 text-[11px] font-medium tracking-wide text-muted">{group.label}</p>
              <div className="mt-1 flex flex-col gap-1">
                {group.links.map((link) => {
                  const Icon = link.icon;
                  return (
                    <NavLink
                      key={link.to}
                      to={link.to}
                      end={link.end}
                      title={link.label}
                      className={({ isActive }) => `nav-link ${isActive ? "is-active" : ""}`}
                    >
                      <Icon size={16} aria-hidden="true" />
                      <span className="nav-label">{link.label}</span>
                      {link.to === "/calls" && queued > 0 ? <span className="queue-count">{queued}</span> : null}
                    </NavLink>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>
        <div className="mt-auto border-t border-line px-1 pt-3" title={account.email || undefined}>
          <div className="flex items-center gap-2">
            <span className="grid size-8 shrink-0 place-items-center rounded-full bg-raised text-[11px] font-semibold text-ink" aria-hidden="true">
              {account.initials}
            </span>
            <p className="nav-meta min-w-0 flex-1 break-all text-xs font-medium leading-tight text-ink">{account.name}</p>
            <button
              type="button"
              onClick={onSignOut}
              className="grid size-8 shrink-0 place-items-center rounded-full text-ink"
              title="Çıkış Yap"
              aria-label="Çıkış Yap"
            >
              <LogOut size={16} aria-hidden="true" />
            </button>
          </div>
        </div>
      </aside>
      <div className="shell-main">
        <div className="topbar-shield no-print">
        <header className="topbar glass">
          <p className="truncate text-sm font-medium text-ink">{companyName}</p>
          <button type="button" onClick={openPalette} className="btn-ghost gap-2">
            <Search size={15} aria-hidden="true" />
            Ara
            <kbd className="text-xs text-muted">⌘K</kbd>
          </button>
          <div className="flex items-center justify-end gap-2">
            {critical > 0 ? (
              <span className="badge-count" title="Kritik ihlal">
                {critical}
              </span>
            ) : null}
            <button
              type="button"
              className="grid size-9 place-items-center rounded-full border border-line text-ink"
              aria-label={theme === "dark" ? "Açık tema" : "Koyu tema"}
              onClick={() => setTheme(applyTheme(theme === "dark" ? "light" : "dark"))}
            >
              {theme === "dark" ? <Sun size={16} aria-hidden="true" /> : <Moon size={16} aria-hidden="true" />}
            </button>
            <NavLink to="/calls/upload" className="btn-primary">
              <Upload size={15} aria-hidden="true" />
              Çağrı Yükle
            </NavLink>
          </div>
        </header>
        </div>
        <main>
          <div key={location.pathname} className="page-enter">
            <Outlet context={{ user }} />
          </div>
        </main>
      </div>
      <CommandPalette key={paletteKey} open={paletteOpen} onClose={() => setPaletteOpen(false)} />
    </div>
  );
}
