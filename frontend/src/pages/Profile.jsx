import { useState } from "react";
import { useNavigate } from "react-router-dom";
import AppShell from "../components/AppShell";
import { Alert, Button, Field } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { authErrorMessage } from "../lib/firebase";

export default function Profile() {
  const { user, updateName, resendVerification, refreshUser, resetPassword, logout } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const [name, setName] = useState(user.displayName || "");
  const [busy, setBusy] = useState("");
  const passwordUser = user.providerData.some((p) => p.providerId === "password");

  async function run(key, fn, okMsg) {
    setBusy(key);
    try { await fn(); if (okMsg) toast(okMsg); }
    catch (e) { toast(authErrorMessage(e), "error"); }
    setBusy("");
  }

  return (
    <AppShell title="Account" subtitle="Your profile and sign-in settings">
      <div className="space-y-10">
        <section className="space-y-5">
          <h2 className="font-display text-xl font-semibold">Profile</h2>
          <Field label="Display name" value={name} onChange={(e) => setName(e.target.value)} />
          <Field label="Email" value={user.email || ""} disabled readOnly />
          <Button loading={busy === "name"} disabled={!name.trim() || name.trim() === user.displayName} onClick={() => run("name", () => updateName(name), "Name updated.")}>
            Save changes
          </Button>
        </section>

        <section className="space-y-4">
          <h2 className="font-display text-xl font-semibold">Email verification</h2>
          {user.emailVerified ? (
            <Alert tone="ok">Your email address is verified.</Alert>
          ) : (
            <>
              <Alert tone="info">Your email address isn't verified yet. Open the link we sent to {user.email}.</Alert>
              <div className="flex gap-2">
                <Button variant="ghost" loading={busy === "verify"} onClick={() => run("verify", resendVerification, "Verification email sent.")}>Resend email</Button>
                <Button variant="quiet" loading={busy === "refresh"} onClick={() => run("refresh", refreshUser, "Status refreshed.")}>I've verified</Button>
              </div>
            </>
          )}
        </section>

        {passwordUser && (
          <section className="space-y-4">
            <h2 className="font-display text-xl font-semibold">Password</h2>
            <p className="text-mist">We'll email you a link to choose a new password.</p>
            <Button variant="ghost" loading={busy === "pw"} onClick={() => run("pw", () => resetPassword(user.email), "Reset link sent.")}>Send reset link</Button>
          </section>
        )}

        <section className="space-y-4 border-t border-line pt-8">
          <Button variant="danger" onClick={async () => { await logout(); navigate("/login"); }}>Sign out</Button>
        </section>
      </div>
    </AppShell>
  );
}
