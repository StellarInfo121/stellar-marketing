# Stellar Advance Marketing Dashboard

Fully autonomous AI marketing agency for Stellar Advance Inc — a business funding / MCA company based in Brooklyn, NY.

## Quick Start

### 1. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 2. Run the application

```bash
python app.py
```

### 3. Open in browser

```
http://localhost:5000
```

## Architecture

### Pages
- `/` — Main dashboard with live stats, charts, budget gauge, leads, campaigns, and AI action log
- `/ads` — Ad campaign generator and reviewer (AI creates 3 variations per platform)
- `/leads` — Lead manager with status tracking (New → Contacted → Qualified → Funded)
- `/scheduler` — Social media scheduler with AI-generated daily content
- `/platforms` — Platform connection manager (connect pending platforms with API credentials)

### AI Agents (run automatically on schedule)
| Agent | Schedule | Function |
|---|---|---|
| Ad Creator | On demand | Generates 3 ad variations per platform, launches via Meta API |
| Ad Reviewer | Every 24 hours | Scores ads 1-10, picks winners, pauses losers |
| Budget Optimizer | Daily at 9:00 AM | Shifts budget to lowest CPL, sends daily report |
| Lead Manager | Every 5 minutes | Syncs Facebook leads, sends instant SMS/email alerts |
| Social Manager | Daily at 10:00 AM | AI-generates and posts daily content to Facebook/Instagram |

### Integrations
- **Meta (Facebook/Instagram)** — Ad creation, lead forms, social posting
- **Twilio** — SMS notifications to owner
- **SendGrid** — Email notifications to owner
- **Anthropic Claude** — AI content generation for ads and social posts
- **Google Ads, TikTok, LinkedIn, YouTube** — Placeholder ready, activate by adding credentials

### Tech Stack
- **Backend:** Python Flask + APScheduler
- **Frontend:** HTML/CSS/JS (vanilla, no framework)
- **Database:** SQLite
- **AI:** Anthropic Claude API

## Environment Variables

All credentials are stored in `.env`. The app loads them automatically via `python-dotenv`.

## Monthly Budget

Hard-capped at $2,000/month across all platforms. The Budget Optimizer agent enforces this limit automatically.
