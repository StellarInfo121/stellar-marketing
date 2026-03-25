"""
Agent 3 - Budget Optimizer
Monitors performance every 24 hours, shifts budget between platforms
based on lowest cost per lead, never exceeds $2,000/month total.
Sends daily report at 9am via email and SMS.
"""

import os
import json
import requests
from datetime import datetime


MONTHLY_BUDGET = 2000.00
DAILY_BUDGET_CAP = MONTHLY_BUDGET / 30  # ~$66.67/day


def get_account_spend():
    """Get total spend from Meta Ad Account for current month."""
    access_token = os.getenv("META_ACCESS_TOKEN")
    ad_account_id = os.getenv("META_AD_ACCOUNT_ID")

    now = datetime.now()
    since = now.strftime("%Y-%m-01")
    until = now.strftime("%Y-%m-%d")

    resp = requests.get(
        f"https://graph.facebook.com/v21.0/{ad_account_id}/insights",
        params={
            "fields": "spend,impressions,clicks,actions,cost_per_action_type",
            "time_range": json.dumps({"since": since, "until": until}),
            "access_token": access_token,
        },
    )

    if resp.status_code == 200:
        data = resp.json().get("data", [])
        if data:
            total_spend = float(data[0].get("spend", 0))
            leads = 0
            for action in data[0].get("actions", []):
                if action["action_type"] in ("lead", "onsite_conversion.lead_grouped"):
                    leads += int(action["value"])
            return {"spend": total_spend, "leads": leads}

    return {"spend": 0, "leads": 0}


def get_platform_performance(db):
    """Get aggregated performance per platform from campaigns."""
    rows = db.execute(
        """SELECT platform,
                  COUNT(*) as total_ads,
                  SUM(CASE WHEN status = 'active' OR status = 'winner' THEN 1 ELSE 0 END) as active_ads,
                  SUM(daily_budget) as total_daily_budget
           FROM campaigns
           WHERE status IN ('active', 'winner')
           GROUP BY platform"""
    ).fetchall()

    platforms = {}
    for r in rows:
        platforms[r["platform"]] = {
            "total_ads": r["total_ads"],
            "active_ads": r["active_ads"],
            "total_daily_budget": r["total_daily_budget"] or 0,
        }
    return platforms


def get_campaign_insights(db):
    """Fetch live metrics for all active campaigns."""
    access_token = os.getenv("META_ACCESS_TOKEN")
    campaigns = db.execute(
        "SELECT id, platform, ad_id, adset_id, headline, angle FROM campaigns WHERE status IN ('active', 'winner') AND ad_id IS NOT NULL"
    ).fetchall()

    results = []
    for c in campaigns:
        resp = requests.get(
            f"https://graph.facebook.com/v21.0/{c['ad_id']}/insights",
            params={
                "fields": "impressions,clicks,spend,actions,cost_per_action_type,ctr",
                "date_preset": "last_7d",
                "access_token": access_token,
            },
        )

        metrics = {"impressions": 0, "clicks": 0, "spend": 0, "leads": 0, "cpl": 0, "ctr": 0}
        if resp.status_code == 200:
            data = resp.json().get("data", [])
            if data:
                d = data[0]
                metrics["impressions"] = int(d.get("impressions", 0))
                metrics["clicks"] = int(d.get("clicks", 0))
                metrics["spend"] = float(d.get("spend", 0))
                metrics["ctr"] = float(d.get("ctr", 0))
                for action in d.get("actions", []):
                    if action["action_type"] in ("lead", "onsite_conversion.lead_grouped"):
                        metrics["leads"] = int(action["value"])
                for cpa in d.get("cost_per_action_type", []):
                    if cpa["action_type"] in ("lead", "onsite_conversion.lead_grouped"):
                        metrics["cpl"] = float(cpa["value"])

        results.append({**dict(c), **metrics})

    return results


def optimize_budgets(db):
    """Shift budgets to lowest CPL campaigns, ensure monthly cap."""
    from app import log_action

    account = get_account_spend()
    remaining_budget = MONTHLY_BUDGET - account["spend"]
    days_left = max(1, 30 - datetime.now().day + 1)
    max_daily = min(DAILY_BUDGET_CAP, remaining_budget / days_left)

    campaigns = get_campaign_insights(db)
    active = [c for c in campaigns if c["spend"] > 0]

    if not active:
        log_action(db, "Budget Optimizer", "No active campaigns with spend data to optimize")
        return

    # Sort by CPL (lowest first), campaigns with leads first
    with_leads = sorted([c for c in active if c["leads"] > 0], key=lambda x: x["cpl"])
    no_leads = [c for c in active if c["leads"] == 0]

    ranked = with_leads + no_leads
    total_active = len(ranked)

    if total_active == 0:
        return

    # Distribute budget: top performer gets 50%, rest split evenly
    if total_active == 1:
        allocations = {ranked[0]["adset_id"]: max_daily}
    else:
        top_budget = max_daily * 0.5
        rest_budget = max_daily * 0.5 / (total_active - 1)
        allocations = {}
        for i, c in enumerate(ranked):
            allocations[c["adset_id"]] = top_budget if i == 0 else rest_budget

    # Apply budget changes via API
    access_token = os.getenv("META_ACCESS_TOKEN")
    for adset_id, daily in allocations.items():
        budget_cents = int(daily * 100)
        requests.post(
            f"https://graph.facebook.com/v21.0/{adset_id}",
            data={"daily_budget": budget_cents, "access_token": access_token},
        )

    # Pause campaigns exceeding budget
    if remaining_budget <= 0:
        for c in active:
            requests.post(
                f"https://graph.facebook.com/v21.0/{c['ad_id']}",
                data={"status": "PAUSED", "access_token": access_token},
            )
            db.execute("UPDATE campaigns SET status = 'paused' WHERE ad_id = ?", (c["ad_id"],))
        db.commit()
        log_action(db, "Budget Optimizer", f"Monthly budget exhausted (${account['spend']:.2f}). All campaigns paused.")

    log_action(
        db,
        "Budget Optimizer",
        f"Optimized budgets. Spend: ${account['spend']:.2f}/{MONTHLY_BUDGET}. "
        f"Remaining: ${remaining_budget:.2f}. Daily cap: ${max_daily:.2f}. "
        f"Top performer: {ranked[0]['headline'] if ranked else 'N/A'}",
    )


def generate_daily_report(db):
    """Generate and send the daily performance report."""
    from app import notify_owner, log_action

    account = get_account_spend()
    campaigns = get_campaign_insights(db)
    remaining = MONTHLY_BUDGET - account["spend"]

    total_leads = db.execute("SELECT COUNT(*) as cnt FROM leads").fetchone()["cnt"]
    new_leads_today = db.execute(
        "SELECT COUNT(*) as cnt FROM leads WHERE date(created_at) = date('now')"
    ).fetchone()["cnt"]

    active_count = len([c for c in campaigns if c.get("spend", 0) > 0])
    best_campaign = None
    if campaigns:
        with_leads = [c for c in campaigns if c["leads"] > 0]
        if with_leads:
            best_campaign = min(with_leads, key=lambda x: x["cpl"])

    report = f"""STELLAR ADVANCE - Daily Marketing Report
{datetime.now().strftime('%B %d, %Y')}

BUDGET
  Monthly: ${MONTHLY_BUDGET:,.2f}
  Spent: ${account['spend']:,.2f}
  Remaining: ${remaining:,.2f}
  Utilization: {(account['spend']/MONTHLY_BUDGET*100):.1f}%

LEADS
  Total all-time: {total_leads}
  New today: {new_leads_today}
  Cost per lead: ${(account['spend']/max(account['leads'],1)):,.2f}

CAMPAIGNS
  Active: {active_count}
  Total leads from ads: {account['leads']}"""

    if best_campaign:
        report += f"""

BEST PERFORMER
  {best_campaign['headline']} ({best_campaign['platform']})
  CPL: ${best_campaign['cpl']:,.2f} | Leads: {best_campaign['leads']} | CTR: {best_campaign['ctr']:.2f}%"""

    report += "\n\n— Stellar Advance AI Marketing Agent"

    notify_owner(report)
    log_action(db, "Budget Optimizer", "Daily report sent to owner")


def run(db):
    """Main entry: optimize budgets and send report."""
    from app import log_action
    log_action(db, "Budget Optimizer", "Starting optimization cycle")
    optimize_budgets(db)
    generate_daily_report(db)
