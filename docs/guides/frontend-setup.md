# Frontend setup

This project uses a Vite + React SPA because the frontend is an internal tool that mainly needs fast iteration, authenticated app flows, and a clean connection to the FastAPI backend. We do not need the extra server-rendering, SEO, or full-stack routing features that Next.js is optimized for.

## Init (from empty `frontend/`)

```bash
cd frontend
pnpm create vite . --template react-ts
pnpm install
pnpm add react-router-dom @supabase/supabase-js
pnpm add -D tailwindcss @tailwindcss/vite
pnpm dlx shadcn@latest init
```

## Run

```bash
cd frontend
cp .env.example .env
pnpm install
pnpm dev
```

Unauthenticated visitors to `/` are sent to `/signup`. Log in at `/login`. After
authentication, `/` calls the backend's `GET /me` endpoint with the Supabase
access token and displays the verified user ID and email. If Supabase email
confirmation is enabled, confirm the address before logging in.

## Check

```bash
pnpm tsc --noEmit
pnpm lint
```
