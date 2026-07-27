#!/usr/bin/env python3
"""ReplyQuill lead-magnet demo — pure logic core (Q0252).

The top of the funnel (SPEC.md): a visitor pastes their business name + a few of their
own reviews and instantly sees ReplyQuill draft on-brand replies to them, plus a
"rating gap" line. It is the product demo AND the list-builder, delivered before we ask
for the $1 deposit.

This module is PURE (no I/O, no network, no server) so it is trivially testable and any
host — the stdlib server in demo_app.py, or a serverless function later — just calls
`run_demo()`. It reuses the SAME engine as the paid product (`review-response-agent/reply.py`)
verbatim: there is no second implementation of the classification or drafting logic, so the
demo shows exactly the work the buyer would pay for.

Offline by default (templated drafts, zero LLM calls). `live=True` routes through the real
Anthropic API via the engine's own `draft_live` — gated on DECISIONS.md D4 keys.
"""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

# --- Reuse the real product engine verbatim (no forked logic) ----------------------------
_ENGINE_DIR = Path(__file__).resolve().parent.parent / "review-response-agent"
if str(_ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(_ENGINE_DIR))
import reply as engine  # noqa: E402  (Review, classify, handle, DEFAULT_SHOP, ICON)

# --- Cost / abuse guardrails (STRATEGY.md §5: per-session cost is a first-class limit) ----
MAX_REVIEWS_PARSED = 10      # never process more than this from one paste — bounds LLM spend
DEFAULT_SHOW = 3             # SPEC: show 3 drafts inline, email the full set
BENCHMARK_RATING = 4.8       # "top-rated shop in your area" — illustrative in the paste-in MVP
                             #  (upgrades to a real per-zip competitor pull once the API lands)

# A leading rating on a pasted line: "5 stars", "5★", "[5]", "5/5", "★★★★★", or a bare "5 ".
_STAR_GLYPHS = "★☆*"
_RATING_RE = re.compile(
    r"^\s*(?:\[)?\s*([1-5])\s*(?:\])?\s*(?:/\s*5)?\s*(?:stars?|★|☆|\*)*\s*[:\-–—]?\s*",
    re.IGNORECASE,
)
_GLYPH_RE = re.compile(r"^\s*([★☆*]{1,5})\s*[:\-–—]?\s*")
# Optional trailing reviewer attribution: "— Dana", "- Dana", "~Dana".
_WHO_RE = re.compile(r"\s*[—\-~]\s*([A-Z][\w'.\- ]{0,30})\s*$")


@dataclass
class DemoResult:
    business_name: str
    city: str
    shown: list = field(default_factory=list)   # list[engine.Handled], capped to `show`
    total_parsed: int = 0
    avg_rating: float | None = None
    benchmark: float = BENCHMARK_RATING
    gap: float | None = None
    unanswered: int = 0
    error: str | None = None


def _parse_one(block: str) -> engine.Review | None:
    """Parse a single review block: optional leading rating, body, optional '— Name'."""
    text = block.strip()
    if not text:
        return None
    rating = None
    m = _RATING_RE.match(text)
    if m:
        rating = int(m.group(1))
        text = text[m.end():].strip()
    else:
        g = _GLYPH_RE.match(text)
        if g:
            rating = sum(1 for c in g.group(1) if c == "★") or len(g.group(1))
            rating = max(1, min(5, rating))
            text = text[g.end():].strip()
    reviewer = "a customer"
    w = _WHO_RE.search(text)
    if w:
        reviewer = w.group(1).strip()
        text = text[: w.start()].strip()
    if not text:
        return None
    # No leading rating given → assume a middling 3 so keyword signals still route it.
    return engine.Review(rating if rating is not None else 3, text, reviewer)


def parse_reviews(raw: str) -> list[engine.Review]:
    """Split pasted text into reviews. Blocks are separated by blank lines; a single-line
    paste with several reviews falls back to one-review-per-line."""
    raw = (raw or "").strip()
    if not raw:
        return []
    blocks = re.split(r"\n\s*\n", raw)
    if len(blocks) == 1:
        blocks = [ln for ln in raw.splitlines() if ln.strip()]
    reviews = []
    for b in blocks:
        r = _parse_one(b)
        if r is not None:
            reviews.append(r)
        if len(reviews) >= MAX_REVIEWS_PARSED:
            break
    return reviews


# Map a visitor's business type to a plausible brand voice, so a salon's drafts don't inherit
# the blue-collar HVAC sample voice. Keyword-matched; a neutral default covers anything else.
_VOICE_BY_KEYWORD = [
    (("hvac", "plumb", "electric", "roof", "contractor", "handyman", "landscap", "pest",
      "garage", "appliance", "construction", "remodel", "trades", "cleaning", "moving"),
     "warm, plainspoken, a little blue-collar; talks like a real tradesperson, no corporate filler"),
    (("real estate", "realtor", "realty", "broker", "mortgage", "loan"),
     "warm and professional, relationship-first; personable, never stiff or salesy"),
    (("salon", "spa", "barber", "beauty", "nail", "hair", "aesthetic", "lash", "med spa", "medspa"),
     "friendly, upbeat and welcoming; a warm personal touch"),
    (("restaurant", "cafe", "coffee", "bar", "grill", "diner", "bakery", "food", "catering", "pizzeria"),
     "warm, genuine and hospitable; sounds like a host who loves their regulars"),
    (("dentist", "dental", "clinic", "medical", "chiro", "physical therapy", "vet", "orthodont", "therapy"),
     "warm, reassuring and professional; caring without being clinical"),
    (("auto", "mechanic", "tire", "detailing", "body shop", "collision"),
     "straight-talking and honest; no-nonsense, treats you like a neighbor"),
]
_DEFAULT_VOICE = "warm, plainspoken and genuine; sounds like a real owner, no corporate filler"


def _voice_for(niche: str) -> str:
    """Pick a brand voice from the business type. Neutral default for anything unrecognised."""
    low = (niche or "").lower()
    for keys, voice in _VOICE_BY_KEYWORD:
        if any(k in low for k in keys):
            return voice
    return _DEFAULT_VOICE


def run_demo(
    business_name: str,
    city: str,
    reviews_raw: str,
    *,
    owner_name: str = "",
    niche: str = "",
    show: int = DEFAULT_SHOW,
    live: bool = False,
    shop_overrides: dict | None = None,
    benchmark: float = BENCHMARK_RATING,
) -> DemoResult:
    """Run the visitor's pasted reviews through the real engine and compute the rating gap."""
    business_name = (business_name or "your business").strip()
    city = (city or "").strip()
    reviews = parse_reviews(reviews_raw)
    if not reviews:
        return DemoResult(business_name, city, error="Paste at least one review to see a draft.")

    # Personalise from what the visitor gave, so drafts sound like THEIR business — not the
    # built-in "Mike / HVAC" sample. Blank fields fall back to neutral (no signature name,
    # generic local-business voice), never to the sample owner.
    shop = dict(engine.DEFAULT_SHOP)
    shop["business_name"] = business_name
    shop["owner_name"] = (owner_name or "").strip()
    shop["niche"] = (niche or "").strip() or "local business"
    shop["voice"] = _voice_for(shop["niche"])
    if shop_overrides:
        shop.update(shop_overrides)

    handled = [engine.handle(r, shop, live=live) for r in reviews]

    rated = [h.review.rating for h in handled]
    avg = round(sum(rated) / len(rated), 1) if rated else None
    gap = round(benchmark - avg, 1) if avg is not None else None
    # "Unanswered" = everything that is NOT a clean auto-post positive: the reviews that
    # actually need attention (the pitch is that these are what silently cost you customers).
    unanswered = sum(1 for h in handled if h.action != "auto-post" or h.klass != "positive")

    # Show a representative mix, not just the first N: prioritise the ones that need a human's
    # eye (crisis, then negative, then neutral) so the demo leads with the scary/valuable cases.
    order = {"flag-red": 0, "escalate": 1, "auto-post": 2}
    ranked = sorted(handled, key=lambda h: (order.get(h.action, 3), -h.review.rating))
    shown = ranked[: max(1, show)]

    return DemoResult(
        business_name=business_name,
        city=city,
        shown=shown,
        total_parsed=len(handled),
        avg_rating=avg,
        benchmark=benchmark,
        gap=gap,
        unanswered=unanswered,
    )


def gap_line(res: DemoResult) -> str:
    """The one-sentence 'rating gap' hook (SPEC: creates the itch to act today)."""
    where = f" in {res.city}" if res.city else ""
    if res.avg_rating is None:
        return ""
    if res.gap is not None and res.gap > 0:
        return (f"From what you pasted, {res.business_name} averages {res.avg_rating}★. "
                f"Top-rated shops{where} sit around {res.benchmark}★ — and they answer every "
                f"review. You have {res.unanswered} here that need a reply.")
    return (f"{res.business_name} is already at {res.avg_rating}★ — strong. The shops that "
            f"stay there answer every review; you have {res.unanswered} here worth a reply.")


if __name__ == "__main__":  # tiny offline smoke when run directly
    demo = run_demo(
        "Blue Ridge Heating & Air", "Asheville NC",
        "5 stars — Same day AC fix, fair price, super polite. Highly recommend! — Dana\n\n"
        "2 stars Tech was rude and left a mess. Won't call back. — Sam\n\n"
        "1 They damaged my floor and won't return calls. Talking to my lawyer. — Jordan",
    )
    print(gap_line(demo), "\n")
    for h in demo.shown:
        print(f"[{h.review.rating}★] {h.review.reviewer}: {h.review.text}")
        print(f"   -> {h.klass.upper()} / {engine.ICON[h.action]}")
        print(f"   reply: {h.draft or '(none — you handle this one personally)'}\n")
