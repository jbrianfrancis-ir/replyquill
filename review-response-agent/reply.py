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
  * Cost discipline: positives draft on cheap Haiku, the nuanced ones (neutral/negative) on
    Sonnet; crisis never calls the model at all. With no key, everything falls back to
    deterministic templates (--demo).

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


# --- Drafting: templated (demo / no-key fallback) ----------------------------------------
# These run only with no LLM key. They CAN'T reference a specific detail (that's the live
# prompt's job and the whole point of --live), so they stay short and plainspoken and avoid
# every stock phrase from PROMPT.md §2. Three variants per class, picked deterministically
# by the review text, so a shop's feed of templated replies doesn't read as one copy-paste.
def draft_templated(r: Review, klass: str, shop: dict) -> str:
    name = (shop.get("owner_name") or "").strip()
    who = r.reviewer if r.reviewer and r.reviewer != "a customer" else ""
    nm = f", {who}" if who else ""
    ask = f" and ask for {name}" if name else ""  # only name-drop if we have one (blank in the demo)
    pick = sum(map(ord, r.text)) % 3  # deterministic per review, no per-process salt (bash32-safe)
    variants = {
        "positive": [
            f"Thanks{nm} — really glad we could help. Give us a shout next time you need us.",
            f"Appreciate this{nm}. Glad it went well; that's exactly what we like to hear.",
            f"Thanks{nm}! Good to hear we got you sorted — we're around whenever you need us.",
        ],
        "neutral": [
            f"Thanks for the honest note{nm}. Fair point, and we'll tighten that up. Glad the work itself held up.",
            f"Appreciate the feedback{nm}. You're right that part could've gone smoother, and we're on it.",
            f"Thanks{nm} — noted, and we'll do better on that one. Glad we still got the job done for you.",
        ],
        "negative": [
            f"That's not how we like to leave things{nm}, and I'm sorry. I'd like to hear what happened — give the shop a call{ask}.",
            f"Sorry{nm} — that one's on us, not you. Give the shop a call{ask}; I want to get it sorted.",
            f"This isn't the job we normally do{nm}, and I owe you a call. Reach me at the shop{ask}.",
        ],
    }
    return variants[klass][pick] if klass in variants else ""  # crisis never drafts


# --- Drafting: live LLM (gated on D4 key) ------------------------------------------------
# The register the reply should hit, chosen by class. Kept per-class (not one blob) so each
# call carries only the guidance it needs. Grounded in real review-response research
# (PROMPT.md §2): the whole game is sounding like the owner actually typed it.
_REGISTER = {
    "positive": ("This is a happy review. Keep it brief and warm — two lines is plenty. Echo the ONE "
                 "thing they actually praised, in your own words. A light 'come back anytime' is fine. "
                 "No apology, no call-to-action machinery, no big thank-you speech."),
    "neutral":  ("This is a mostly-fine review with a specific gripe. Thank them, name the exact friction "
                 "they mention, and give one honest line about it. Don't grovel over something small."),
    "negative": ("This is an unhappy customer. Stay calm and own the specific thing that went wrong, in "
                 "plain words. Apologise for what actually happened — not a vague 'experience'. Give them "
                 "a real way to reach you directly. No defensiveness, no excuses, no blaming."),
}


def _system_prompt(klass: str, shop: dict) -> str:
    """Build the drafting system prompt. The design lives in PROMPT.md §2; keep them in sync."""
    owner = (shop.get("owner_name") or "").strip()
    who = f"You are {owner}, owner of" if owner else "You are the owner of"
    sign_line = (f"- Sign with your first name ({owner}) when it fits; skip it on a quick thanks."
                 if owner else
                 "- No owner name was given, so don't sign with a name — just end the reply naturally.")
    return f"""{who} {shop['business_name']} ({shop['niche']}). You're replying to an online review yourself — thumbing it out on your phone between jobs. The next customer will read it.

Write the way you actually talk, not like a business. The single most important thing: work in ONE concrete detail from THIS review — the job, the part, the timing, whatever they mentioned — so it's obvious a real person read it. Never invent a detail that isn't in their review.

{_REGISTER[klass]}

Voice:
- Contractions and plain words (we're, glad, thanks, didn't). Short sentences. Fragments are fine.
- {shop['voice']}
- Read it back in your head — if you wouldn't say it to their face, cut it.
{sign_line}

Never write these — they are exactly what fake / AI replies sound like:
- "we value your feedback", "we appreciate you taking the time", "we're sorry to hear", "we're sorry you feel", "we strive to", "rest assured", "your satisfaction is our priority", "at {shop['business_name']}, we…", "reach out", "moving forward", "we're thrilled / delighted".
- "make it right" as a reflex ending — fixing it is fine, just say it like a person and differently each time.
- essay words: delve, elevate, seamless, foster, testament, journey, streamline.
- the "not just X — it's Y" construction; three-part lists that build to a big finish; more than one dash; any reach for a grand closing line.
- the same shape every time (thank → apologise → reassure → invite). That pattern IS the giveaway. Vary it.

Never cross these (legal):
- Apologise for the experience or the frustration, not for a specific fault you have not confirmed.
- No private details in a public reply — no full name, address, phone, or job/account specifics. Keep it high-level; take specifics offline.
- Never threaten legal action or say you'll get the review removed.
- Never blame the customer, the manufacturer, the equipment, or another company.
- Don't offer refunds or discounts — that's not your call; if they're owed a fix, invite them to talk.

Return ONLY the reply text — nothing else, no quotes, no preamble."""


def draft_live(r: Review, klass: str, shop: dict) -> str:
    try:
        import anthropic
    except ImportError:
        sys.exit("--live needs the `anthropic` package: pip install anthropic")
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        sys.exit("--live needs ANTHROPIC_API_KEY (DECISIONS.md D4 — provision via secrets/ SOPS)")
    # Haiku handles a short warm thank-you; the nuanced ones (neutral gripe, angry) get Sonnet.
    # Cost discipline holds — a Haiku positive is a fraction of a cent (PROMPT.md §3).
    model = "claude-haiku-4-5-20251001" if klass == "positive" else "claude-sonnet-5"
    client = anthropic.Anthropic(api_key=key)
    who = r.reviewer if r.reviewer and r.reviewer != "a customer" else "a customer (no name given)"
    kwargs = dict(
        model=model, max_tokens=220, system=_system_prompt(klass, shop),
        messages=[{"role": "user",
                   "content": f"The review — {r.rating} stars, from {who}:\n\n{r.text}\n\n"
                              f"Write {shop['owner_name']}'s reply."}],
        # Temperature 0.8 for voice variance — at 0.4 every reply came out the same bland shape,
        # and that uniformity is itself an AI tell. Newer models (e.g. Sonnet 5) deprecate the
        # knob and manage sampling themselves, so drop it on the API's say-so rather than guessing.
        temperature=0.8,
    )
    try:
        msg = client.messages.create(**kwargs)
    except anthropic.BadRequestError as e:
        if "temperature" not in str(e):
            raise
        kwargs.pop("temperature", None)
        msg = client.messages.create(**kwargs)
    return msg.content[0].text.strip()


def handle(r: Review, shop: dict, live: bool) -> Handled:
    klass, action, reason = classify(r)
    if klass == "crisis":
        return Handled(r, klass, action, draft=None, reason=reason)
    # In live mode EVERY non-crisis review gets an LLM draft — including positives, so the reply
    # can echo the specific thing they praised (a templated thank-you can't, and that generic
    # warmth is the AI tell). Positives run on cheap Haiku, so cost discipline holds (PROMPT.md §3).
    if live:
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
    print("Nothing risky auto-posted. In production (--live) every non-crisis review is drafted by the "
          "LLM, working in a specific detail from the review — these templates are just the no-key fallback.")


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
