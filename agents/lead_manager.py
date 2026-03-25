"""
Agent 4 - Lead Manager
Pulls leads from Facebook lead forms in real time,
sends instant alerts, and tracks lead status.
"""

import os
import json
import requests
from datetime import datetime


def fetch_facebook_leads():
    """Fetch leads from Facebook Lead Ads forms."""
    access_token = os.getenv("META_ACCESS_TOKEN")
    page_id = os.getenv("FACEBOOK_PAGE_ID")

    # Get lead forms for the page
    forms_resp = requests.get(
        f"https://graph.facebook.com/v21.0/{page_id}/leadgen_forms",
        params={"access_token": access_token},
    )

    all_leads = []

    if forms_resp.status_code != 200:
        return all_leads

    forms = forms_resp.json().get("data", [])

    for form in forms:
        form_id = form["id"]
        leads_resp = requests.get(
            f"https://graph.facebook.com/v21.0/{form_id}/leads",
            params={
                "access_token": access_token,
                "fields": "id,created_time,field_data",
            },
        )

        if leads_resp.status_code != 200:
            continue

        leads = leads_resp.json().get("data", [])
        for lead in leads:
            parsed = parse_lead_data(lead)
            parsed["form_id"] = form_id
            parsed["facebook_lead_id"] = lead["id"]
            all_leads.append(parsed)

    return all_leads


def parse_lead_data(lead):
    """Parse Facebook lead form field data into structured format."""
    data = {
        "name": "",
        "email": "",
        "phone": "",
        "business_name": "",
        "industry": "",
        "funding_amount": "",
        "created_at": lead.get("created_time", datetime.now().isoformat()),
    }

    field_mapping = {
        "full_name": "name",
        "email": "email",
        "phone_number": "phone",
        "company_name": "business_name",
        "business_name": "business_name",
        "industry": "industry",
        "funding_amount": "funding_amount",
        "how_much_funding": "funding_amount",
        "amount_needed": "funding_amount",
    }

    for field in lead.get("field_data", []):
        field_name = field.get("name", "").lower().replace(" ", "_")
        values = field.get("values", [""])
        value = values[0] if values else ""

        for key, mapped in field_mapping.items():
            if key in field_name:
                data[mapped] = value
                break

    return data


def sync_leads(db):
    """Sync leads from Facebook and store new ones in the database."""
    from app import notify_owner, log_action

    existing_ids = set(
        row["facebook_lead_id"]
        for row in db.execute("SELECT facebook_lead_id FROM leads WHERE facebook_lead_id IS NOT NULL").fetchall()
    )

    new_leads = []

    try:
        fb_leads = fetch_facebook_leads()
    except Exception as e:
        log_action(db, "Lead Manager", f"Failed to fetch Facebook leads: {str(e)}")
        return new_leads

    for lead in fb_leads:
        if lead["facebook_lead_id"] in existing_ids:
            continue

        db.execute(
            """INSERT INTO leads
               (name, email, phone, business_name, industry, funding_amount,
                status, source, facebook_lead_id, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                lead["name"],
                lead["email"],
                lead["phone"],
                lead["business_name"],
                lead["industry"],
                lead["funding_amount"],
                "New",
                "facebook",
                lead["facebook_lead_id"],
                lead["created_at"],
            ),
        )
        new_leads.append(lead)

    if new_leads:
        db.commit()

        for lead in new_leads:
            alert = (
                f"NEW LEAD from Facebook!\n"
                f"Name: {lead['name']}\n"
                f"Phone: {lead['phone']}\n"
                f"Business: {lead['business_name']}\n"
                f"Industry: {lead['industry']}\n"
                f"Amount: {lead['funding_amount']}\n"
                f"Email: {lead['email']}"
            )
            notify_owner(alert)
            log_action(db, "Lead Manager", f"New lead: {lead['name']} - {lead['business_name']}")

    log_action(db, "Lead Manager", f"Sync complete. {len(new_leads)} new leads found.")
    return new_leads


def run(db):
    """Main entry point for lead sync."""
    from app import log_action
    log_action(db, "Lead Manager", "Starting lead sync")
    return sync_leads(db)
