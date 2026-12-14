// Conversations live in localStorage, one bucket per signed-in user (the API itself is stateless).
const key = (uid) => `lohanis:conversations:${uid}`;

export function loadConversations(uid) {
  try {
    const raw = localStorage.getItem(key(uid));
    const list = raw ? JSON.parse(raw) : [];
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

export function saveConversations(uid, list) {
  try {
    // keep storage bounded: newest 40 chats
    localStorage.setItem(key(uid), JSON.stringify(list.slice(0, 40)));
  } catch { /* storage full or blocked: chat still works in memory */ }
}

export const newId = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now() + Math.random()));

export function titleFrom(text) {
  const t = text.replace(/\s+/g, " ").trim();
  return t.length > 44 ? `${t.slice(0, 44).trimEnd()}…` : t;
}
