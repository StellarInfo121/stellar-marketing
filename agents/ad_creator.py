"""
Agent 1 - Ad Creator
Generates 3 unique ad copy variations per platform using AI,
then creates and launches campaigns via the Meta API.
"""

import os
import json
import time
import requests
import anthropic
from datetime import datetime


def get_ai_ad_variations():
    """Generate 3 ad copy variations using Claude with different angles."""
    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

    prompt = """You are a world-class direct response copywriter for Stellar Advance Inc, a business funding / MCA (Merchant Cash Advance) company in Brooklyn, NY.

Generate exactly 3 unique Facebook/Instagram ad variations targeting business owners who need fast capital. Each variation must use a DIFFERENT psychological angle:

Variation 1 - URGENCY angle (time-sensitive, act now)
Variation 2 - SOCIAL PROOF angle (others have succeeded, trusted by thousands)
Variation 3 - PAIN POINT angle (struggling with cash flow, bills piling up)

Target: Business owners across ALL industries and ALL revenue sizes.
CTA destination: https://stellar-advance-application.netlify.app

For EACH variation provide:
- headline (max 40 chars)
- body (max 125 chars for primary text)
- description (max 30 chars)
- cta_type (one of: LEARN_MORE, APPLY_NOW, SIGN_UP, GET_QUOTE)
- angle (urgency, social_proof, or pain_point)

Return ONLY valid JSON array with 3 objects. No markdown, no explanation."""

    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}],
    )

    text = message.content[0].text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()

    return json.loads(text)


def create_meta_campaign(ad_data, platform="facebook"):
    """Create a campaign, ad set, and ad on Meta (Facebook/Instagram)."""
    access_token = os.getenv("META_ACCESS_TOKEN")
    ad_account_id = os.getenv("META_AD_ACCOUNT_ID")
    page_id = os.getenv("FACEBOOK_PAGE_ID")
    base_url = "https://graph.facebook.com/v21.0"

    results = {"campaign_id": None, "adset_id": None, "ad_id": None, "status": "failed"}

    # Step 1: Create Campaign
    campaign_resp = requests.post(
        f"{base_url}/{ad_account_id}/campaigns",
        data={
            "name": f"Stellar Advance - {ad_data['angle'].title()} - {platform.title()} - {datetime.now().strftime('%m/%d')}",
            "objective": "OUTCOME_LEADS",
            "status": "ACTIVE",
            "special_ad_categories": ["CREDIT"],
            "access_token": access_token,
        },
    )

    if campaign_resp.status_code != 200:
        results["error"] = campaign_resp.json().get("error", {}).get("message", "Campaign creation failed")
        return results

    campaign_id = campaign_resp.json()["id"]
    results["campaign_id"] = campaign_id

    # Step 2: Create Ad Set
    daily_budget = 2200  # $22/day ~= $660/mo per variation, 3 variations = ~$2000/mo
    targeting = {
        "age_min": 25,
        "age_max": 65,
        "geo_locations": {"countries": ["US"]},
        "publisher_platforms": ["instagram"] if platform == "instagram" else ["facebook"],
        "targeting_optimization": "none",
    }

    adset_resp = requests.post(
        f"{base_url}/{ad_account_id}/adsets",
        data={
            "name": f"AdSet - {ad_data['angle'].title()} - {platform.title()}",
            "campaign_id": campaign_id,
            "daily_budget": daily_budget,
            "billing_event": "IMPRESSIONS",
            "optimization_goal": "LEAD_GENERATION",
            "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
            "targeting": json.dumps(targeting),
            "status": "ACTIVE",
            "access_token": access_token,
        },
    )

    if adset_resp.status_code != 200:
        results["error"] = adset_resp.json().get("error", {}).get("message", "Ad set creation failed")
        return results

    adset_id = adset_resp.json()["id"]
    results["adset_id"] = adset_id

    # Step 3: Create Ad Creative
    creative_data = {
        "name": f"Creative - {ad_data['angle'].title()}",
        "object_story_spec": json.dumps({
            "page_id": page_id,
            "link_data": {
                "message": ad_data["body"],
                "link": "https://stellar-advance-application.netlify.app",
                "name": ad_data["headline"],
                "description": ad_data.get("description", "Apply in 60 seconds"),
                "call_to_action": {
                    "type": ad_data.get("cta_type", "LEARN_MORE"),
                    "value": {"link": "https://stellar-advance-application.netlify.app"},
                },
            },
        }),
        "access_token": access_token,
    }

    creative_resp = requests.post(
        f"{base_url}/{ad_account_id}/adcreatives",
        data=creative_data,
    )

    if creative_resp.status_code != 200:
        results["error"] = creative_resp.json().get("error", {}).get("message", "Creative creation failed")
        return results

    creative_id = creative_resp.json()["id"]

    # Step 4: Create Ad
    ad_resp = requests.post(
        f"{base_url}/{ad_account_id}/ads",
        data={
            "name": f"Ad - {ad_data['angle'].title()} - {platform.title()}",
            "adset_id": adset_id,
            "creative": json.dumps({"creative_id": creative_id}),
            "status": "ACTIVE",
            "access_token": access_token,
        },
    )

    if ad_resp.status_code != 200:
        results["error"] = ad_resp.json().get("error", {}).get("message", "Ad creation failed")
        return results

    results["ad_id"] = ad_resp.json()["id"]
    results["status"] = "active"
    results["creative_id"] = creative_id
    return results


def run(db):
    """Main entry point: generate ads and launch on live platforms."""
    from app import notify_owner, log_action

    log_action(db, "Ad Creator", "Starting ad generation cycle")

    try:
        variations = get_ai_ad_variations()
    except Exception as e:
        log_action(db, "Ad Creator", f"AI generation failed: {str(e)}")
        return []

    launched = []

    for platform in ["facebook", "instagram"]:
        for i, ad_data in enumerate(variations):
            try:
                result = create_meta_campaign(ad_data, platform)

                # Save to database
                db.execute(
                    """INSERT INTO campaigns
                       (platform, name, headline, body_copy, angle, status,
                        campaign_id, adset_id, ad_id, daily_budget, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        platform,
                        f"{ad_data['angle'].title()} - {platform.title()}",
                        ad_data["headline"],
                        ad_data["body"],
                        ad_data["angle"],
                        result["status"],
                        result.get("campaign_id"),
                        result.get("adset_id"),
                        result.get("ad_id"),
                        22.0,
                        datetime.now().isoformat(),
                    ),
                )
                db.commit()

                if result["status"] == "active":
                    launched.append(
                        f"{platform.title()}: {ad_data['headline']} ({ad_data['angle']})"
                    )
                    log_action(
                        db,
                        "Ad Creator",
                        f"Launched on {platform}: {ad_data['headline']} ({ad_data['angle']})",
                    )
                else:
                    log_action(
                        db,
                        "Ad Creator",
                        f"Failed on {platform}: {result.get('error', 'Unknown error')}",
                    )

            except Exception as e:
                log_action(db, "Ad Creator", f"Error launching {platform} ad: {str(e)}")

            time.sleep(2)  # Rate limiting

    if launched:
        notify_owner(
            f"Stellar Advance AI launched {len(launched)} new ads:\n"
            + "\n".join(f"• {a}" for a in launched)
        )

    return launched
