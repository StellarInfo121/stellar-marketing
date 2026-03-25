"""
Agent 2 - Ad Reviewer
Reviews ad variations after 24 hours of data, scores them,
picks winners, pauses losers, and shifts budget.
"""

import os
import json
import requests
import anthropic
from datetime import datetime, timedelta


def fetch_ad_insights(ad_id):
    """Fetch performance metrics for an ad from Meta."""
    access_token = os.getenv("META_ACCESS_TOKEN")
    url = f"https://graph.facebook.com/v21.0/{ad_id}/insights"

    resp = requests.get(url, params={
        "fields": "impressions,clicks,spend,actions,cost_per_action_type,ctr,cpc",
        "date_preset": "last_7d",
        "access_token": access_token,
    })

    if resp.status_code == 200:
        data = resp.json().get("data", [])
        if data:
            insights = data[0]
            leads = 0
            cost_per_lead = 0
            for action in insights.get("actions", []):
                if action["action_type"] in ("lead", "onsite_conversion.lead_grouped"):
                    leads = int(action["value"])
            for cpa in insights.get("cost_per_action_type", []):
                if cpa["action_type"] in ("lead", "onsite_conversion.lead_grouped"):
                    cost_per_lead = float(cpa["value"])

            return {
                "impressions": int(insights.get("impressions", 0)),
                "clicks": int(insights.get("clicks", 0)),
                "spend": float(insights.get("spend", 0)),
                "ctr": float(insights.get("ctr", 0)),
                "cpc": float(insights.get("cpc", 0)),
                "leads": leads,
                "cost_per_lead": cost_per_lead,
            }

    return {"impressions": 0, "clicks": 0, "spend": 0, "ctr": 0, "cpc": 0, "leads": 0, "cost_per_lead": 0}


def pause_ad(ad_id):
    """Pause an ad on Meta."""
    access_token = os.getenv("META_ACCESS_TOKEN")
    resp = requests.post(
        f"https://graph.facebook.com/v21.0/{ad_id}",
        data={"status": "PAUSED", "access_token": access_token},
    )
    return resp.status_code == 200


def increase_budget(adset_id, new_daily_budget_cents):
    """Increase daily budget for an ad set."""
    access_token = os.getenv("META_ACCESS_TOKEN")
    resp = requests.post(
        f"https://graph.facebook.com/v21.0/{adset_id}",
        data={"daily_budget": new_daily_budget_cents, "access_token": access_token},
    )
    return resp.status_code == 200


def ai_review_ads(ads_with_metrics):
    """Use Claude to review and score ad variations."""
    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

    ads_summary = json.dumps(ads_with_metrics, indent=2)

    prompt = f"""You are an expert performance marketer reviewing ad variations for Stellar Advance Inc (business funding / MCA company).

Here are the ad variations with their performance data:
{ads_summary}

For EACH ad variation, score 1-10 on:
1. clarity - Is the message clear?
2. urgency - Does it create urgency?
3. relevance - Is it relevant to business owners needing capital?
4. cta_strength - Is the call to action compelling?
5. cost_efficiency - Based on cost per lead and spend data

Then pick the WINNER (best overall performer) and explain why.

Return ONLY valid JSON:
{{
  "reviews": [
    {{
      "ad_id": "...",
      "headline": "...",
      "scores": {{"clarity": N, "urgency": N, "relevance": N, "cta_strength": N, "cost_efficiency": N}},
      "total_score": N,
      "reasoning": "..."
    }}
  ],
  "winner_ad_id": "...",
  "winner_reasoning": "..."
}}"""

    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}],
    )

    text = message.content[0].text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()

    return json.loads(text)


def run(db):
    """Review active campaigns, score them, pick winners, pause losers."""
    from app import notify_owner, log_action

    log_action(db, "Ad Reviewer", "Starting ad review cycle")

    # Get active campaigns older than 24 hours
    cutoff = (datetime.now() - timedelta(hours=24)).isoformat()
    campaigns = db.execute(
        """SELECT id, platform, headline, body_copy, angle, ad_id, adset_id, campaign_id
           FROM campaigns
           WHERE status = 'active' AND ad_id IS NOT NULL AND created_at < ?""",
        (cutoff,),
    ).fetchall()

    if not campaigns:
        log_action(db, "Ad Reviewer", "No campaigns ready for review (need 24h of data)")
        return

    # Group by platform
    platform_groups = {}
    for c in campaigns:
        platform = c["platform"]
        if platform not in platform_groups:
            platform_groups[platform] = []
        platform_groups[platform].append(c)

    review_results = []

    for platform, group in platform_groups.items():
        if len(group) < 2:
            continue

        ads_with_metrics = []
        for c in group:
            metrics = fetch_ad_insights(c["ad_id"])
            ads_with_metrics.append({
                "ad_id": c["ad_id"],
                "adset_id": c["adset_id"],
                "headline": c["headline"],
                "body": c["body_copy"],
                "angle": c["angle"],
                "platform": platform,
                **metrics,
            })

        try:
            review = ai_review_ads(ads_with_metrics)
        except Exception as e:
            log_action(db, "Ad Reviewer", f"AI review failed for {platform}: {str(e)}")
            continue

        winner_id = review.get("winner_ad_id")

        for ad_info in ads_with_metrics:
            if ad_info["ad_id"] == winner_id:
                # Winner: increase budget
                increase_budget(ad_info["adset_id"], 4400)  # $44/day
                db.execute(
                    "UPDATE campaigns SET status = 'winner', daily_budget = 44.0 WHERE ad_id = ?",
                    (ad_info["ad_id"],),
                )
                log_action(db, "Ad Reviewer", f"WINNER on {platform}: {ad_info['headline']} - Budget increased to $44/day")
            else:
                # Loser: pause
                pause_ad(ad_info["ad_id"])
                db.execute(
                    "UPDATE campaigns SET status = 'paused' WHERE ad_id = ?",
                    (ad_info["ad_id"],),
                )
                log_action(db, "Ad Reviewer", f"PAUSED on {platform}: {ad_info['headline']}")

        db.commit()

        review_results.append({
            "platform": platform,
            "winner": review.get("winner_reasoning", ""),
            "reviews": review.get("reviews", []),
        })

    if review_results:
        summary_parts = []
        for r in review_results:
            summary_parts.append(f"\n{r['platform'].upper()}:")
            for rev in r["reviews"]:
                scores = rev.get("scores", {})
                total = rev.get("total_score", 0)
                summary_parts.append(f"  • {rev['headline']}: {total}/50 — {rev['reasoning'][:80]}")
            summary_parts.append(f"  Winner reason: {r['winner'][:100]}")

        notify_owner(
            f"Stellar Advance Ad Review Complete\n{''.join(summary_parts)}"
        )

    log_action(db, "Ad Reviewer", f"Review cycle complete. Reviewed {len(review_results)} platforms.")
