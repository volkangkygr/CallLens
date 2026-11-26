const NAV_ORDER = ["/calls", "/calls/upload", "/performance", "/representatives", "/questions"];

export function normalizeNavPath(pathname) {
  if (typeof pathname !== "string") {
    return "/calls";
  }
  if (pathname.startsWith("/calls/") && pathname !== "/calls/upload") {
    return "/calls";
  }
  const exact = NAV_ORDER.find((route) => pathname === route);
  if (exact) {
    return exact;
  }
  return pathname;
}

export function navRouteRank(pathname) {
  const key = normalizeNavPath(pathname);
  const index = NAV_ORDER.indexOf(key);
  if (index >= 0) {
    return index;
  }
  if (key.startsWith("/calls")) {
    return 0;
  }
  return 100;
}

export function navTransitionDirection(fromPath, toPath) {
  const from = navRouteRank(fromPath);
  const to = navRouteRank(toPath);
  if (to > from) {
    return "forward";
  }
  if (to < from) {
    return "back";
  }
  return "neutral";
}