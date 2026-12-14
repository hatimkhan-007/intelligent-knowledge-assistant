// Lohanis mark only (no wordmark), traced from the supplied logo. Inherits colour via currentColor.
const PIECES = [
  { d: "M71.8 88.4 L69.2 87.8 L45.0 73.2 L45.1 16.1 L46.9 14.2 L52.4 11.1 L61.0 7.1 L65.9 8.2 L66.9 9.6 L66.7 15.6 L64.3 30.9 L64.4 58.6 L66.1 60.8 L91.8 75.4 L90.8 76.7Z", dx: "0px", dy: "-14px" },
  { d: "M93.1 110.7 L89.6 109.7 L76.5 101.7 L76.2 100.5 L77.4 99.2 L104.4 83.7 L105.6 81.9 L105.8 52.6 L104.8 50.2 L103.6 49.2 L77.2 34.5 L81.2 21.6 L82.2 19.1 L83.5 18.2 L119.1 38.1 L122.8 43.1 L123.4 47.1 L123.4 87.0 L121.8 92.4 L117.8 96.6Z", dx: "14px", dy: "6px" },
  { d: "M64.5 128.1 L60.4 126.7 L8.0 95.4 L7.8 37.4 L8.4 36.2 L24.2 27.1 L25.6 27.9 L25.9 84.5 L27.2 85.9 L75.8 115.2 L75.9 120.9Z", dx: "-14px", dy: "8px" },
];

export default function Logo({ size = 32, mode = "static", className = "", title = "Lohanis" }) {
  // mode: "static" | "assemble" (plays once on mount) | "thinking" (loops)
  const cls = mode === "assemble" ? "assemble" : mode === "thinking" ? "thinking" : "";
  return (
    <svg
      viewBox="0 0 130 135"
      width={size}
      height={size * (135 / 130)}
      className={`${cls} ${className}`}
      role="img"
      aria-label={title}
      fill="currentColor"
    >
      {PIECES.map((p, i) => (
        <path key={i} className="piece" d={p.d} style={{ "--dx": p.dx, "--dy": p.dy }} />
      ))}
    </svg>
  );
}
