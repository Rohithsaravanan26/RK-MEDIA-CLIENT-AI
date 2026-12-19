# RK MEDIA WORKS — Autonomous Client Acquisition Engine

Production-grade, **compliance-first, `$0/month` B2B client acquisition platform** for **RK Media Works** (*Every Frame Has a Feeling*).

- **Backend:** FastAPI, SQLAlchemy 2.0 (PostgreSQL + `pgvector` in cloud/Docker; zero-setup SQLite for instant local testing), versioned YAML compliance packs (`US`, `CA`, `UK`, `EU`, `AU`, `UAE`), AES-256-GCM credential vault, SHA-256 hash-chained audit trail, PostgreSQL transactional outbox (`SKIP LOCKED`), and tiered free-tier AI (`Gemini Free` → `Groq Free` → `OpenRouter :free` → `Ollama`).
- **Frontend:** Next.js 15, TypeScript, Tailwind CSS v4, Recharts — dark obsidian SaaS dashboard covering all **13 requested sections** plus a global kill-switch and `⌘K` command palette.
- **Portfolio Seed:** Pre-loaded with all **63 real portfolio edits across 10 genres** from `https://rk-media-works.vercel.app/global/work`, exact USD/INR packages (`$75` / `$90` / `$375` / `$690` / `$1,199/mo`), and existing clients (`Phemstar Event Productions`, `HPDJ Events`) permanently locked against cold outreach.
- **Anti-Repeat Protection:** Cross-channel `outreach_ledger` tracks Email, Instagram, WhatsApp, and LinkedIn touches at the **company level** with configurable 90-day cooldowns and CSV bulk import.

See **[SETUP_CHECKLIST.md](./SETUP_CHECKLIST.md)** for exact step-by-step instructions on every free key, account, and setup step from your side.

## Quick Verification
```powershell
# Run all 20 automated backend tests (100% mocked, zero emails sent)
cd backend
.\.venv\Scripts\python.exe -m pytest

# Build production Next.js dashboard
cd ..\frontend
npm run build
```
