"""
Stellar Advance Marketing Dashboard
Flask backend with all routes, API integrations, and APScheduler jobs.
"""

import os
import json
import sqlite3
import threading
from datetime import datetime, timedelta
from functools import wraps

from flask import Flask, render_template, request, jsonify, g
from dotenv import load_dotenv
from apscheduler.schedulers.background import BackgroundScheduler
from twilio.rest import Client as TwilioClient
from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "stellar-advance-secret")

DATABASE = "stellar_advance.db"

# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def get_thread_db():
    """Get a DB connection for use outside request context (scheduled jobs)."""
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    return db


def init_db():
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS campaigns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            platform TEXT NOT NULL,
            name TEXT,
            headline TEXT,
            body_copy TEXT,
            angle TEXT,
            status TEXT DEFAULT 'draft',
            campaign_id TEXT,
            adset_id TEXT,
            ad_id TEXT,
            daily_budget REAL DEFAULT 0,
            impressions INTEGER DEFAULT 0,
            clicks INTEGER DEFAULT 0,
            leads INTEGER DEFAULT 0,
            spend REAL DEFAULT 0,
            cpl REAL DEFAULT 0,
            ctr REAL DEFAULT 0,
            score REAL DEFAULT 0,
            created_at TEXT,
            updated_at TEXT
        );

        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            email TEXT,
            phone TEXT,
            business_name TEXT,
            industry TEXT,
            funding_amount TEXT,
            status TEXT DEFAULT 'New',
            source TEXT DEFAULT 'facebook',
            facebook_lead_id TEXT,
            notes TEXT,
            created_at TEXT,
            updated_at TEXT
        );

        CREATE TABLE IF NOT EXISTS social_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            text TEXT,
            topic TEXT,
            platforms TEXT,
            status TEXT DEFAULT 'draft',
            posted_at TEXT
        );

        CREATE TABLE IF NOT EXISTS action_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent TEXT,
            action TEXT,
            details TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS platform_credentials (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            platform TEXT UNIQUE,
            status TEXT DEFAULT 'pending',
            credentials TEXT,
            connected_at TEXT
        );
    """)

    # Seed platform statuses
    platforms = [
        ("facebook", "live"),
        ("instagram", "live"),
        ("google_ads", "pending"),
        ("tiktok", "pending"),
        ("linkedin", "pending"),
        ("youtube", "pending"),
    ]
    for name, status in platforms:
        existing = db.execute("SELECT id FROM platform_credentials WHERE platform = ?", (name,)).fetchone()
        if not existing:
            db.execute(
                "INSERT INTO platform_credentials (platform, status) VALUES (?, ?)",
                (name, status),
            )
    db.commit()
    db.close()


# ---------------------------------------------------------------------------
# Notifications (SMS + Email)
# ---------------------------------------------------------------------------

def send_sms(message):
    """Send SMS via Twilio."""
    try:
        client = TwilioClient(
            os.getenv("TWILIO_ACCOUNT_SID"),
            os.getenv("TWILIO_AUTH_TOKEN"),
        )
        client.messages.create(
            body=message[:1600],
            from_=os.getenv("TWILIO_PHONE_NUMBER"),
            to=os.getenv("OWNER_PHONE"),
        )
    except Exception as e:
        print(f"SMS failed: {e}")


def send_email(subject, body):
    """Send email via SendGrid."""
    try:
        sg = SendGridAPIClient(os.getenv("SENDGRID_API_KEY"))
        message = Mail(
            from_email="alerts@stellaradvance.ai",
            to_emails=os.getenv("OWNER_EMAIL"),
            subject=subject,
            plain_text_content=body,
        )
        sg.send(message)
    except Exception as e:
        print(f"Email failed: {e}")


def notify_owner(message, subject="Stellar Advance AI Alert"):
    """Send both SMS and email notification to owner."""
    threading.Thread(target=send_sms, args=(message,), daemon=True).start()
    threading.Thread(target=send_email, args=(subject, message), daemon=True).start()


def log_action(db, agent, details):
    """Log an AI agent action."""
    db.execute(
        "INSERT INTO action_log (agent, action, details) VALUES (?, ?, ?)",
        (agent, agent, details),
    )
    db.commit()


# ---------------------------------------------------------------------------
# Scheduled Jobs
# ---------------------------------------------------------------------------

def run_agent_job(agent_module_name):
    """Run an agent in a thread-safe way with its own DB connection."""
    db = get_thread_db()
    try:
        module = __import__(f"agents.{agent_module_name}", fromlist=[agent_module_name])
        module.run(db)
    except Exception as e:
        print(f"Agent {agent_module_name} error: {e}")
        try:
            log_action(db, agent_module_name, f"Error: {str(e)}")
        except Exception:
            pass
    finally:
        db.close()


def setup_scheduler():
    scheduler = BackgroundScheduler()

    # Lead Manager: every 5 minutes
    scheduler.add_job(
        lambda: run_agent_job("lead_manager"),
        "interval", minutes=5, id="lead_sync", replace_existing=True,
    )

    # Ad Reviewer: every 24 hours
    scheduler.add_job(
        lambda: run_agent_job("ad_reviewer"),
        "interval", hours=24, id="ad_review", replace_existing=True,
    )

    # Budget Optimizer + Daily Report: every day at 9:00 AM
    scheduler.add_job(
        lambda: run_agent_job("budget_optimizer"),
        "cron", hour=9, minute=0, id="budget_optimize", replace_existing=True,
    )

    # Social Media Manager: daily at 10:00 AM (optimal engagement)
    scheduler.add_job(
        lambda: run_agent_job("social_manager"),
        "cron", hour=10, minute=0, id="social_post", replace_existing=True,
    )

    scheduler.start()
    return scheduler


# ---------------------------------------------------------------------------
# Routes - Pages
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/ads")
def ads_page():
    return render_template("ads.html")


@app.route("/leads")
def leads_page():
    return render_template("leads.html")


@app.route("/scheduler")
def scheduler_page():
    return render_template("scheduler.html")


@app.route("/platforms")
def platforms_page():
    return render_template("platforms.html")


# ---------------------------------------------------------------------------
# API Routes - Dashboard Stats
# ---------------------------------------------------------------------------

@app.route("/api/stats")
def api_stats():
    db = get_db()

    total_spend = db.execute(
        "SELECT COALESCE(SUM(spend), 0) as total FROM campaigns"
    ).fetchone()["total"]
    total_leads = db.execute("SELECT COUNT(*) as cnt FROM leads").fetchone()["cnt"]
    active_campaigns = db.execute(
        "SELECT COUNT(*) as cnt FROM campaigns WHERE status IN ('active', 'winner')"
    ).fetchone()["cnt"]

    cpl = total_spend / total_leads if total_leads > 0 else 0

    best_ad = db.execute(
        "SELECT headline, platform, cpl FROM campaigns WHERE leads > 0 ORDER BY cpl ASC LIMIT 1"
    ).fetchone()

    best_platform = db.execute(
        """SELECT platform, SUM(leads) as total_leads, SUM(spend) as total_spend
           FROM campaigns WHERE leads > 0
           GROUP BY platform ORDER BY SUM(spend)/SUM(leads) ASC LIMIT 1"""
    ).fetchone()

    return jsonify({
        "total_spend": round(total_spend, 2),
        "total_leads": total_leads,
        "cost_per_lead": round(cpl, 2),
        "active_campaigns": active_campaigns,
        "monthly_budget": 2000.00,
        "budget_remaining": round(2000.00 - total_spend, 2),
        "best_ad": dict(best_ad) if best_ad else None,
        "best_platform": dict(best_platform) if best_platform else None,
    })


@app.route("/api/chart-data")
def api_chart_data():
    db = get_db()
    rows = db.execute(
        """SELECT date(created_at) as day, platform,
                  SUM(spend) as spend, SUM(leads) as leads
           FROM campaigns
           WHERE created_at IS NOT NULL
           GROUP BY date(created_at), platform
           ORDER BY day"""
    ).fetchall()

    data = {}
    for r in rows:
        day = r["day"]
        if day not in data:
            data[day] = {"date": day, "facebook_spend": 0, "facebook_leads": 0,
                         "instagram_spend": 0, "instagram_leads": 0}
        platform = r["platform"]
        data[day][f"{platform}_spend"] = r["spend"] or 0
        data[day][f"{platform}_leads"] = r["leads"] or 0

    return jsonify(list(data.values()))


# ---------------------------------------------------------------------------
# API Routes - Campaigns
# ---------------------------------------------------------------------------

@app.route("/api/campaigns")
def api_campaigns():
    db = get_db()
    campaigns = db.execute(
        "SELECT * FROM campaigns ORDER BY created_at DESC LIMIT 50"
    ).fetchall()
    return jsonify([dict(c) for c in campaigns])


@app.route("/api/campaigns/launch", methods=["POST"])
def api_launch_campaigns():
    """Manually trigger the Ad Creator agent."""
    db = get_db()
    try:
        from agents import ad_creator
        result = ad_creator.run(db)
        return jsonify({"success": True, "launched": result})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/campaigns/review", methods=["POST"])
def api_review_campaigns():
    """Manually trigger the Ad Reviewer agent."""
    db = get_db()
    try:
        from agents import ad_reviewer
        ad_reviewer.run(db)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/campaigns/<int:campaign_id>/pause", methods=["POST"])
def api_pause_campaign(campaign_id):
    db = get_db()
    campaign = db.execute("SELECT * FROM campaigns WHERE id = ?", (campaign_id,)).fetchone()
    if not campaign:
        return jsonify({"error": "Not found"}), 404

    if campaign["ad_id"]:
        import requests as req
        req.post(
            f"https://graph.facebook.com/v21.0/{campaign['ad_id']}",
            data={"status": "PAUSED", "access_token": os.getenv("META_ACCESS_TOKEN")},
        )

    db.execute("UPDATE campaigns SET status = 'paused' WHERE id = ?", (campaign_id,))
    db.commit()
    log_action(db, "Manual", f"Campaign paused: {campaign['name']}")
    return jsonify({"success": True})


# ---------------------------------------------------------------------------
# API Routes - Leads
# ---------------------------------------------------------------------------

@app.route("/api/leads")
def api_leads():
    db = get_db()
    status_filter = request.args.get("status")
    if status_filter and status_filter != "all":
        leads = db.execute(
            "SELECT * FROM leads WHERE status = ? ORDER BY created_at DESC LIMIT 100",
            (status_filter,),
        ).fetchall()
    else:
        leads = db.execute(
            "SELECT * FROM leads ORDER BY created_at DESC LIMIT 100"
        ).fetchall()
    return jsonify([dict(l) for l in leads])


@app.route("/api/leads/<int:lead_id>/status", methods=["POST"])
def api_update_lead_status(lead_id):
    db = get_db()
    data = request.get_json()
    new_status = data.get("status")
    if new_status not in ("New", "Contacted", "Qualified", "Funded"):
        return jsonify({"error": "Invalid status"}), 400

    db.execute(
        "UPDATE leads SET status = ?, updated_at = ? WHERE id = ?",
        (new_status, datetime.now().isoformat(), lead_id),
    )
    db.commit()
    log_action(db, "Manual", f"Lead {lead_id} status changed to {new_status}")
    return jsonify({"success": True})


@app.route("/api/leads/sync", methods=["POST"])
def api_sync_leads():
    db = get_db()
    try:
        from agents import lead_manager
        new_leads = lead_manager.run(db)
        return jsonify({"success": True, "new_leads": len(new_leads) if new_leads else 0})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/leads", methods=["POST"])
def api_add_lead():
    """Manually add a lead."""
    db = get_db()
    data = request.get_json()
    db.execute(
        """INSERT INTO leads (name, email, phone, business_name, industry,
                              funding_amount, status, source, created_at)
           VALUES (?, ?, ?, ?, ?, ?, 'New', 'manual', ?)""",
        (
            data.get("name", ""),
            data.get("email", ""),
            data.get("phone", ""),
            data.get("business_name", ""),
            data.get("industry", ""),
            data.get("funding_amount", ""),
            datetime.now().isoformat(),
        ),
    )
    db.commit()
    log_action(db, "Manual", f"Lead added manually: {data.get('name')}")
    return jsonify({"success": True})


# ---------------------------------------------------------------------------
# API Routes - Social Media
# ---------------------------------------------------------------------------

@app.route("/api/social/posts")
def api_social_posts():
    db = get_db()
    posts = db.execute(
        "SELECT * FROM social_posts ORDER BY posted_at DESC LIMIT 30"
    ).fetchall()
    return jsonify([dict(p) for p in posts])


@app.route("/api/social/post-now", methods=["POST"])
def api_post_now():
    db = get_db()
    try:
        from agents import social_manager
        social_manager.run(db)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/social/generate", methods=["POST"])
def api_generate_content():
    try:
        from agents.social_manager import generate_social_content
        content = generate_social_content()
        return jsonify({"success": True, "content": content})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


# ---------------------------------------------------------------------------
# API Routes - Platforms
# ---------------------------------------------------------------------------

@app.route("/api/platforms")
def api_platforms():
    db = get_db()
    platforms = db.execute("SELECT * FROM platform_credentials ORDER BY id").fetchall()
    result = []
    for p in platforms:
        result.append({
            "platform": p["platform"],
            "status": p["status"],
            "connected_at": p["connected_at"],
            "has_credentials": bool(p["credentials"]),
        })
    return jsonify(result)


@app.route("/api/platforms/connect", methods=["POST"])
def api_connect_platform():
    db = get_db()
    data = request.get_json()
    platform = data.get("platform")
    credentials = data.get("credentials", "")

    if not platform or not credentials:
        return jsonify({"error": "Platform and credentials required"}), 400

    db.execute(
        """UPDATE platform_credentials
           SET status = 'live', credentials = ?, connected_at = ?
           WHERE platform = ?""",
        (credentials, datetime.now().isoformat(), platform),
    )
    db.commit()
    log_action(db, "Platform Manager", f"{platform} connected and activated")
    return jsonify({"success": True})


# ---------------------------------------------------------------------------
# API Routes - Action Log
# ---------------------------------------------------------------------------

@app.route("/api/logs")
def api_logs():
    db = get_db()
    limit = request.args.get("limit", 50, type=int)
    logs = db.execute(
        "SELECT * FROM action_log ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    return jsonify([dict(l) for l in logs])


# ---------------------------------------------------------------------------
# API Routes - Manual Agent Triggers
# ---------------------------------------------------------------------------

@app.route("/api/agents/run", methods=["POST"])
def api_run_agent():
    data = request.get_json()
    agent_name = data.get("agent")
    valid_agents = ["ad_creator", "ad_reviewer", "budget_optimizer", "lead_manager", "social_manager"]

    if agent_name not in valid_agents:
        return jsonify({"error": "Invalid agent"}), 400

    def run_in_thread():
        run_agent_job(agent_name)

    threading.Thread(target=run_in_thread, daemon=True).start()
    return jsonify({"success": True, "message": f"{agent_name} started"})


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

# Initialize DB and scheduler on import (needed for gunicorn/Railway)
init_db()
scheduler = setup_scheduler()

if __name__ == "__main__":
    print("\n  Stellar Advance Marketing Dashboard")
    print("  ====================================")
    print("  Running at http://localhost:5000\n")
    try:
        app.run(debug=True, use_reloader=False, port=5000)
    finally:
        scheduler.shutdown()
