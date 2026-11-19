import { NavLink, Outlet } from "react-router-dom";

const links = [
  { to: "/calls", label: "Çağrılar" },
  { to: "/representatives", label: "Temsilciler" },
  { to: "/questions", label: "Sorular" },
  { to: "/performance", label: "Performans" },
];

export default function AppShell({ companyName, onSignOut, user }) {
  return (
    <div className="flex min-h-screen bg-slate-100 text-slate-900">
      <aside className="no-print flex w-56 shrink-0 flex-col border-r border-slate-200 bg-white px-4 py-5">
        <p className="text-lg font-semibold">CallLens</p>
        <p className="mt-1 text-sm text-slate-600">{companyName}</p>
        <nav className="mt-6 flex flex-col gap-1">
          {links.map((link) => (
            <NavLink
              key={link.to}
              to={link.to}
              className={({ isActive }) =>
                `rounded-md px-3 py-2 text-sm font-medium ${
                  isActive ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100"
                }`
              }
            >
              {link.label}
            </NavLink>
          ))}
        </nav>
        <button
          type="button"
          onClick={onSignOut}
          className="mt-auto rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-800"
        >
          Çıkış Yap
        </button>
      </aside>
      <main className="min-w-0 flex-1 px-6 py-6">
        <Outlet context={{ user }} />
      </main>
    </div>
  );
}
