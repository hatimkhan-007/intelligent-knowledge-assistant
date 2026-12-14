import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import AuthShell from "../components/AuthShell";
import { Alert, Button, Field, GoogleIcon } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { authErrorMessage } from "../lib/firebase";

export default function Login() {
  const { login, loginWithGoogle } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const dest = location.state?.from?.pathname || "/chat";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(fn) {
    setError("");
    setBusy(true);
    try {
      await fn();
      navigate(dest, { replace: true });
    } catch (e) {
      setError(authErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const submit = (e) => {
    e.preventDefault();
    if (!email.trim() || !password) return setError("Enter your email and password.");
    run(() => login(email, password, remember));
  };

  return (
    <AuthShell
      title="Welcome back"
      subtitle="Sign in to continue your conversations."
      footer={
        <>
          New here?{" "}
          <Link to="/register" className="font-semibold text-white underline underline-offset-4">
            Create an account
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-5" noValidate>
        {error && <Alert>{error}</Alert>}
        <Field label="Email" type="email" autoComplete="email" placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} />
        <Field
          label="Password"
          type="password"
          autoComplete="current-password"
          placeholder="Your password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          right={
            <Link to="/forgot-password" className="text-xs font-semibold text-mist hover:text-white">
              Forgot password?
            </Link>
          }
        />
        <label className="flex items-center gap-2.5 text-sm text-mist">
          <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} className="h-4 w-4 accent-white" />
          Keep me signed in on this device
        </label>
        <Button type="submit" loading={busy} className="w-full">
          Sign in
        </Button>
        <div className="flex items-center gap-3 text-xs text-faint">
          <span className="h-px flex-1 bg-line" /> or <span className="h-px flex-1 bg-line" />
        </div>
        <Button type="button" variant="ghost" disabled={busy} onClick={() => run(loginWithGoogle)} className="w-full">
          <GoogleIcon /> Continue with Google
        </Button>
      </form>
    </AuthShell>
  );
}
