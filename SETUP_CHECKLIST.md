# RK MEDIA WORKS — Step-by-Step Setup Checklist (100% `$0/mo` Stack)

Everything works **locally right now in `MOCK` mode** with zero keys or paid subscriptions. Follow these steps **only when you're ready to go live in `SHADOW` → `LIVE` mode**.

---

## Step 1 — Run Locally Today (Zero Keys Needed!)

1. Copy `.env.example` → `.env` (leave optional API keys blank for now — `EXECUTION_MODE=MOCK`).
2. **Start Backend API:**
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
   ```
3. **Start Dashboard UI (new terminal):**
   ```powershell
   cd frontend
   npm run dev
   ```
4. Open **`http://localhost:3000`** and sign in with the default local account:
   - Email: `owner@rkmediaworks.local`
   - Password: `ChangeMeNow!2026` *(change immediately in `.env` before deploying!)*

You will immediately see:
- All **63 real edits across 10 genres** from `rk-media-works.vercel.app/global/work` indexed in the Portfolio Store.
- **`Phemstar Event Productions`** and **`HPDJ Events`** permanently locked as `EXISTING_CLIENT`.
- **7 demo international event agencies** researched, scored, drafted, and queued in **IG/WhatsApp Co-Pilot**.

---

## Step 2 — Exact Things You Must Provide From Your Side (All `$0/mo`, No Credit Card!)

### A. Security & Business Details (Required before `SHADOW`/`LIVE`)
| `.env` Variable | Where To Get It |
|---|---|
| `OWNER_EMAIL` & `OWNER_PASSWORD` | Your own admin login email + a strong password |
| `SECRET_KEY`, `TOKEN_ENCRYPTION_KEY`, `SUPPRESSION_SALT`, `INTERNAL_TICK_SECRET` | Generate 4 random strings in PowerShell: `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `PHYSICAL_POSTAL_ADDRESS` | Your real business mailing address (legally required in cold-email footers under CAN-SPAM) |

### B. Free AI Keys (`$0/mo`, Zero Card)
1. **Gemini API Key (Primary)**
   - Go to **Google AI Studio** → https://aistudio.google.com/apikey
   - Click **Create API Key** (free tier, no credit card)
   - Paste into `.env` → `GEMINI_API_KEY=...`
2. **Groq API Key (Free Failover Backup — Recommended)**
   - Go to **Groq Console** → https://console.groq.com/keys
   - Paste into `.env` → `GROQ_API_KEY=...`
3. *(Optional)* **OpenRouter `:free` Key** → https://openrouter.ai/keys (`OPENROUTER_API_KEY=...`)

> *Privacy note:* Free LLM tiers may use prompts to improve models. The engine only sends public business websites and draft outreach copy — never paste private contracts or passwords.

### C. Free YouTube Data API Key (No Billing Card!)
1. Go to **Google Cloud Console** → https://console.cloud.google.com/
2. Create a new project (`rk-media-engine`).
3. **APIs & Services → Library** → Enable **YouTube Data API v3** (`10,000` units/day free; our engine uses only `3 units` per channel audit!).
4. **Credentials → Create Credentials → API Key** → Paste into `YOUTUBE_API_KEY=...`
5. *(Keep `ENABLE_GOOGLE_PLACES=false` so Google never asks for a billing card; OpenStreetMap Overpass works for free!)*

### D. Gmail API OAuth (For Sending Cold Emails Safely)
1. Inside the same **Google Cloud Console** project, enable **Gmail API**.
2. Configure **OAuth Consent Screen** → External (or Internal if Workspace) → add your sending Gmail address as a **Test User**.
3. Create **OAuth 2.0 Client ID** (Web application):
   - Authorized redirect URI: `http://localhost:8000/api/v1/integrations/gmail/oauth/callback` *(and add your deployed Render URL later)*
4. Paste into `.env`:
   - `GOOGLE_OAUTH_CLIENT_ID=...`
   - `GOOGLE_OAUTH_CLIENT_SECRET=...`
5. **Pro Tip:** Use a **dedicated Gmail account** (or secondary Google Workspace inbox) starting at **5–15 emails/day** and ramping slowly to **25–30/day**.

### E. Free Telegram Bot (Instant Mobile Push Alerts on Hot Replies!)
1. Open Telegram and message **`@BotFather`** → send `/newbot` → copy the **Bot Token** → `TELEGRAM_BOT_TOKEN=...`.
2. Message your new bot once (`hi`).
3. Open `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in a browser → copy `"chat":{"id": ...}` → `TELEGRAM_OWNER_CHAT_ID=...`.
4. Click **"Test Telegram Push Alert"** inside **Dashboard → Integrations**!

### F. Free Cal.com Booking Link & Webhook (Auto-Stops Follow-Ups on Booking)
1. Sign up free at **Cal.com** → create a `15-min Discovery Call` event.
2. Put the booking link into `CALCOM_BOOKING_URL=...` (and add it to your live portfolio site!).
3. In **Cal.com → Settings → Developer → Webhooks**, add `https://<YOUR_API_URL>/webhooks/calendar` for `BOOKING_CREATED`, copy the signing secret → `CALCOM_WEBHOOK_SECRET=...`.

### G. Past Clients & Already-Reached Contacts List (CSV!)
Before sending a single real message, prepare a simple CSV containing everyone you **already** messaged on Instagram, WhatsApp, or Email so they are permanently locked:
```csv
company_name,domain,instagram,channel,status,notes
Example Past Agency,exampleagency.com,exampleagency,INSTAGRAM_ASSISTED,ALREADY_REACHED,DMd in Nov
Another VIP Client,vipclient.com,vipclient,MANUAL_IMPORT,EXISTING_CLIENT,Active client
```
Upload it in **Dashboard → Lead Database → Import Already-Reached CSV**. *(Phemstar Event Productions & HPDJ Events are already pre-seeded and blocked!)*

### H. *(Optional)* Official Meta Instagram Reactive API (`$0/mo` — Inbound / 24h Window Only)
- Only needed if you want inbound IG DMs & Comment-to-DM triggers inside the dashboard inbox.
- Create an app at https://developers.facebook.com → configure **Messenger / Instagram API** → paste `META_APP_SECRET`, `META_VERIFY_TOKEN`, `META_PAGE_ACCESS_TOKEN`.
- **Never** use unofficial DM bots — cold IG/WhatsApp outreach stays in the safe **1-click Assisted Queue**.

---

## Step 3 — Free 24/7 Cloud Hosting (`$0/mo`, Zero Paid Worker!)

1. **Database:** Create a free project on **Neon** (https://neon.tech) — copy the Postgres connection string into `DATABASE_URL` (replace `postgresql://` with `postgresql+psycopg://`). `pgvector` and `pg_trgm` enable automatically on startup!
2. **Backend API:** Push this repo to GitHub → connect **Render Free** (https://render.com) using `render.yaml` → fill in your env vars.
3. **Frontend Dashboard:** Connect **Cloudflare Pages** (https://pages.cloudflare.com) or **Vercel Hobby** pointing to `frontend/`, set env var `NEXT_PUBLIC_API_URL=https://<your-render-api>/api/v1`.
4. **Free Scheduler (Replaces Paid Celery Worker!):**
   - Sign up free at **cron-job.org** → create a job hitting `POST https://<your-render-api>/internal/tick` every **10 minutes** with header `X-Tick-Signature: sha256=<HMAC_OF_EMPTY_JSON_WITH_INTERNAL_TICK_SECRET>`.
   - Compute that static header for `{}` once in PowerShell:
     ```powershell
     python -c "import hmac, hashlib; print('sha256=' + hmac.new(b'YOUR_INTERNAL_TICK_SECRET', b'{}', hashlib.sha256).hexdigest())"
     ```
   - This both drains your `outbox_events` queue **and** keeps Render Free awake!

---

## Step 4 — Safe Go-Live Protocol

1. Switch `EXECUTION_MODE` to **`SHADOW`** in **Business Settings**.
2. Run real discovery (`osm`), review real cited dossiers & drafts, fix the 4 minor items on `rk-media-works.vercel.app/global` (align `$375` vs `$380` 5-Pack calculator, add Phemstar proof block, add booking link/email, fix `Wedding Decoration 02` genre).
3. Approve your first **20–30 drafts manually** before switching to **`LIVE`** at `15–25` emails/day.
