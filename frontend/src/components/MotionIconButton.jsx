import { motion } from "motion/react";
import { useReducedMotion } from "../motion";
import { springTap } from "../motionPresets";

export default function MotionIconButton({ className = "", children, ...props }) {
  const reduced = useReducedMotion();
  return (
    <motion.button
      type="button"
      className={className}
      whileHover={
        reduced
          ? undefined
          : {
              scale: 1.06,
              boxShadow: "0 0 0 1px color-mix(in srgb, var(--accent) 35%, transparent)",
            }
      }
      whileTap={reduced ? undefined : { scale: 0.94 }}
      transition={springTap}
      {...props}
    >
      {children}
    </motion.button>
  );
}