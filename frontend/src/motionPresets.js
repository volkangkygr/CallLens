export const springNav = { type: "spring", stiffness: 440, damping: 32, mass: 0.68 };
/** ~380–420ms, liquid pill between nav items */
export const springNavIndicator = { type: "spring", stiffness: 390, damping: 32, mass: 0.9 };
export const springPage = { type: "spring", stiffness: 340, damping: 34, mass: 0.85 };
export const springIcon = { type: "spring", stiffness: 560, damping: 24, mass: 0.42 };
export const springTap = { type: "spring", stiffness: 700, damping: 28, mass: 0.4 };
export const springGlow = { type: "spring", stiffness: 220, damping: 28, mass: 0.55 };

export const PAGE_BURST_COUNT = 0;

export function pageMotionVariant(direction, reduced) {
  if (reduced) {
    return {
      initial: { opacity: 0 },
      animate: { opacity: 1 },
      exit: { opacity: 0 },
    };
  }
  const enterX = direction === "forward" ? 28 : direction === "back" ? -28 : 0;
  const exitX = direction === "forward" ? -18 : direction === "back" ? 18 : 0;
  const enterY = direction === "neutral" ? 16 : 22;
  return {
    initial: {
      opacity: 0,
      x: enterX,
      y: enterY,
      scale: 0.98,
    },
    animate: {
      opacity: 1,
      x: 0,
      y: 0,
      scale: 1,
    },
    exit: {
      opacity: 0,
      x: exitX,
      y: 10,
      scale: 0.99,
    },
  };
}