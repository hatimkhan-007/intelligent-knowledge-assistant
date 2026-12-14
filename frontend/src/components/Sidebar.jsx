import { Link, NavLink } from "react-router-dom";
import Logo from "./Logo";
import { ChatIcon, CloseIcon, DocIcon, LogoutIcon, PlusIcon, TrashIcon, UserIcon } from "./Icons";
import { useAuth } from "../context/AuthContext";

export default function Sidebar({ conversations = [], activeId, onSelect, onNew, onDelete, open, onClose }) {
  const { user, logout } = useAuth();
  const name = user?.displayName || user?.email?.split("@")[0] || "You";
  const nav = "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-mist transition hover:bg-white/8 hover:text-white";

  return (
    <>
      {open && <div className="fixed inset-0 z-30 bg-black/60 lg:hidden" onClick={onClose} aria-hidden="true" />}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r border-line bg-ink-deep transition-transform lg:static lg:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex items-center justify-between px-5 pb-4 pt-5">
          <Link to="/chat" className="flex items-center gap-3" aria-label="Lohanis">
            <Logo size={30} />
            <span className="font-display text-base font-semibold leading-tight">
              Knowledge
              <br />
              Assistant
            </span>
          </Link>
          <button className="rounded-lg p-2 text-mist hover:bg-white/8 lg:hidden" onClick={onClose} aria-label="Close menu">
            <CloseIcon />
          </button>
        </div>

        <div className="px-4">
          <button
            onClick={() => { onNew(); onClose?.(); }}
            className="flex w-full items-center gap-2.5 rounded-lg border border-line-strong px-3 py-2.5 text-sm font-semibold transition hover:bg-white/8"
          >
            <PlusIcon /> New conversation
          </button>
        </div>

        <nav className="mt-5 flex min-h-0 flex-1 flex-col px-4">
          <p className="px-3 pb-2 text-sm font-semibold text-faint">Recent</p>
          <ul className="-mx-1 min-h-0 flex-1 space-y-0.5 overflow-y-auto px-1">
            {conversations.length === 0 && <li className="px-3 py-2 text-sm text-faint">Your conversations will appear here.</li>}
            {conversations.map((c) => (
              <li key={c.id} className="group relative">
                <button
                  onClick={() => { onSelect(c.id); onClose?.(); }}
                  className={`w-full truncate rounded-lg px-3 py-2 pr-9 text-left text-sm transition ${
                    c.id === activeId ? "bg-ink-raised text-white" : "text-mist hover:bg-white/8 hover:text-white"
                  }`}
                  aria-current={c.id === activeId ? "true" : undefined}
                >
                  {c.title}
                </button>
                <button
                  onClick={() => onDelete(c.id)}
                  className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded-md p-1.5 text-faint opacity-0 hover:bg-white/10 hover:text-bad focus:opacity-100 group-hover:opacity-100"
                  aria-label={`Delete conversation ${c.title}`}
                >
                  <TrashIcon width={15} height={15} />
                </button>
              </li>
            ))}
          </ul>

          <div className="space-y-0.5 border-t border-line py-3">
            <NavLink to="/chat" end className={({ isActive }) => `${nav} ${isActive ? "bg-white/8 text-white" : ""}`} onClick={onClose}>
              <ChatIcon /> Knowledge chat
            </NavLink>
            <NavLink to="/admin/documents" className={({ isActive }) => `${nav} ${isActive ? "bg-white/8 text-white" : ""}`} onClick={onClose}>
              <DocIcon /> Documents
            </NavLink>
            <NavLink to="/profile" className={({ isActive }) => `${nav} ${isActive ? "bg-white/8 text-white" : ""}`} onClick={onClose}>
              <UserIcon /> Account
            </NavLink>
          </div>
        </nav>

        <div className="flex items-center gap-3 border-t border-line px-4 py-4">
          <span className="grid h-9 w-9 shrink-0 place-items-center overflow-hidden rounded-full bg-ink-high text-sm font-semibold">
            {user?.photoURL ? <img src={user.photoURL} alt="" className="h-full w-full object-cover" referrerPolicy="no-referrer" /> : name[0]?.toUpperCase()}
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold">{name}</p>
            <p className="truncate text-xs text-faint">{user?.email}</p>
          </div>
          <button onClick={logout} className="rounded-lg p-2 text-mist hover:bg-white/8 hover:text-white" aria-label="Sign out" title="Sign out">
            <LogoutIcon />
          </button>
        </div>
      </aside>
    </>
  );
}
