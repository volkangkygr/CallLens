function CallLensLogoIcon({ boxFill, ringColor, accentColor, size }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 44 44"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className="shrink-0"
      aria-hidden="true"
    >
      <rect width="44" height="44" fill={boxFill} />
      <path
        d="M27.5 13.5C25.5 11.9 23 11 20.2 11C13.8 11 8.7 16.1 8.7 22.5C8.7 28.9 13.8 34 20.2 34C23 34 25.5 33.1 27.5 31.5"
        stroke={ringColor}
        strokeWidth="3.4"
        strokeLinecap="round"
      />
      <line x1="15.8" y1="19" x2="15.8" y2="26" stroke={ringColor} strokeWidth="2.8" strokeLinecap="round" />
      <line x1="20.8" y1="15.5" x2="20.8" y2="29.5" stroke={accentColor} strokeWidth="3" strokeLinecap="round" />
      <line x1="25.8" y1="18.5" x2="25.8" y2="26.5" stroke={ringColor} strokeWidth="2.8" strokeLinecap="round" />
      <circle cx="31" cy="13" r="2.4" fill={accentColor} />
    </svg>
  );
}

function themeColors(theme) {
  const isMono = theme.startsWith("mono");
  const isDarkSurface = theme === "dark" || theme === "mono-dark";
  const boxFill = isDarkSurface ? "#101713" : "#18211D";
  const ringColor = "#F1F3ED";
  const accentColor = isMono ? "#F1F3ED" : "#C8F560";
  // Açık yüzey: ana metin rengi (koyu/açık temaya uyum). Koyu panel: sabit açık metin.
  const wordmarkClass = isDarkSurface ? "text-[#F1F3ED]" : "text-ink";
  return { boxFill, ringColor, accentColor, wordmarkClass };
}

/**
 * @param {{ variant?: 'full' | 'icon', theme?: 'light' | 'dark' | 'mono-light' | 'mono-dark', size?: number, className?: string }} props
 */
export function CallLensLogo({ variant = "full", theme = "light", size = 36, className = "" }) {
  const { boxFill, ringColor, accentColor, wordmarkClass } = themeColors(theme);
  const labelId = variant === "full" ? "calllens-logo-label" : undefined;

  return (
    <div
      className={`inline-flex max-w-full min-w-0 select-none items-center gap-2.5 ${className}`}
      role={variant === "full" ? "img" : undefined}
      aria-labelledby={labelId}
    >
      <CallLensLogoIcon boxFill={boxFill} ringColor={ringColor} accentColor={accentColor} size={size} />
      {variant === "full" ? (
        <span
          id={labelId}
          className={`min-w-0 truncate leading-none tracking-tight ${wordmarkClass}`}
          style={{ fontSize: `${Math.round(size * 0.58)}px` }}
        >
          <span className="font-bold">Call</span>
          <span className="font-normal opacity-90">Lens</span>
        </span>
      ) : null}
    </div>
  );
}

/** Eski API ile uyum: yalnızca ikon */
export function LogoMark({ onDark = false, size = 32, className = "" }) {
  return <CallLensLogo variant="icon" theme={onDark ? "dark" : "light"} size={size} className={className} />;
}

/** Eski API: tam logo */
export function LogoWordmark({ onDark = false, height = 32, className = "" }) {
  return <CallLensLogo variant="full" theme={onDark ? "dark" : "light"} size={height} className={className} />;
}