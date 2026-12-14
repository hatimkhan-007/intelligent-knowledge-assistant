import { useState } from "react";
import Sidebar from "./Sidebar";
import { MenuIcon } from "./Icons";
import { loadConversations } from "../lib/store";
import { useAuth } from "../context/AuthContext";
import { useNavigate } from "react-router-dom";

// Layout for non-chat pages (documents, account): same sidebar, scrolling content area.
export default function AppShell({ title, subtitle, children }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const conversations = loadConversations(user.uid);
  return (
    <div className="flex h-dvh overflow-hidden">
      <Sidebar conversations={conversations} onSelect={() => navigate("/chat")} onNew={() => navigate("/chat")} onDelete={() => {}} open={open} onClose={() => setOpen(false)} />
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-line px-4 py-3.5 sm:px-6">
          <button className="rounded-lg p-2 text-mist hover:bg-white/8 lg:hidden" onClick={() => setOpen(true)} aria-label="Open menu">
            <MenuIcon />
          </button>
          <div className="min-w-0">
            <h1 className="font-display text-lg font-semibold">{title}</h1>
            {subtitle && <p className="hidden truncate text-sm text-faint sm:block">{subtitle}</p>}
          </div>
        </header>
        <main className="flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6">{children}</div>
        </main>
      </div>
    </div>
  );
}
