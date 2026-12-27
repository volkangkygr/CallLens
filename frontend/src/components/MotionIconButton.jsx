import { motion } from "motion/react";
import { useReducedMotion } from "../motion";
import { springTap } from "../motionPresets";

export default function MotionIconButton({ className = "", children, ...props }) {
  const reduced = useReducedMotion();
  return (
    <motion.button
      type="button"
      className={className}
      whileTap={reduced ? undefined : { opacity: 0.72 }}
      transition={springTap}
      {...props}
    >
      {children}
    </motion.button>
  );
}
