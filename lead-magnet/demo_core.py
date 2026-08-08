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
# Real pastes don't put the rating first. Two more positions, both requiring the WORD "star(s)"
# (or a glyph run) so a bare numeral in the prose — "paid 3 times", "waited 2 hours" — can never
# be mistaken for a rating. Under-reading is safe now; over-reading is not.
_WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
#   leading, spelled out: "Two stars. Booked a 9am window…"
_WORD_LEAD_RE = re.compile(
    r"^\s*(one|two|three|four|five)\s*(?:/\s*5)?\s+stars?\b\s*[.:!\-–—]*\s*", re.IGNORECASE)
#   trailing: "…didn't upsell me. 5 stars." / "…5/5 stars!" / "…Two stars."
_RATING_TRAIL_RE = re.compile(
    r"[\s.,;:!?—\-–]\s*(?:\[)?\s*(?:([1-5])|(one|two|three|four|five))\s*(?:\])?\s*"
    r"(?:/\s*5)?\s*stars?\s*[.!\s]*$", re.IGNORECASE)
#   trailing glyph run: "…super polite ★★★★★"
_GLYPH_TRAIL_RE = re.compile(r"[\s.,;:!?—\-–]\s*([★☆]{1,5})\s*[.!\s]*$")
# A separator-only line ("---", "===", "***", "• • •") is punctuation, not a review. Left in,
# it parses as a rating-less block and becomes a phantom review with a drafted public reply.
_SEPARATOR_RE = re.compile(r"^[\s\-=_*~·•—–+#.]{2,}$")
# Optional trailing reviewer attribution: "— Dana", "- Dana", "~Dana".
_WHO_RE = re.compile(r"\s*[—\-~]\s*([A-Z][\w'.\- ]{0,30})\s*$")


@dataclass
class DemoResult:
    business_name: str
    city: str
    shown: list = field(default_factory=list)   # list[engine.Handled], capped to `show`
    total_parsed: int = 0
    unrated: int = 0                            # parsed reviews whose rating we could NOT read
    avg_rating: float | None = None             # over the rated ones ONLY (None = none readable)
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
    if rating is None:
        w = _WORD_LEAD_RE.match(text)
        if w:
            rating = _WORD_NUM[w.group(1).lower()]
            text = text[w.end():].strip()
    reviewer = "a customer"
    w = _WHO_RE.search(text)
    if w:
        reviewer = w.group(1).strip()
        text = text[: w.start()].strip()
    # Trailing rating LAST — the attribution has to come off first, or "… 5 stars. — Dana"
    # has no rating at the end of the string to find.
    if rating is None:
        t = _RATING_TRAIL_RE.search(text)
        if t:
            rating = int(t.group(1)) if t.group(1) else _WORD_NUM[t.group(2).lower()]
            text = text[: t.start()].strip()
        else:
            tg = _GLYPH_TRAIL_RE.search(text)
            if tg:
                rating = max(1, min(5, sum(1 for c in tg.group(1) if c == "★") or len(tg.group(1))))
                text = text[: tg.start()].strip()
    if not text:
        return None
    # No rating found in ANY position → `None`, meaning "we did not read one". It is NOT
    # defaulted to 3: a default is indistinguishable downstream from a rating the visitor
    # actually gave, and three consumers (the average, the auto-post gate, the draft prompt)
    # then assert it as fact. classify() escalates a None rather than routing it.
    return engine.Review(rating, text, reviewer)


def parse_reviews(raw: str) -> list[engine.Review]:
    """Split pasted text into reviews. Blocks are separated by blank lines; a single-line
    paste with several reviews falls back to one-review-per-line."""
    raw = (raw or "").strip()
    if not raw:
        return []
    blocks = re.split(r"\n\s*\n", raw)
    if len(blocks) == 1:
        blocks = raw.splitlines()
    # Drop separator-only blocks AFTER the split is decided, so filtering one out can never
    # re-trigger the one-review-per-line fallback and shred a multi-line review.
    blocks = [b for b in blocks if b.strip() and not _SEPARATOR_RE.match(b.strip())]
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

    # A rating we never read is dropped from the average, never averaged in as a 3. Otherwise
    # the hook — the demo's central claim about the visitor's own business — is one default
    # subtracted from one constant.
    rated = [h.review.rating for h in handled if h.review.rating is not None]
    unrated = len(handled) - len(rated)
    avg = round(sum(rated) / len(rated), 1) if rated else None
    gap = round(benchmark - avg, 1) if avg is not None else None
    # "Unanswered" = everything that is NOT a clean auto-post positive: the reviews that
    # actually need attention (the pitch is that these are what silently cost you customers).
    unanswered = sum(1 for h in handled if h.action != "auto-post" or h.klass != "positive")

    # Show a representative mix, not just the first N: prioritise the ones that need a human's
    # eye (crisis, then negative, then neutral) so the demo leads with the scary/valuable cases.
    order = {"flag-red": 0, "escalate": 1, "auto-post": 2}
    ranked = sorted(handled, key=lambda h: (order.get(h.action, 3), -(h.review.rating or 0)))
    shown = ranked[: max(1, show)]

    return DemoResult(
        business_name=business_name,
        city=city,
        shown=shown,
        total_parsed=len(handled),
        unrated=unrated,
        avg_rating=avg,
        benchmark=benchmark,
        gap=gap,
        unanswered=unanswered,
    )


def gap_line(res: DemoResult) -> str:
    """The one-sentence 'rating gap' hook (SPEC: creates the itch to act today)."""
    where = f" in {res.city}" if res.city else ""
    need = "need" if res.unanswered != 1 else "needs"
    # Say what we could not read. Silence here is what let a defaulted 3.0★ be presented as
    # the visitor's own average.
    unread = ""
    if res.unrated:
        unread = (f" ({res.unrated} of the {res.total_parsed} you pasted had no star rating we "
                  f"could read, so they're left out of that average and none of them will post "
                  f"without your OK.)")
    if res.avg_rating is None:
        if not res.total_parsed:
            return ""
        return (f"We couldn't read a star rating on any of the {res.total_parsed} reviews you "
                f"pasted, so there's no average to compare — top-rated shops{where} sit around "
                f"{res.benchmark}★. Drafts are below; none of them post without your OK.")
    if res.gap is not None and res.gap > 0:
        return (f"From what you pasted, {res.business_name} averages {res.avg_rating}★. "
                f"Top-rated shops{where} sit around {res.benchmark}★ — and they answer every "
                f"review. You have {res.unanswered} here that {need} a reply.{unread}")
    return (f"{res.business_name} is already at {res.avg_rating}★ — strong. The shops that "
            f"stay there answer every review; you have {res.unanswered} here worth a reply.{unread}")


if __name__ == "__main__":  # tiny offline smoke when run directly
    demo = run_demo(
        "Blue Ridge Heating & Air", "Asheville NC",
        "5 stars — Same day AC fix, fair price, super polite. Highly recommend! — Dana\n\n"
        "2 stars Tech was rude and left a mess. Won't call back. — Sam\n\n"
        "1 They damaged my floor and won't return calls. Talking to my lawyer. — Jordan",
    )
    print(gap_line(demo), "\n")
    for h in demo.shown:
        stars = f"{h.review.rating}★" if h.review.rating is not None else "unrated"
        print(f"[{stars}] {h.review.reviewer}: {h.review.text}")
        print(f"   -> {h.klass.upper()} / {engine.ICON[h.action]}")
        print(f"   reply: {h.draft or '(none — you handle this one personally)'}\n")
