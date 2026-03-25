"""
Agent 5 - Social Media Manager
Auto-posts daily content to Facebook and Instagram.
Generates content about business funding tips, success stories, MCA education.
Posts once per day at optimal engagement time.
"""

import os
import json
import requests
import anthropic
from datetime import datetime


CONTENT_TOPICS = [
    "business funding tips for small business owners",
    "MCA (Merchant Cash Advance) education and myths vs facts",
    "success story of a business owner who got funded quickly",
    "cash flow management tips for entrepreneurs",
    "how to prepare your business for funding",
    "seasonal business funding strategies",
    "business growth tips using working capital",
    "common mistakes business owners make when seeking funding",
    "benefits of merchant cash advance vs traditional bank loans",
    "how fast funding can save a struggling business",
    "restaurant owner funding success story",
    "retail business expansion with MCA funding",
    "trucking company growth through business funding",
    "construction business cash flow solutions",
    "how to use business funding for inventory purchasing",
]


def generate_social_content():
    """Generate a social media post using AI."""
    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

    # Rotate topics based on day of year
    topic_index = datetime.now().timetuple().tm_yday % len(CONTENT_TOPICS)
    topic = CONTENT_TOPICS[topic_index]

    prompt = f"""You are the social media manager for Stellar Advance Inc, a business funding / MCA company in Brooklyn, NY.

Write a social media post about: {topic}

Requirements:
- Professional but approachable tone
- Include a compelling hook in the first line
- Include 2-3 relevant hashtags
- End with a call to action directing to: https://stellar-advance-application.netlify.app
- Keep under 280 characters for the main text (Instagram/Facebook friendly)
- Do NOT use emojis excessively — max 2-3 total

Return ONLY valid JSON:
{{
  "text": "the post text with hashtags",
  "topic": "{topic}",
  "platform_notes": "any platform-specific adjustments"
}}"""

    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=512,
        messages=[{"role": "user", "content": prompt}],
    )

    text = message.content[0].text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()

    return json.loads(text)


def post_to_facebook(text):
    """Post content to Facebook Page."""
    access_token = os.getenv("META_ACCESS_TOKEN")
    page_id = os.getenv("FACEBOOK_PAGE_ID")

    resp = requests.post(
        f"https://graph.facebook.com/v21.0/{page_id}/feed",
        data={
            "message": text,
            "access_token": access_token,
        },
    )

    if resp.status_code == 200:
        return {"success": True, "post_id": resp.json().get("id")}
    return {"success": False, "error": resp.json().get("error", {}).get("message", "Unknown error")}


def post_to_instagram(text):
    """Post content to Instagram via Meta Graph API (requires business account)."""
    access_token = os.getenv("META_ACCESS_TOKEN")
    page_id = os.getenv("FACEBOOK_PAGE_ID")

    # Get Instagram Business Account ID linked to the Facebook Page
    ig_resp = requests.get(
        f"https://graph.facebook.com/v21.0/{page_id}",
        params={
            "fields": "instagram_business_account",
            "access_token": access_token,
        },
    )

    if ig_resp.status_code != 200:
        return {"success": False, "error": "Could not fetch Instagram account"}

    ig_data = ig_resp.json().get("instagram_business_account")
    if not ig_data:
        return {"success": False, "error": "No Instagram business account linked"}

    ig_account_id = ig_data["id"]

    # Instagram requires an image for feed posts — use a branded placeholder
    # For text-only, we post as a story or use a branded image URL
    # Using a simple branded color image as placeholder
    image_url = "https://via.placeholder.com/1080x1080/281B39/FFFFFF?text=Stellar+Advance"

    # Create media container
    container_resp = requests.post(
        f"https://graph.facebook.com/v21.0/{ig_account_id}/media",
        data={
            "image_url": image_url,
            "caption": text,
            "access_token": access_token,
        },
    )

    if container_resp.status_code != 200:
        return {"success": False, "error": container_resp.json().get("error", {}).get("message", "Container creation failed")}

    container_id = container_resp.json()["id"]

    # Publish the container
    publish_resp = requests.post(
        f"https://graph.facebook.com/v21.0/{ig_account_id}/media_publish",
        data={
            "creation_id": container_id,
            "access_token": access_token,
        },
    )

    if publish_resp.status_code == 200:
        return {"success": True, "post_id": publish_resp.json().get("id")}
    return {"success": False, "error": publish_resp.json().get("error", {}).get("message", "Publish failed")}


def run(db):
    """Generate and post daily social media content."""
    from app import notify_owner, log_action

    log_action(db, "Social Manager", "Starting daily social post")

    # Check if we already posted today
    today = datetime.now().strftime("%Y-%m-%d")
    existing = db.execute(
        "SELECT id FROM social_posts WHERE date(posted_at) = ?", (today,)
    ).fetchone()

    if existing:
        log_action(db, "Social Manager", "Already posted today, skipping")
        return

    try:
        content = generate_social_content()
    except Exception as e:
        log_action(db, "Social Manager", f"Content generation failed: {str(e)}")
        return

    post_text = content["text"]
    results = []

    # Post to Facebook
    fb_result = post_to_facebook(post_text)
    results.append(("Facebook", fb_result))
    if fb_result["success"]:
        log_action(db, "Social Manager", f"Posted to Facebook: {post_text[:60]}...")
    else:
        log_action(db, "Social Manager", f"Facebook post failed: {fb_result.get('error')}")

    # Post to Instagram
    ig_result = post_to_instagram(post_text)
    results.append(("Instagram", ig_result))
    if ig_result["success"]:
        log_action(db, "Social Manager", f"Posted to Instagram: {post_text[:60]}...")
    else:
        log_action(db, "Social Manager", f"Instagram post failed: {ig_result.get('error')}")

    # Save to database
    db.execute(
        """INSERT INTO social_posts (text, topic, platforms, status, posted_at)
           VALUES (?, ?, ?, ?, ?)""",
        (
            post_text,
            content.get("topic", ""),
            json.dumps([r[0] for r in results if r[1]["success"]]),
            "posted" if any(r[1]["success"] for r in results) else "failed",
            datetime.now().isoformat(),
        ),
    )
    db.commit()

    # Notify owner
    success_platforms = [r[0] for r in results if r[1]["success"]]
    if success_platforms:
        notify_owner(
            f"Daily social post published to {', '.join(success_platforms)}:\n\n{post_text}"
        )
