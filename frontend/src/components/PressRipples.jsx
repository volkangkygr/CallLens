import { motion } from "motion/react";

export default function PressRipples({ ripples, onComplete }) {
  return ripples.map((ripple) => (
    <motion.span
      key={ripple.id}
      className="press-ripple"
      style={{ left: ripple.x, top: ripple.y }}
      initial={{ scale: 0.2, opacity: 0.75 }}
      animate={{ scale: 5.5, opacity: 0 }}
      transition={{ duration: 0.85, ease: [0.16, 1, 0.3, 1] }}
      onAnimationComplete={() => onComplete(ripple.id)}
    />
  ));
}