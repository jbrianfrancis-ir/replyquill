#!/usr/bin/env python3
"""ReplyQuill — local prospect finder (the direct-outreach sourcing engine).

Finds local businesses in given ZIP(s), pulls their Google reviews, and surfaces the ones
with **unanswered** reviews (especially negatives) — the exact wedge for direct outreach
(channels/direct-outreach.md). Stdlib only (urllib); no scraping of our own.

Why an API and not a browser: logged-out browser automation gets Google's throttled
"limited view" with no reviews, and the official Google Places API does not expose owner
responses (so it can't tell answered from unanswered). A purpose-built Google Maps reviews
API does both. This tool targets **SerpApi** (free tier ~100 searches/mo, returns each
review's `response` = the owner reply). Get a key at serpapi.com, then:

    printf "SERPAPI_KEY='...'\n" > ~/.devswarm/creds/serpapi.env && chmod 600 ~/.devswarm/creds/serpapi.env
    set -a; . ~/.devswarm/creds/serpapi.env; set +a
    python3 ops/find_prospects.py --zip 30024 30041 --categories hvac plumber electrician roofing

Each search costs 1 SerpApi query (one per category×zip, plus one per business whose reviews
we pull). --max-businesses caps that. --selftest runs offline with no key.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request

SERP = "https://serpapi.com/search.json"


# --- Pure logic (unit-tested offline) ----------------------------------------------------
def is_unanswered(review: dict) -> bool:
    """A review is unanswered when the owner has not posted a response to it."""
    resp = review.get("response")
    return not (isinstance(resp, dict) and (resp.get("snippet") or resp.get("date")))


def pick_outreach_review(reviews: list) -> dict | None:
    """Choose the best review to lead an outreach email with: an UNANSWERED one, negatives
    first (lowest rating), then most recent. Returns None if every review is already answered."""
    unanswered = [r for r in reviews if is_unanswered(r)]
    if not unanswered:
        return None
    # rating asc (negatives first); within a rating, keep input order (SerpApi returns newest-ish first)
    return sorted(unanswered, key=lambda r: (r.get("rating") if isinstance(r.get("rating"), (int, float)) else 5))[0]


def score_prospect(biz: dict, reviews: list) -> tuple:
    """Rank prospects: has an unanswered negative? how many unanswered? review volume?
    Higher tuple sorts first (we negate for ascending sort keys)."""
    unanswered = [r for r in reviews if is_unanswered(r)]
    neg_unanswered = [r for r in unanswered if (r.get("rating") or 5) <= 3]
    return (len(neg_unanswered), len(unanswered), biz.get("reviews") or 0)


# --- Live fetch (SerpApi) ----------------------------------------------------------------
def _get(params: dict, fetch) -> dict:
    return fetch(params)


def _http_fetch(key: str):
    def _f(params: dict) -> dict:
        q = dict(params); q["api_key"] = key
        url = SERP + "?" + urllib.parse.urlencode(q)
        with urllib.request.urlopen(url, timeout=40) as r:
            return json.load(r)
    return _f


def search_businesses(fetch, category: str, zip_code: str) -> list:
    data = _get({"engine": "google_maps", "type": "search", "q": f"{category} {zip_code}",
                 "hl": "en"}, fetch)
    out = []
    for b in data.get("local_results", []) or []:
        out.append({
            "data_id": b.get("data_id"), "title": b.get("title"), "type": b.get("type"),
            "rating": b.get("rating"), "reviews": b.get("reviews"),
            "address": b.get("address"), "phone": b.get("phone"), "website": b.get("website"),
            "zip": zip_code, "category": category,
        })
    return out


def fetch_reviews(fetch, data_id: str) -> list:
    data = _get({"engine": "google_maps_reviews", "data_id": data_id, "hl": "en"}, fetch)
    return data.get("reviews", []) or []


def run(fetch, zips: list, categories: list, max_biz: int, do_draft: bool) -> dict:
    seen, businesses, searches = set(), [], 0
    for z in zips:
        for c in categories:
            for b in search_businesses(fetch, c, z):
                searches += 1
                if b["data_id"] and b["data_id"] not in seen and b.get("reviews"):
                    seen.add(b["data_id"]); businesses.append(b)
            searches += 0  # one search per category×zip already counted per-business loop entry
    # one search per category×zip (not per business) — correct the count
    searches = len(zips) * len(categories)

    prospects = []
    for b in businesses[:max_biz]:
        reviews = fetch_reviews(fetch, b["data_id"]); searches += 1
        lead = pick_outreach_review(reviews)
        if lead is None:
            continue  # they answer everything — not a prospect
        b_out = dict(b)
        b_out["unanswered_count"] = sum(1 for r in reviews if is_unanswered(r))
        b_out["lead_review"] = {
            "rating": lead.get("rating"),
            "author": (lead.get("user") or {}).get("name") or lead.get("author") or "a customer",
            "date": lead.get("date") or lead.get("iso_date"),
            "text": lead.get("snippet") or lead.get("text") or "",
        }
        b_out["_score"] = score_prospect(b, reviews)
        if do_draft and b_out["lead_review"]["text"]:
            b_out["drafted_reply"] = _draft(b_out)
        prospects.append(b_out)

    prospects.sort(key=lambda p: p["_score"], reverse=True)
    for p in prospects:
        p.pop("_score", None)
    return {"searches_used": searches, "prospects": prospects}


def _draft(prospect: dict) -> str:
    """Draft a reply for the lead review using the real product engine (reply.py --live)."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "review-response-agent"))
    import reply as engine  # noqa: E402
    lr = prospect["lead_review"]
    shop = dict(engine.DEFAULT_SHOP)
    shop["business_name"] = prospect.get("title") or "your business"
    shop["niche"] = prospect.get("type") or prospect.get("category") or "local business"
    shop["owner_name"] = ""  # unknown at prospecting time; the email fills the owner name
    r = engine.Review(int(lr["rating"] or 3), lr["text"], lr["author"])
    try:
        return engine.handle(r, shop, live=True).draft or ""
    except Exception as e:  # never let a draft failure sink the whole run
        return f"(draft unavailable: {type(e).__name__})"


def render(result: dict) -> str:
    lines = [f"\nReplyQuill prospects — {len(result['prospects'])} with unanswered reviews "
             f"({result['searches_used']} SerpApi searches used)\n" + "=" * 72]
    for p in result["prospects"]:
        lr = p["lead_review"]
        lines.append(f"\n{p['title']}  ·  {p.get('rating','?')}★ ({p.get('reviews','?')} reviews)  "
                     f"·  {p['unanswered_count']} unanswered")
        lines.append(f"  {p.get('category')}/{p.get('zip')}  ·  {p.get('phone') or 'no phone'}  "
                     f"·  {p.get('website') or 'no site'}")
        lines.append(f"  LEAD REVIEW [{lr['rating']}★ {lr['author']}, {lr.get('date','')}]: "
                     f"\"{(lr['text'] or '')[:180]}\"")
        if p.get("drafted_reply"):
            lines.append(f"  DRAFT: \"{p['drafted_reply']}\"")
    lines.append("")
    return "\n".join(lines)


# --- Offline selftest --------------------------------------------------------------------
def selftest() -> int:
    fails = []

    def check(name, cond):
        print(f"  {'ok  ' if cond else 'FAIL'} {name}")
        if not cond:
            fails.append(name)

    ans = {"rating": 5, "snippet": "great", "response": {"snippet": "thanks!", "date": "a week ago"}}
    unans_neg = {"rating": 2, "snippet": "late and rude", "user": {"name": "Sam"}}
    unans_pos = {"rating": 5, "snippet": "loved it", "user": {"name": "Ana"}}
    unans_null = {"rating": 1, "snippet": "no show", "response": None, "user": {"name": "Dee"}}

    check("answered review -> not unanswered", not is_unanswered(ans))
    check("no response key -> unanswered", is_unanswered(unans_neg))
    check("response: null -> unanswered", is_unanswered(unans_null))
    check("empty response dict -> unanswered", is_unanswered({"rating": 3, "response": {}}))

    check("pick leads with the lowest-rated unanswered (negative first)",
          pick_outreach_review([ans, unans_pos, unans_neg])["user"]["name"] == "Sam")
    check("pick returns None when all answered", pick_outreach_review([ans]) is None)
    check("pick falls to positive unanswered when no negatives",
          pick_outreach_review([ans, unans_pos])["user"]["name"] == "Ana")

    # scoring: a shop with an unanswered negative outranks one with only answered/positive
    hot = score_prospect({"reviews": 40}, [unans_neg, ans])
    cold = score_prospect({"reviews": 200}, [ans, unans_pos])
    check("unanswered-negative outranks high-volume-but-answered", hot > cold)

    # end-to-end with an injected fetch (no network): search -> reviews -> report
    pages = {
        ("google_maps", "hvac 30024"): {"local_results": [
            {"data_id": "A", "title": "Cool Air Co", "type": "HVAC contractor", "rating": 4.1,
             "reviews": 52, "phone": "770-555-0100", "website": "coolair.example"},
            {"data_id": "B", "title": "Perfect Shop", "type": "HVAC contractor", "rating": 5.0,
             "reviews": 12, "phone": "770-555-0200", "website": "perfect.example"},
        ]},
        ("reviews", "A"): {"reviews": [unans_neg, ans]},
        ("reviews", "B"): {"reviews": [ans]},  # answers everything -> filtered out
    }

    def fake(params):
        if params["engine"] == "google_maps":
            return pages[("google_maps", params["q"])]
        return pages[("reviews", params["data_id"])]

    res = run(fake, ["30024"], ["hvac"], max_biz=10, do_draft=False)
    names = [p["title"] for p in res["prospects"]]
    check("end-to-end surfaces the shop with an unanswered review", "Cool Air Co" in names)
    check("end-to-end drops the shop that answers everything", "Perfect Shop" not in names)
    check("lead review is the unanswered negative", res["prospects"][0]["lead_review"]["author"] == "Sam")
    check("search count = category×zip + businesses reviewed", res["searches_used"] == 1 + 2)
    check("render produces a report", "Cool Air Co" in render(res) and "LEAD REVIEW" in render(res))

    print(f"\n{'ALL PASS' if not fails else f'{len(fails)} FAILED'} — offline, no SerpApi call")
    return 1 if fails else 0


def main() -> None:
    ap = argparse.ArgumentParser(description="ReplyQuill local prospect finder (Q0252 direct outreach)")
    ap.add_argument("--zip", nargs="+", help="ZIP code(s), e.g. --zip 30024 30041")
    ap.add_argument("--categories", nargs="+",
                    default=["hvac", "plumber", "electrician", "roofing"], help="business categories")
    ap.add_argument("--max-businesses", type=int, default=25, help="cap reviews-fetches (bounds SerpApi cost)")
    ap.add_argument("--draft", action="store_true", help="also draft a reply for each lead review (needs ANTHROPIC_API_KEY)")
    ap.add_argument("--json", action="store_true", help="emit JSON instead of the text report")
    ap.add_argument("--selftest", action="store_true", help="offline logic check (no key, no network)")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(selftest())
    if not args.zip:
        sys.exit("--zip is required (e.g. --zip 30024 30041). Use --selftest for the offline check.")
    key = os.environ.get("SERPAPI_KEY", "").strip()
    if not key:
        sys.exit("Set SERPAPI_KEY (free at serpapi.com). See this file's header / ops/README.md.")
    result = run(_http_fetch(key), args.zip, args.categories, args.max_businesses, args.draft)
    print(json.dumps(result, indent=2) if args.json else render(result))


if __name__ == "__main__":
    main()
