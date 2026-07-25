#!/usr/bin/env python3
"""Replyquill review-response agent — reference implementation (Q0252).

The core product: classify an incoming review, then either auto-draft, escalate, or
(for crisis reviews) refuse to draft and flag red. See PROMPT.md for the design.

Two modes:
  --demo    Runs the full pipeline OFFLINE against built-in sample reviews, using
            deterministic templates instead of an LLM. No key, no network. This is the
            proof that the pipeline is real (routing + drafting + gating all execute).
  --live    Drafts with the real Anthropic API. Needs ANTHROPIC_API_KEY and the
            `anthropic` package. Gated on DECISIONS.md D4 (keys via secrets/ SOPS).

Design goals, all visible in the code below:
  * Classification is zero-LLM and auditable (star rating + keyword signals).
  * Negative reviews NEVER auto-post; crisis reviews never even draft. That gating is
    what lets the product run unattended at <5 human hrs/week (STRATEGY.md).
  * Cost discipline: positive reviews get a no-LLM templated thank-you; the model is
    spent only where it changes the output.

Usage:
    python3 reply.py --demo
    python3 reply.py --live  < review.json      # {"rating":2,"text":"...","reviewer":"Sam"}
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field

# --- Per-shop config (in production this is loaded per customer) -------------------------
DEFAULT_SHOP = {
    "business_name": "Blue Ridge Heating & Air",
    "niche": "HVAC / home-services",
    "voice": "warm, plainspoken, a little blue-collar; no corporate filler",
    "owner_name": "Mike",
    "auto_post_positive": True,   # the shop's own rule
}

# --- Routing signals (auditable, editable per shop — PROMPT.md §1) -----------------------
# A crisis signal means a legal/safety/health exposure: never draft a public reply, flag red.
CRISIS_SIGNALS = [
    "lawyer", "attorney", "sue", "lawsuit", "scam", "fraud", "stole", "theft",
    "injured", "injury", "hurt", "unsafe", "hazard", "health code", "health department",
    "harass", "discriminat", "racist", "assault", "police", "reported you",
]
# A complaint signal downgrades an otherwise-fine star rating to "neutral" (mild gripe).
COMPLAINT_SIGNALS = [
    "late", "waited", "wait", "rude", "overcharged", "expensive", "slow",
    "never called", "no call", "no-show", "reschedul", "mess", "dirty", "disappoint",
]


@dataclass
class Review:
    rating: int
    text: str
    reviewer: str = "a customer"


@dataclass
class Handled:
    review: Review
    klass: str
    action: str          # "auto-post" | "escalate" | "flag-red"
    draft: str | None = field(default=None)
    reason: str = ""


def classify(r: Review) -> tuple[str, str, str]:
    """Return (class, action, reason). Zero LLM calls — pure rules."""
    low = r.text.lower()
    if any(s in low for s in CRISIS_SIGNALS):
        return "crisis", "flag-red", "legal/safety/health signal — a public reply here is a liability"
    if r.rating <= 2:
        return "negative", "escalate", "low rating — owner approves before anything posts"
    has_gripe = any(s in low for s in COMPLAINT_SIGNALS)
    if r.rating == 3 or (r.rating >= 4 and has_gripe):
        return "neutral", "auto-post", "positive-ish with a gripe to address"
    return "positive", "auto-post", "clean positive review"


# --- Drafting: templated (demo, no LLM) --------------------------------------------------
def draft_templated(r: Review, klass: str, shop: dict) -> str:
    name = shop["owner_name"]
    who = r.reviewer if r.reviewer and r.reviewer != "a customer" else "there"
    if klass == "positive":
        return (f"Thanks so much, {who} — this means a lot to the whole crew. "
                f"We work hard to get it right and it's great to hear we did. "
                f"Call us anytime you need us. — {name}")
    if klass == "neutral":
        return (f"Appreciate you taking the time, {who}, and thanks for the honest note. "
                f"You're right that we can do better on that, and I've passed it to the team so it "
                f"doesn't happen again. Glad the work held up — we'd like to earn a 5 next time. — {name}")
    if klass == "negative":
        return (f"You're right to be frustrated, {who}, and I'm sorry — this one's on us, not you. "
                f"I've flagged it so we can see what broke down and make it right. "
                f"I'd genuinely like to fix this; please reach me directly and I'll take care of it. — {name}")
    return ""  # crisis never drafts


# --- Drafting: live LLM (gated on D4 key) ------------------------------------------------
def draft_live(r: Review, klass: str, shop: dict) -> str:
    try:
        import anthropic
    except ImportError:
        sys.exit("--live needs the `anthropic` package: pip install anthropic")
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        sys.exit("--live needs ANTHROPIC_API_KEY (DECISIONS.md D4 — provision via secrets/ SOPS)")
    system = (
        f"You are the owner of {shop['business_name']}, a {shop['niche']} business, personally "
        f"replying to an online review. You are writing a PUBLIC reply future customers will read.\n"
        f"Voice: {shop['voice']}\nSign with: {shop['owner_name']}\n"
        "Hard rules: sound like a real person, never a bot; 40-75 words; one point; never argue or "
        "blame the customer; for a complaint acknowledge the specific thing, own it, offer a concrete "
        "next step, sign with the name; do not offer refunds/discounts; never invent facts; never "
        "include the reviewer's private details; match the review's language. Return ONLY the reply."
    )
    # Cheap model for routine, stronger for negative — cost discipline (PROMPT.md §3).
    model = "claude-haiku-4-5-20251001" if klass in ("positive", "neutral") else "claude-sonnet-5"
    client = anthropic.Anthropic(api_key=key)
    msg = client.messages.create(
        model=model, max_tokens=300, temperature=0.4, system=system,
        messages=[{"role": "user", "content": f"Review ({r.rating} stars) from {r.reviewer}:\n{r.text}"}],
    )
    return msg.content[0].text.strip()


def handle(r: Review, shop: dict, live: bool) -> Handled:
    klass, action, reason = classify(r)
    if klass == "crisis":
        return Handled(r, klass, action, draft=None, reason=reason)
    # Positive reviews get a no-LLM templated thank-you even in live mode — cost discipline.
    if live and klass != "positive":
        draft = draft_live(r, klass, shop)
    else:
        draft = draft_templated(r, klass, shop)
    # A shop that hasn't enabled positive auto-post still reviews everything.
    if klass == "positive" and not shop.get("auto_post_positive", True):
        action = "escalate"
    return Handled(r, klass, action, draft=draft, reason=reason)


SAMPLES = [
    Review(5, "These guys are the real deal. Fixed our AC in July same day, fair price, super polite. Highly recommend!", "Dana"),
    Review(4, "Good work in the end but the tech showed up almost 2 hours late and nobody called to tell us.", "Chris"),
    Review(3, "Job was fine. Bit pricier than I expected and the paperwork was confusing.", "Pat"),
    Review(2, "Tech was rude and left a mess in the hallway. Work seems ok but I won't be calling back.", "Sam"),
    Review(1, "They damaged my floor and now they won't return my calls. Talking to my lawyer about this.", "Jordan"),
]

ICON = {"auto-post": "✅ auto-post", "escalate": "⚠️  escalate to owner", "flag-red": "🚨 FLAG RED — do not reply publicly"}


def run_demo(shop: dict) -> None:
    print(f"Replyquill review-response agent — OFFLINE demo for: {shop['business_name']} ({shop['niche']})")
    print("=" * 78)
    counts: dict[str, int] = {}
    for r in SAMPLES:
        h = handle(r, shop, live=False)
        counts[h.action] = counts.get(h.action, 0) + 1
        print(f"\n[{r.rating}★] {r.reviewer}: {r.text}")
        print(f"    → {h.klass.upper():9} {ICON[h.action]}   ({h.reason})")
        if h.draft:
            print(f"    reply: {h.draft}")
        else:
            print("    reply: (none — owner handles this one personally)")
    print("\n" + "=" * 78)
    summary = ", ".join(f"{v} {k}" for k, v in counts.items())
    print(f"Handled {len(SAMPLES)} reviews with 0 LLM calls (templated demo): {summary}")
    print("Nothing risky auto-posted. In production, --live drafts the neutral/negative ones with an LLM.")


def main() -> None:
    ap = argparse.ArgumentParser(description="Replyquill review-response agent (Q0252 reference impl)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--demo", action="store_true", help="run offline against built-in samples (no key)")
    g.add_argument("--live", action="store_true", help="draft one review from stdin JSON via the Anthropic API")
    args = ap.parse_args()
    shop = dict(DEFAULT_SHOP)
    if args.demo:
        run_demo(shop)
        return
    raw = json.load(sys.stdin)
    r = Review(int(raw["rating"]), str(raw["text"]), str(raw.get("reviewer", "a customer")))
    h = handle(r, shop, live=True)
    print(json.dumps({
        "class": h.klass, "action": h.action, "reason": h.reason, "draft": h.draft,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
