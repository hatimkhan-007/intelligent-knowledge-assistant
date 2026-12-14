import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import AuthShell from "../components/AuthShell";
import { Alert, Button, Field, GoogleIcon } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { authErrorMessage } from "../lib/firebase";

function strength(pw) {
  let s = 0;
  if (pw.length >= 8) s++;
  if (pw.length >= 12) s++;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) s++;
  if (/\d/.test(pw) && /[^A-Za-z0-9]/.test(pw)) s++;
  return s; // 0-4
}
const LABELS = ["Too short", "Weak", "Fair", "Good", "Strong"];

export default function Register() {
  const { register, loginWithGoogle } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: "", email: "", password: "", confirm: "" });
  const [agree, setAgree] = useState(false);
  const [errors, setErrors] = useState({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const score = useMemo(() => strength(form.password), [form.password]);

  function validate() {
    const e = {};
    if (!form.name.trim()) e.name = "Enter your name.";
    if (!/^\S+@\S+\.\S+$/.test(form.email.trim())) e.email = "Enter a valid email address.";
    if (form.password.length < 8) e.password = "Use at least 8 characters.";
    if (form.confirm !== form.password) e.confirm = "Passwords do not match.";
    if (!agree) e.agree = "Accept the terms to continue.";
    setErrors(e);
    return Object.keys(e).length === 0;
  }

  async function run(fn) {
    setError("");
    setBusy(true);
    try {
      await fn();
      navigate("/chat", { replace: true });
    } catch (e) {
      setError(authErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const submit = (e) => {
    e.preventDefault();
    if (validate()) run(() => register(form));
  };

  return (
    <AuthShell
      title="Create your account"
      subtitle="It takes under a minute. We'll email you a link to verify your address."
      footer={
        <>
          Already registered?{" "}
          <Link to="/login" className="font-semibold text-white underline underline-offset-4">
            Sign in
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-5" noValidate>
        {error && <Alert>{error}</Alert>}
        <Field label="Full name" autoComplete="name" value={form.name} onChange={set("name")} error={errors.name} />
        <Field label="Email" type="email" autoComplete="email" placeholder="you@example.com" value={form.email} onChange={set("email")} error={errors.email} />
        <div>
          <Field label="Password" type="password" autoComplete="new-password" value={form.password} onChange={set("password")} error={errors.password} />
          {form.password && (
            <div className="mt-2 flex items-center gap-3" aria-live="polite">
              <div className="flex flex-1 gap-1">
                {[1, 2, 3, 4].map((i) => (
                  <span key={i} className={`h-1 flex-1 rounded-full ${i <= score ? "bg-white" : "bg-line-strong"}`} />
                ))}
              </div>
              <span className="w-16 text-right text-xs text-mist">{LABELS[score]}</span>
            </div>
          )}
        </div>
        <Field label="Confirm password" type="password" autoComplete="new-password" value={form.confirm} onChange={set("confirm")} error={errors.confirm} />
        <div>
          <label className="flex items-start gap-2.5 text-sm text-mist">
            <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} className="mt-1 h-4 w-4 accent-white" />
            I understand answers are AI-generated and should be checked against the cited documents.
          </label>
          {errors.agree && <p className="mt-1.5 text-sm text-bad">{errors.agree}</p>}
        </div>
        <Button type="submit" loading={busy} className="w-full">
          Create account
        </Button>
        <div className="flex items-center gap-3 text-xs text-faint">
          <span className="h-px flex-1 bg-line" /> or <span className="h-px flex-1 bg-line" />
        </div>
        <Button type="button" variant="ghost" disabled={busy} onClick={() => run(loginWithGoogle)} className="w-full">
          <GoogleIcon /> Sign up with Google
        </Button>
      </form>
    </AuthShell>
  );
}
