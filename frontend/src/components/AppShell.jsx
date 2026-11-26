import { useEffect, useMemo, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { BarChart3, ListChecks, LogOut, Moon, PanelLeft, Phone, Search, Sun, Upload, Users } from "lucide-react";
import CommandPalette from "./CommandPalette";
import { CallLensLogo } from "./CallLensLogo";
import MotionIconButton from "./MotionIconButton";
import PageTransition from "./PageTransition";
import ShellNav from "./ShellNav";
import SidebarSpotlight from "./SidebarSpotlight";
import { readCatalog, subscribeCatalog } from "../catalog";
import { queueCount } from "../present";
import { applyTheme, readTheme } from "../theme";

const groups = [
  {
    label: "İnceleme",
    links: [
      { to: "/calls", label: "Çağrılar", icon: Phone, end: false },
      { to: "/performance", label: "Performans", icon: BarChart3, end: true },
    ],
  },
  {
    label: "Yönetim",
    links: [
      { to: "/representatives", label: "Temsilciler", icon: Users, end: true },
      { to: "/questions", label: "Sorular", icon: ListChecks, end: true },
    ],
  },
];

const CRUMBS = {
  "/calls": ["İnceleme", "Çağrılar"],
  "/calls/upload": ["İnceleme", "Çağrı yükle"],
  "/performance": ["İnceleme", "Performans"],
  "/representatives": ["Yönetim", "Temsilciler"],
  "/questions": ["Yönetim", "Sorular"],
};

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

function pageCrumb(pathname) {
  if (pathname.startsWith("/calls/") && pathname !== "/calls/upload") {
    return ["İnceleme", "Denetim dosyası"];
  }
  return CRUMBS[pathname] ?? ["CallLens"];
}

export default function AppShell({ companyName, onSignOut, user }) {
  const location = useLocation();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [paletteKey, setPaletteKey] = useState(0);
  const [compact, setCompact] = useState(false);
  const [theme, setTheme] = useState(readTheme);
  const [calls, setCalls] = useState(() => readCatalog().calls);

  const crumb = useMemo(() => pageCrumb(location.pathname), [location.pathname]);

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
      <SidebarSpotlight className={`app-sidebar no-print ${compact ? "is-compact" : ""}`}>
        <div className="brand-block">
          <div className={`brand-mark ${compact ? "is-compact" : ""}`}>
            <div className="brand-logo-slot">
              <CallLensLogo variant={compact ? "icon" : "full"} theme="dark" size={compact ? 36 : 32} />
            </div>
            <MotionIconButton
              className="sidebar-toggle icon-btn size-8 shrink-0 border-[var(--sidebar-border)] bg-transparent text-[var(--sidebar-muted)] hover:text-[var(--sidebar-fg)]"
              aria-pressed={compact}
              aria-label={compact ? "Menüyü genişlet" : "Menüyü daralt"}
              onClick={() => setCompact((value) => !value)}
            >
              <PanelLeft size={16} aria-hidden="true" />
            </MotionIconButton>
          </div>
          {!compact ? <p className="brand-tagline mt-2 truncate px-0.5">{companyName}</p> : null}
        </div>
        <ShellNav groups={groups} queued={queued} compact={compact} />
        <div className={`sidebar-footer mt-auto px-1 pt-4 ${compact ? "is-compact" : ""}`} title={account.email || undefined}>
          <div className="sidebar-footer-inner">
            <span
              className="grid size-9 shrink-0 place-items-center rounded-lg bg-white/10 text-[11px] font-semibold text-[var(--sidebar-fg)]"
              aria-hidden="true"
            >
              {account.initials}
            </span>
            <p className="nav-meta min-w-0 flex-1 break-all text-xs font-medium leading-tight text-[var(--sidebar-fg)]">{account.name}</p>
            <MotionIconButton
              onClick={onSignOut}
              className="icon-btn size-9 shrink-0 border-[var(--sidebar-border)] bg-transparent text-[var(--sidebar-muted)] hover:text-[var(--sidebar-fg)]"
              title="Çıkış Yap"
              aria-label="Çıkış Yap"
            >
              <LogOut size={16} aria-hidden="true" />
            </MotionIconButton>
          </div>
        </div>
      </SidebarSpotlight>
      <div className="shell-main">
        <div className="topbar-shield no-print">
          <header className="topbar">
            <p className="topbar-crumb min-w-0 truncate">
              <span>{crumb[0]}</span>
              {crumb[1] ? (
                <>
                  {" "}
                  / <strong>{crumb[1]}</strong>
                </>
              ) : null}
            </p>
            <div className="topbar-actions">
              <button type="button" onClick={openPalette} className="btn-ghost gap-2">
                <Search size={15} aria-hidden="true" />
                Ara
                <kbd className="text-xs text-muted">⌘K</kbd>
              </button>
              {critical > 0 ? (
                <span className="badge-count" title="Kritik ihlal">
                  {critical}
                </span>
              ) : null}
              <MotionIconButton
                className="icon-btn size-9"
                aria-label={theme === "dark" ? "Açık tema" : "Koyu tema"}
                onClick={() => setTheme(applyTheme(theme === "dark" ? "light" : "dark"))}
              >
                {theme === "dark" ? <Sun size={16} aria-hidden="true" /> : <Moon size={16} aria-hidden="true" />}
              </MotionIconButton>
              <NavLink to="/calls/upload" className="btn-primary">
                <Upload size={15} aria-hidden="true" />
                Çağrı Yükle
              </NavLink>
            </div>
          </header>
        </div>
        <main className="page-content">
          <PageTransition>
            <Outlet context={{ user }} />
          </PageTransition>
        </main>
      </div>
      <CommandPalette key={paletteKey} open={paletteOpen} onClose={() => setPaletteOpen(false)} />
    </div>
  );
}