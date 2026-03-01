#!/usr/bin/env python3
"""Classify emails from emails.json and output classification.json.

Rule-based classification using sender domain and subject keywords.
"""

import json
import re

EMAILS_PATH = "emails.json"
CLASSIFICATION_PATH = "classification.json"

# Category rules: checked in order, first match wins
# Each rule: (category, sender_patterns, subject_patterns)
# sender_patterns: list of substrings to match against sender_email
# subject_patterns: list of regex patterns to match against subject
#
# These are samples. Put your own rules in rules_local.py (not tracked by Git)
# as a list named RULES, and they are used instead.
SAMPLE_RULES = [
    ("Tech", ["github.com"], [r"エンジニア", r"開発"]),
    ("Finance", ["bank.example.com"], [r"ご利用明細", r"お支払い"]),
    ("Shopping", ["shop.example.com"], [r"ご注文", r"発送"]),
    ("Newsletter", ["news.example.com"], [r"ニュースレター"]),
    ("Promotion", ["promo.example.com"], [r"クーポン", r"セール", r"割引"]),
]

try:
    from rules_local import RULES
except ModuleNotFoundError as e:
    if e.name != "rules_local":
        raise
    RULES = SAMPLE_RULES


def classify_email(email):
    sender = email.get("sender_email", "").lower()
    subject = email.get("subject", "")

    for category, sender_patterns, subject_patterns in RULES:
        # Check sender
        for pattern in sender_patterns:
            if pattern.lower() in sender:
                return category

        # Check subject (only if sender didn't match)
        for pattern in subject_patterns:
            if re.search(pattern, subject, re.IGNORECASE):
                return category

    return "Other"


def main():
    with open(EMAILS_PATH, "r", encoding="utf-8") as f:
        emails = json.load(f)

    classification = {}
    category_counts = {}

    for email in emails:
        cat = classify_email(email)
        classification[email["id"]] = cat
        category_counts[cat] = category_counts.get(cat, 0) + 1

    categories = sorted(category_counts.keys())

    result = {
        "categories": categories,
        "classification": classification,
    }

    with open(CLASSIFICATION_PATH, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"Classified {len(emails)} emails into {len(categories)} categories:")
    for cat, cnt in sorted(category_counts.items(), key=lambda x: -x[1]):
        print(f"  {cat}: {cnt}")

    # Show top senders in "Other" to refine rules
    other_senders = {}
    for email in emails:
        if classification[email["id"]] == "Other":
            s = email["sender_email"]
            other_senders[s] = other_senders.get(s, 0) + 1

    if other_senders:
        print(f"\nTop 'Other' senders (for refinement):")
        for s, cnt in sorted(other_senders.items(), key=lambda x: -x[1])[:20]:
            print(f"  {s}: {cnt}")


if __name__ == "__main__":
    main()
