import { NavLink } from "react-router-dom";

export default function ShellNavLink({ to, end, title, label, icon: Icon, queueCount = 0 }) {
  return (
    <NavLink to={to} end={end} title={title} className="nav-link-slot">
      {({ isActive }) => (
        <span className={`nav-link${isActive ? " is-active" : ""}`}>
          <span className="nav-link-icon" aria-hidden="true">
            <Icon size={16} />
          </span>
          <span className="nav-label">{label}</span>
          {queueCount > 0 ? <span className="queue-count">{queueCount}</span> : null}
        </span>
      )}
    </NavLink>
  );
}
