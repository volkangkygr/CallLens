import ShellNavLink from "./ShellNavLink";

export default function ShellNav({ groups, queued }) {
  return (
    <nav className="shell-nav mt-6 flex flex-1 flex-col gap-5" aria-label="Ana menü">
      <div className="shell-nav-links">
        {groups.map((group, groupIndex) => (
          <div key={group.label} className={groupIndex > 0 ? "border-t border-[var(--sidebar-border)] pt-5" : ""}>
            <p className="nav-group px-2 text-xs font-medium tracking-wide">{group.label}</p>
            <div className="mt-1.5 flex flex-col gap-0.5">
              {group.links.map((link) => (
                <ShellNavLink
                  key={link.to}
                  to={link.to}
                  end={link.end}
                  title={link.label}
                  label={link.label}
                  icon={link.icon}
                  queueCount={link.to === "/calls" ? queued : 0}
                />
              ))}
            </div>
          </div>
        ))}
      </div>
    </nav>
  );
}
