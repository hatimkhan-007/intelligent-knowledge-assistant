import { useState } from "react";

export function Button({ variant = "primary", loading = false, className = "", children, ...props }) {
  const base =
    "inline-flex items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-sm font-semibold transition disabled:cursor-not-allowed disabled:opacity-50";
  const styles = {
    primary: "bg-white text-ink hover:bg-white/90 active:bg-white/80",
    ghost: "border border-line-strong text-white hover:bg-white/8",
    quiet: "text-mist hover:bg-white/8 hover:text-white",
    danger: "border border-bad/40 text-bad hover:bg-bad/10",
  };
  return (
    <button className={`${base} ${styles[variant]} ${className}`} disabled={loading || props.disabled} {...props}>
      {loading && <span className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" />}
      {children}
    </button>
  );
}

export function Field({ label, hint, error, type = "text", right, className = "", ...props }) {
  const [shown, setShown] = useState(false);
  const isPassword = type === "password";
  return (
    <label className={`block ${className}`}>
      <span className="mb-1.5 flex items-center justify-between text-sm font-medium">
        {label}
        {right}
      </span>
      <span className="relative block">
        <input
          type={isPassword && shown ? "text" : type}
          className={`w-full rounded-lg border bg-ink-raised px-3.5 py-2.5 text-white placeholder:text-faint transition focus:border-white focus:outline-none ${
            error ? "border-bad" : "border-line-strong"
          } ${isPassword ? "pr-16" : ""}`}
          {...props}
        />
        {isPassword && (
          <button
            type="button"
            onClick={() => setShown((s) => !s)}
            className="absolute inset-y-0 right-0 px-3.5 text-xs font-semibold text-mist hover:text-white"
            aria-label={shown ? "Hide password" : "Show password"}
          >
            {shown ? "Hide" : "Show"}
          </button>
        )}
      </span>
      {error ? <span className="mt-1.5 block text-sm text-bad">{error}</span> : hint ? <span className="mt-1.5 block text-sm text-faint">{hint}</span> : null}
    </label>
  );
}

export function Alert({ tone = "error", children }) {
  const tones = {
    error: "border-bad/40 bg-bad/10 text-bad",
    ok: "border-ok/40 bg-ok/10 text-ok",
    info: "border-line-strong bg-white/5 text-mist",
  };
  return (
    <div role={tone === "error" ? "alert" : "status"} className={`rounded-lg border px-3.5 py-2.5 text-sm ${tones[tone]}`}>
      {children}
    </div>
  );
}

export const GoogleIcon = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
    <path fill="#fff" d="M21.35 11.1H12v2.98h5.35c-.23 1.4-1.64 4.1-5.35 4.1a5.9 5.9 0 0 1 0-11.8c1.87 0 3.12.8 3.84 1.48l2.6-2.5A9.4 9.4 0 0 0 12 3.1a9.9 9.9 0 1 0 0 19.8c5.72 0 9.5-4.02 9.5-9.68 0-.65-.07-1.15-.15-1.62Z" />
  </svg>
);

export function PageSpinner() {
  return (
    <div className="grid h-full place-items-center bg-ink">
      <span className="h-6 w-6 animate-spin rounded-full border-2 border-white border-t-transparent" />
    </div>
  );
}
