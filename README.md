# Promise Keeper

Track promises you make and promises made to you, see how reliable everyone is, and share it with friends
(chat, photo/file and one-time location sharing, feed, 24-hour stories, accepted-and-confirmed shared promises,
one-way follows, and private accountability groups).

**Stack:** Python 3.12 + FastAPI + SQLAlchemy + **PostgreSQL** with Alembic migrations (SQLite also works for quick local tests) / vanilla-JS web app built with Vite.
In production one Docker container serves both the API and the web app.

## Project structure

```
promise-keeper/
├── backend/
│   ├── app/
│   │   ├── main.py          # app, CORS, routers, serves the built web app
│   │   ├── config.py        # settings from environment variables
│   │   ├── db.py            # engine + session (PostgreSQL, or SQLite for quick tests)
│   │   ├── migrate.py       # creates the database if missing + applies migrations on start
│   │   ├── manage.py        # commands: create-db, migrate, revision, downgrade, current
│   │   ├── models.py        # users, promises, groups, proof attachments, push subscriptions, ...
│   │   ├── schemas.py       # request/response validation (pydantic)
│   │   ├── security.py      # password hashing (PBKDF2), JWT, recovery keys
│   │   ├── deps.py          # current-user dependency, friendship/block helpers
│   │   ├── stats.py         # reliability statistics, recurring-promise dates
│   │   ├── ws.py            # WebSocket hub for live chat
│   │   └── routers/         # auth, promises, friends, chat, posts, shared, feature integrations
│   ├── migrations/          # Alembic: env.py + versions/0001_initial_schema.py (your table history)
│   ├── alembic.ini
│   ├── tests/               # pytest (+ checks that models and migrations match): auth, privacy, friends, chat (WebSocket), feed, shared, block
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/
│   ├── index.html
│   ├── public/              # manifest.json, sw.js, icons (installable app)
│   ├── src/
│   │   ├── main.js          # app shell, tabs, live-update bus
│   │   ├── api.js           # fetch wrapper + auto-reconnecting WebSocket
│   │   ├── ui.js            # helpers (escape, dates, toast, tap-to-confirm)
│   │   ├── styles.css
│   │   └── pages/           # auth, promises, insights, feed, chats, groups, admin, shared, friends, me
│   ├── package.json
│   └── vite.config.js       # dev proxy to the backend
├── Dockerfile               # builds web app + runs API
├── docker-compose.yml       # local PostgreSQL + app in one command
├── render.yaml              # one-click Render blueprint
├── .github/workflows/ci.yml # tests + build on every push
└── .env.example
```

## Database (PostgreSQL): created and updated automatically

On every start the server (1) creates the PostgreSQL database if it does not exist, then (2) applies any pending
migrations, so tables are created on first run and updated on every deploy. Nothing to run by hand.

**Easiest local setup (Docker):** `docker compose up --build`, then open http://localhost:8000.

**Without Docker:** install PostgreSQL, then set the connection string (the database name does not have to exist yet):
```bash
export DATABASE_URL=postgresql://postgres:yourpassword@localhost:5432/promise_keeper   # Windows: set DATABASE_URL=...
```

**Changing the database later (add a column, a table, ...):**
1. Edit `backend/app/models.py`.
2. Run `python -m app.manage revision "describe the change"` (from `backend/`). This writes a new file in `migrations/versions/`.
3. Read the generated file, then commit it with your code change.
4. Start or deploy the app. The migration is applied automatically and existing data is kept.

If you forget step 2, `pytest` fails with "models do not match migrations", so it cannot slip into production.

Other commands: `python -m app.manage create-db | migrate | downgrade | current`. Set `AUTO_MIGRATE=0` to turn the
automatic step off and run `migrate` yourself.

## Run it locally

```bash
# 1. backend (http://localhost:8000, API docs at /docs)
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql://postgres:yourpassword@localhost:5432/promise_keeper
pytest -q                                              # optional: tests use a throwaway SQLite file by default
uvicorn app.main:app --reload

# 2. web app with hot reload (http://localhost:5173), in a second terminal
cd frontend
npm install
npm run dev
```

To run the tests against PostgreSQL too: `TEST_DATABASE_URL=postgresql://.../pk_tests pytest -q` (use a fresh database each time).

## Responsive UI smoke test

The web app uses a desktop sidebar and a mobile bottom navigation, plus a coral/navy palette with dark-mode support. The browser smoke test covers registration, authentication controls, creating a promise, the reset-email error path without SMTP, and navigation at 320, 390, 768, 1024 and 1440 CSS pixels.

Use a **throwaway local database** for this test. Build the frontend with `npm ci && npm run build`, then run the backend locally on port 4177 with `DATABASE_URL=sqlite:///./pk_smoke.db`. With Python Playwright and Chromium installed, run `python frontend/test/responsive_smoke.py` from the repo root. Set `PK_CHROMIUM_PATH` to your Chromium executable when using a custom browser. The script refuses non-local URLs.

The social regression also exercises actual friend requests, populated stories/feed, likes, private and shared promises, two-way chat, file attachments, and groups. Run the backend against another throwaway local database on port 4277, then run `python frontend/test/social_workflow_smoke.py` with Playwright installed (and `PK_CHROMIUM_PATH` if needed). It creates only synthetic accounts and data.

## Deploy for free

You need a **Postgres database that does not expire** and **a host for the container**.

1. **Database:** create a free Postgres project at neon.tech or supabase.com and copy its connection string
   (`postgresql://...`). Check each provider's current free-tier limits before relying on them.
   Do not use SQLite on a free host: its disk is wiped on every restart. The database already exists there, so the app only creates the tables.
   Neon tip: use the **direct** (non-pooled) connection string. Migrations take a lock that pooled connections can break; with a pooled string set `AUTO_MIGRATE=0` and run `python -m app.manage migrate` once per deploy.
2. **Host:** push this folder to GitHub, then on render.com choose *New > Blueprint*, select the repo, and set
   `DATABASE_URL` when asked. `SECRET_KEY` is generated for you. Any Docker host works the same way (Fly.io, Railway, Cloud Run).
3. Open the URL Render gives you. On phones use the browser menu > *Install app* / *Add to Home screen*.

Free-tier reality (as of Oct 2026): Render's free web service sleeps after 15 minutes without traffic and takes
about a minute to wake, so the first request after a quiet spell is slow (the app shows a "waking the server" message).
Render's own free Postgres expires after 30 days, which is why the database lives elsewhere.
No always-on free host exists without trade-offs; a $7/month always-on instance removes the sleep.

### Separate hosting for the web app (optional)
Build with `VITE_API_URL=https://your-api.onrender.com npm run build`, host `frontend/dist` anywhere static
(GitHub Pages, Cloudflare Pages), and set `CORS_ORIGINS=https://your-site` on the API.

## Security notes
- Passwords and recovery keys: PBKDF2-SHA256 (600k iterations), per-user salt. Tokens: signed JWT valid 30 days (`TOKEN_HOURS`); changing a password or rotating a recovery key revokes all previously issued tokens.
- Login and password-reset attempts are throttled per email; password and recovery-key changes are throttled per account (in memory, resets on restart).
- Every query is scoped to the signed-in user; friends-only content is checked on the server (see tests).
- The app refuses to start in `ENV=production` without a custom `SECRET_KEY`.
- The recovery key shown once at sign-up remains available. Email reset links are single-use and expire; configure SMTP and `FRONTEND_URL` before requesting email delivery.
- Proof attachments are private to their owner and limited to 5 MB (JPEG, PNG, WebP, or PDF); files are stored in the database, not a public URL.
- Chat photos and files are available only to the conversation's two current friends, limited to 10 MB, and accepted only when the detected file type matches JPEG, PNG, GIF, WebP, PDF, or plain text. They are stored in the database and deleted when the friendship ends.
- Location is shared only after the user chooses the one-time location action; the app makes one geolocation request and does not track location in the background. Shared coordinates are visible only to the conversation's participants.
- Profiles support a 280-character bio and a validated JPEG, PNG, GIF, or WebP picture up to 5 MB. Follows are separate from mutual friendships; signed-in users can view follower/following lists unless blocked by either account.
- The recovery key is shown only at signup, password recovery, or explicit rotation; the server stores only its hash, so an existing key cannot be viewed again. Password and recovery-key changes require the current password and invalidate existing tokens.
- Accountability group promises are visible only to accepted group members; membership changes and invites are checked against friendships on the server.
- Moderation access is granted only to addresses in `ADMIN_EMAILS`. Removing a reported user suspends the account rather than deleting its records.

## Known limits / next steps
- The WebSocket hub is in memory: one server process only (fine for free tiers). Use Redis pub/sub to scale out.
- PWA push requires a browser that supports Push, user permission, and your own VAPID public/private keys. When configured, this single-process server checks due reminders every 15 minutes; without VAPID configuration, reminders are limited to local browser notifications.
- Voice/video uses WebRTC media with the existing authenticated WebSocket for friendship-checked signaling. A public STUN server is the default and supports calls when network conditions permit. Configure a TURN service (`TURN_URLS`, `TURN_USERNAME`, `TURN_CREDENTIAL`) for restrictive NATs; TURN is not bundled. Incomplete TURN settings fall back to STUN-only and display a warning.
- Email reset delivery requires your SMTP provider (`SMTP_HOST`, `SMTP_FROM`, optionally `SMTP_USER`/`SMTP_PASSWORD`) and `FRONTEND_URL`; no provider or credentials are bundled.
- Proof files are stored in PostgreSQL, so plan database capacity and backups; no external object-storage service is configured.
- Migrations that rename or drop columns need a careful look: review every generated file before committing it (Alembic cannot always tell a rename from a drop + add).
- Back up the database yourself (Neon/Supabase dashboards or `pg_dump`); free tiers may not include backups.
