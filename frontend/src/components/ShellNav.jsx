import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { motion } from "motion/react";
import NavGooDefs from "./NavGooDefs";
import ShellNavLink from "./ShellNavLink";
import { useReducedMotion } from "../motion";

const GOO_EASE = [0.34, 1.56, 0.64, 1];
const HEAD_MS = 0.42;
const TAIL_LAG_S = 0.11;

function isActivePath(pathname, to, end) {
  if (end) {
    return pathname === to;
  }
  return pathname === to || (to !== "/" && pathname.startsWith(`${to}/`));
}

function measureBox(nav, activeEl) {
  const navRect = nav.getBoundingClientRect();
  const itemRect = activeEl.getBoundingClientRect();
  return {
    top: itemRect.top - navRect.top,
    left: itemRect.left - navRect.left,
    width: itemRect.width,
    height: itemRect.height,
  };
}

function tailLagBox(box) {
  const width = Math.max(16, box.width * 0.46);
  const height = Math.max(14, box.height * 0.52);
  return {
    top: box.top + (box.height - height) / 2,
    left: box.left + (box.width - width) / 2,
    width,
    height,
  };
}

function boxesEqual(a, b) {
  if (!a || !b) {
    return false;
  }
  return a.top === b.top && a.left === b.left && a.width === b.width && a.height === b.height;
}

export default function ShellNav({ groups, queued, compact }) {
  const location = useLocation();
  const reduced = useReducedMotion();
  const navRef = useRef(null);
  const itemRefs = useRef({});
  const prevHeadBox = useRef(null);
  const tailStartRef = useRef(null);
  const [headBox, setHeadBox] = useState(null);
  const [tailBox, setTailBox] = useState(null);
  const [traveling, setTraveling] = useState(false);

  const registerRef = useCallback((to, element) => {
    if (element) {
      itemRefs.current[to] = element;
    } else {
      delete itemRefs.current[to];
    }
  }, []);

  const resolveActive = useCallback(() => {
    for (const group of groups) {
      for (const link of group.links) {
        if (isActivePath(location.pathname, link.to, link.end)) {
          return itemRefs.current[link.to] ?? null;
        }
      }
    }
    return null;
  }, [groups, location.pathname]);

  const applyGeometry = useCallback(() => {
    const nav = navRef.current;
    const activeEl = resolveActive();
    if (!nav || !activeEl) {
      return;
    }
    const next = measureBox(nav, activeEl);
    const moved = prevHeadBox.current && !boxesEqual(prevHeadBox.current, next);

    if (reduced) {
      setTraveling(false);
      setHeadBox(next);
      setTailBox(next);
      prevHeadBox.current = next;
      return;
    }

    if (moved) {
      tailStartRef.current = tailLagBox(prevHeadBox.current);
      setTraveling(true);
      setHeadBox(next);
      setTailBox(next);
      window.setTimeout(() => {
        setTraveling(false);
        tailStartRef.current = null;
      }, HEAD_MS * 1000 + 50);
    } else {
      setTraveling(false);
      setHeadBox(next);
      setTailBox(next);
    }
    prevHeadBox.current = next;
  }, [resolveActive, reduced]);

  useLayoutEffect(() => {
    applyGeometry();
  }, [applyGeometry, compact, location.pathname]);

  useLayoutEffect(() => {
    const nav = navRef.current;
    if (!nav || typeof ResizeObserver === "undefined") {
      return undefined;
    }
    const observer = new ResizeObserver(() => applyGeometry());
    observer.observe(nav);
    return () => observer.disconnect();
  }, [applyGeometry]);

  const headTransition = reduced
    ? { duration: 0.01 }
    : { duration: HEAD_MS, ease: GOO_EASE };
  const tailTransition = reduced
    ? { duration: 0.01 }
    : { duration: HEAD_MS, delay: TAIL_LAG_S, ease: GOO_EASE };

  return (
    <nav ref={navRef} className="shell-nav mt-6 flex flex-1 flex-col gap-5">
      <NavGooDefs filterId="sidebar-gooey" />
      {headBox && tailBox ? (
        <div
          className="sidebar-gooey-host"
          style={reduced ? undefined : { filter: "url(#sidebar-gooey)" }}
          aria-hidden="true"
        >
          <motion.div
            className={`goo-blob goo-head${traveling ? " is-traveling" : " is-settled"}`}
            initial={false}
            animate={{
              top: headBox.top,
              left: headBox.left,
              width: headBox.width,
              height: headBox.height,
              borderRadius: traveling ? 18 : 10.4,
            }}
            transition={{
              top: headTransition,
              left: headTransition,
              width: headTransition,
              height: headTransition,
              borderRadius: headTransition,
            }}
            style={{ transformOrigin: "center center" }}
          />
          <motion.div
            className={`goo-blob goo-tail${traveling ? " is-traveling" : " is-settled"}`}
            initial={
              traveling && tailStartRef.current
                ? {
                    top: tailStartRef.current.top,
                    left: tailStartRef.current.left,
                    width: tailStartRef.current.width,
                    height: tailStartRef.current.height,
                  }
                : false
            }
            animate={
              traveling
                ? {
                    top: tailLagBox(tailBox).top,
                    left: tailLagBox(tailBox).left,
                    width: tailLagBox(tailBox).width,
                    height: tailLagBox(tailBox).height,
                    borderRadius: 999,
                  }
                : {
                    top: tailBox.top,
                    left: tailBox.left,
                    width: tailBox.width,
                    height: tailBox.height,
                    borderRadius: 10.4,
                  }
            }
            transition={tailTransition}
            style={{ transformOrigin: "center center" }}
          />
        </div>
      ) : null}
      <div className="shell-nav-links">
        {groups.map((group, groupIndex) => (
          <div key={group.label} className={groupIndex > 0 ? "border-t border-[var(--sidebar-border)] pt-5" : ""}>
            <p className="nav-group px-2 text-[11px] font-medium tracking-wide">{group.label}</p>
            <div className="mt-1.5 flex flex-col gap-0.5">
              {group.links.map((link) => (
                <ShellNavLink
                  key={link.to}
                  to={link.to}
                  end={link.end}
                  title={link.label}
                  label={link.label}
                  icon={link.icon}
                  registerRef={registerRef}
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