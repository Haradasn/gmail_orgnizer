#!/usr/bin/env python3
"""Gmail Email Classifier - Classify inbox emails and apply Gmail labels.

Usage (3-step workflow):
  1. Fetch:    python gmail_classifier.py fetch --months 1
               -> saves emails.json
  2. Classify: done by Claude Code (reads emails.json, writes classification.json)
  3. Apply:    python gmail_classifier.py apply [--dry-run]
               -> reads classification.json, creates labels & applies them

Auto-filter:
  python gmail_classifier.py create-filters [--dry-run] [--delete-existing]
  -> creates Gmail filters from classify.py rules so new mail is auto-labeled
"""

import argparse
import base64
import glob
import json
import os
import sys
import time
from datetime import datetime, timedelta
from email.utils import parseaddr

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.labels",
    "https://www.googleapis.com/auth/gmail.settings.basic",
]
TOKEN_PATH = "token.json"
EMAILS_PATH = "emails.json"
CLASSIFICATION_PATH = "classification.json"
LABEL_PREFIX = "Auto/"


def authenticate():
    """Authenticate with Gmail API using OAuth2 Installed App flow."""
    creds = None
    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            secret_files = glob.glob("client_secret_*.json")
            if not secret_files:
                print("Error: No client_secret_*.json file found in the current directory.")
                sys.exit(1)
            flow = InstalledAppFlow.from_client_secrets_file(secret_files[0], SCOPES)
            creds = flow.run_local_server(port=0)

        with open(TOKEN_PATH, "w") as f:
            f.write(creds.to_json())

    return build("gmail", "v1", credentials=creds)


def _extract_body(payload):
    """Recursively extract plain text body from MIME structure."""
    if payload.get("mimeType") == "text/plain" and payload.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", errors="replace")

    for part in payload.get("parts", []):
        text = _extract_body(part)
        if text:
            return text
    return ""


def _extract_header(headers, name):
    """Extract a header value by name."""
    for h in headers:
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def cmd_fetch(args):
    """Fetch emails and save to emails.json."""
    print("=== Gmail Email Classifier - Fetch ===\n")

    print("Authenticating with Gmail API...")
    service = authenticate()
    print("Authenticated successfully.\n")

    after_date = (datetime.now() - timedelta(days=args.months * 30)).strftime("%Y/%m/%d")
    query = f"in:inbox after:{after_date}"
    print(f"Fetching emails matching: {query}")

    message_ids = []
    page_token = None
    while True:
        resp = service.users().messages().list(
            userId="me", q=query, pageToken=page_token, maxResults=500
        ).execute()
        messages = resp.get("messages", [])
        message_ids.extend(m["id"] for m in messages)
        page_token = resp.get("nextPageToken")
        if not page_token:
            break

    print(f"Found {len(message_ids)} emails. Fetching details...")

    emails = []
    for i, msg_id in enumerate(message_ids):
        if i > 0 and i % 50 == 0:
            print(f"  Fetched {i}/{len(message_ids)} emails...")
            time.sleep(1)

        for attempt in range(3):
            try:
                msg = service.users().messages().get(
                    userId="me", id=msg_id, format="full"
                ).execute()
                break
            except Exception as e:
                if attempt < 2:
                    wait = 2 ** (attempt + 1)
                    print(f"  Retry {attempt + 1}/3 for message {i} (waiting {wait}s): {e}")
                    time.sleep(wait)
                else:
                    print(f"  Skipping message {i} after 3 failures: {e}")
                    msg = None

        if msg is None:
            continue

        headers = msg.get("payload", {}).get("headers", [])
        subject = _extract_header(headers, "Subject")
        sender = _extract_header(headers, "From")
        _, sender_email = parseaddr(sender)
        body = _extract_body(msg.get("payload", {}))[:2000]

        emails.append({
            "id": msg_id,
            "subject": subject,
            "sender": sender,
            "sender_email": sender_email,
            "body_snippet": body,
        })

    print(f"Fetched all {len(emails)} emails.")

    with open(EMAILS_PATH, "w", encoding="utf-8") as f:
        json.dump(emails, f, ensure_ascii=False, indent=2)
    print(f"\nSaved to {EMAILS_PATH}")
    print(f"\nNext step: Have Claude Code classify these emails and generate {CLASSIFICATION_PATH}")


def cmd_apply(args):
    """Read classification.json and apply Gmail labels."""
    print("=== Gmail Email Classifier - Apply Labels ===\n")

    if not os.path.exists(CLASSIFICATION_PATH):
        print(f"Error: {CLASSIFICATION_PATH} not found. Run classification first.")
        sys.exit(1)

    with open(CLASSIFICATION_PATH, "r", encoding="utf-8") as f:
        classification_data = json.load(f)

    categories = classification_data["categories"]
    classification = classification_data["classification"]

    print(f"Categories: {categories}")
    print(f"Emails to label: {len(classification)}")

    # Print summary
    category_counts = {}
    for cat in classification.values():
        category_counts[cat] = category_counts.get(cat, 0) + 1

    print("\n=== Classification Summary ===")
    for cat, cnt in sorted(category_counts.items(), key=lambda x: -x[1]):
        print(f"  {LABEL_PREFIX}{cat}: {cnt} emails")
    print(f"  Total: {len(classification)} emails")

    if args.dry_run:
        if os.path.exists(EMAILS_PATH):
            with open(EMAILS_PATH, "r", encoding="utf-8") as f:
                emails = json.load(f)
            email_by_id = {e["id"]: e for e in emails}
            print("\n=== Sample assignments ===")
            for msg_id, cat in list(classification.items())[:20]:
                e = email_by_id.get(msg_id)
                if e:
                    print(f"  [{cat}] {e['subject'][:70]} (from: {e['sender_email']})")
        print("\n[Dry run] Skipping label creation and application.")
        return

    print("\nAuthenticating with Gmail API...")
    service = authenticate()
    print("Authenticated.\n")

    # Create labels
    print("Creating labels...")
    existing = service.users().labels().list(userId="me").execute().get("labels", [])
    label_map_existing = {l["name"]: l["id"] for l in existing}

    label_map = {}
    for cat in categories:
        label_name = f"{LABEL_PREFIX}{cat}"
        if label_name in label_map_existing:
            label_map[cat] = label_map_existing[label_name]
            print(f"  Already exists: {label_name}")
        else:
            body = {
                "name": label_name,
                "labelListVisibility": "labelShow",
                "messageListVisibility": "show",
            }
            created = service.users().labels().create(userId="me", body=body).execute()
            label_map[cat] = created["id"]
            print(f"  Created: {label_name}")

    # Apply labels
    print("\nApplying labels...")
    count = 0
    for msg_id, category in classification.items():
        label_id = label_map.get(category)
        if not label_id:
            continue
        for attempt in range(3):
            try:
                service.users().messages().modify(
                    userId="me",
                    id=msg_id,
                    body={"addLabelIds": [label_id]},
                ).execute()
                break
            except Exception as e:
                if attempt < 2:
                    wait = 2 ** (attempt + 1)
                    print(f"  Retry {attempt + 1}/3 (waiting {wait}s): {e}")
                    time.sleep(wait)
                else:
                    print(f"  Failed to label {msg_id}: {e}")
        count += 1
        if count % 50 == 0:
            print(f"  Applied {count}/{len(classification)} labels...")
            time.sleep(1)

    print(f"\nDone! Applied labels to {count} emails.")


def _merge_rules_by_category(rules):
    """Merge RULES entries that share the same category."""
    merged = {}
    for category, sender_patterns, subject_patterns in rules:
        if category not in merged:
            merged[category] = {"senders": [], "subjects": []}
        merged[category]["senders"].extend(sender_patterns)
        merged[category]["subjects"].extend(subject_patterns)
    return merged


def _build_filter_query(senders, subjects):
    """Build a Gmail search query from sender domains and subject keywords."""
    parts = []
    if senders:
        joined = " OR ".join(senders)
        parts.append(f"from:({joined})")
    if subjects:
        joined = " OR ".join(subjects)
        parts.append(f"subject:({joined})")
    return " OR ".join(parts)


def cmd_create_filters(args):
    """Create Gmail filters from classify.py rules."""
    from classify import RULES

    print("=== Gmail Email Classifier - Create Filters ===\n")

    merged = _merge_rules_by_category(RULES)

    # Remove "Other" - it's a catch-all, no filter needed
    merged.pop("Other", None)

    if args.dry_run:
        print("[Dry run] Filters that would be created:\n")
        for category, patterns in merged.items():
            query = _build_filter_query(patterns["senders"], patterns["subjects"])
            print(f"  {LABEL_PREFIX}{category}")
            print(f"    query: {query}\n")
        return

    print("Authenticating with Gmail API...")
    service = authenticate()
    print("Authenticated.\n")

    # Get or create labels (reuse logic from cmd_apply)
    print("Preparing labels...")
    existing_labels = service.users().labels().list(userId="me").execute().get("labels", [])
    label_map_existing = {l["name"]: l["id"] for l in existing_labels}

    label_map = {}
    for category in merged:
        label_name = f"{LABEL_PREFIX}{category}"
        if label_name in label_map_existing:
            label_map[category] = label_map_existing[label_name]
            print(f"  Already exists: {label_name}")
        else:
            body = {
                "name": label_name,
                "labelListVisibility": "labelShow",
                "messageListVisibility": "show",
            }
            created = service.users().labels().create(userId="me", body=body).execute()
            label_map[category] = created["id"]
            print(f"  Created: {label_name}")

    # Fetch existing filters for duplicate check / deletion
    existing_filters = (
        service.users().settings().filters().list(userId="me").execute().get("filter", [])
    )

    if args.delete_existing:
        auto_label_ids = set(label_map.values())
        for f in existing_filters:
            action_labels = set(f.get("action", {}).get("addLabelIds", []))
            if action_labels & auto_label_ids:
                service.users().settings().filters().delete(
                    userId="me", id=f["id"]
                ).execute()
                print(f"  Deleted existing filter: {f['id']}")
        # Re-fetch after deletion
        existing_filters = (
            service.users().settings().filters().list(userId="me").execute().get("filter", [])
        )

    # Build set of label IDs that already have filters
    existing_filter_label_ids = set()
    for f in existing_filters:
        for lid in f.get("action", {}).get("addLabelIds", []):
            existing_filter_label_ids.add(lid)

    # Create filters
    print("\nCreating filters...")
    created_count = 0
    skipped_count = 0
    for category, patterns in merged.items():
        label_id = label_map[category]
        label_name = f"{LABEL_PREFIX}{category}"

        if label_id in existing_filter_label_ids:
            print(f"  Skipped (filter already exists): {label_name}")
            skipped_count += 1
            continue

        query = _build_filter_query(patterns["senders"], patterns["subjects"])
        filter_body = {
            "criteria": {"query": query},
            "action": {"addLabelIds": [label_id]},
        }
        service.users().settings().filters().create(
            userId="me", body=filter_body
        ).execute()
        print(f"  Created filter: {label_name}")
        print(f"    query: {query}")
        created_count += 1

    print(f"\nDone! Created {created_count} filters, skipped {skipped_count}.")


def main():
    parser = argparse.ArgumentParser(description="Gmail Email Classifier")
    sub = parser.add_subparsers(dest="command")

    fetch_parser = sub.add_parser("fetch", help="Fetch emails and save to emails.json")
    fetch_parser.add_argument("--months", type=int, default=6, help="Months to look back (default: 6)")

    apply_parser = sub.add_parser("apply", help="Apply labels from classification.json")
    apply_parser.add_argument("--dry-run", action="store_true", help="Show results without applying")

    filters_parser = sub.add_parser("create-filters", help="Create Gmail filters from classify.py rules")
    filters_parser.add_argument("--dry-run", action="store_true", help="Show filters without creating")
    filters_parser.add_argument("--delete-existing", action="store_true", help="Delete existing Auto/ filters before creating")

    args = parser.parse_args()
    if args.command == "fetch":
        cmd_fetch(args)
    elif args.command == "apply":
        cmd_apply(args)
    elif args.command == "create-filters":
        cmd_create_filters(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
