# Lohanis Knowledge Assistant: frontend

React (JSX) + Vite + Tailwind CSS v4 + Firebase Authentication, connected to the Flask RAG API in the parent folder.

## Run locally
```bash
cd frontend
cp .env.example .env.local     # fill in the Firebase keys; VITE_API_URL points at Flask
npm install
npm run dev                    # http://localhost:5173
```
Start the backend in another terminal (`python wsgi.py` or gunicorn). `http://localhost:5173` is already in the backend's default `CORS_ORIGINS`.

## Firebase setup
1. Firebase console > Authentication > Sign-in method: enable **Email/Password** and **Google**.
2. Authentication > Settings > Authorized domains: add your deployed frontend domain.
3. Project settings > Your apps > Web app: copy the config values into `.env.local`.

## Screens
| Route | Purpose |
|---|---|
| `/login`, `/register`, `/forgot-password` | Firebase email/password and Google sign-in, password reset, email verification |
| `/chat` | Chat with the assistant: history per user, source chips, sources panel, copy, regenerate, feedback |
| `/admin/documents` | Upload, list, delete, re-index documents. Asks for `ADMIN_API_KEY` at runtime (kept in sessionStorage only) |
| `/profile` | Display name, email verification, password reset link, sign out |

## Notes
* Conversations are stored in the browser (localStorage) per signed-in user, because the API is stateless.
* Firebase protects the app screens. `/api/chat` itself stays public and rate limited, as defined in `API_CONTRACT.md`.
  To enforce Firebase on the API as well, verify the ID token in Flask and add `Authorization` to `allow_headers` in `app/__init__.py`.
* Never put `ADMIN_API_KEY` in a `VITE_` variable: it would ship to every visitor.
* Deploy: `npm run build` and host `dist/` (Vercel, Netlify, Firebase Hosting). Rewrite all paths to `index.html` for client-side routing.
