import Logo from "../components/Logo";

export default function ConfigMissing() {
  return (
    <div className="grid h-full place-items-center px-6">
      <div className="max-w-xl">
        <Logo size={48} />
        <h1 className="mt-6 font-display text-3xl font-semibold">Firebase isn't configured</h1>
        <p className="mt-3 text-mist">Sign-in needs your Firebase web app keys. Copy <code className="rounded bg-ink-raised px-1.5 py-0.5 text-white">.env.example</code> to <code className="rounded bg-ink-raised px-1.5 py-0.5 text-white">.env.local</code>, fill in the <code className="rounded bg-ink-raised px-1.5 py-0.5 text-white">VITE_FIREBASE_*</code> values, then restart <code className="rounded bg-ink-raised px-1.5 py-0.5 text-white">npm run dev</code>.</p>
      </div>
    </div>
  );
}
