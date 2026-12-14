import { Link } from "react-router-dom";
import Logo from "../components/Logo";

export default function NotFound() {
  return (
    <div className="grid h-full place-items-center px-6 text-center">
      <div>
        <Logo size={64} className="mx-auto text-white/30" />
        <h1 className="mt-6 font-display text-5xl font-semibold">Page not found</h1>
        <p className="mt-3 text-mist">The page you're looking for doesn't exist or was moved.</p>
        <Link to="/chat" className="mt-8 inline-block rounded-lg bg-white px-5 py-2.5 text-sm font-semibold text-ink hover:bg-white/90">
          Go to chat
        </Link>
      </div>
    </div>
  );
}
