#!/usr/bin/env python3
"""ReplyQuill — $1 deposit counter (the M1 go/no-go gauge).

Counts paid $1 deposits from Stripe so you can read the distribution test's signal without
living in the dashboard. Stdlib only (urllib) — no `stripe` package, no other deps.

The metric is **completed Checkout Sessions of $1** (`payment_status == "paid"`, `amount_total
== 100`) — i.e. people who actually paid the deposit through the payment link.

Usage:
    export STRIPE_API_KEY='rk_live_...'          # a RESTRICTED, read-only key (see below)
    python3 ops/deposit_counter.py               # -> count + go/no-go band
    python3 ops/deposit_counter.py --list        # also list each deposit (date, email) to follow up
    python3 ops/deposit_counter.py --selftest     # offline logic check, no key/network

Key hygiene (important):
    Use a **restricted** key (`rk_live_...`) with READ-ONLY access to Checkout Sessions, NOT
    your secret key (`sk_live_...`). Create it at Stripe → Developers → API keys → Restricted.
    Store it in ~/.devswarm/creds/stripe.env (chmod 600, single-quoted), outside the repo:
        STRIPE_API_KEY='rk_live_...'
    then `set -a; . ~/.devswarm/creds/stripe.env; set +a` before running. Never commit or paste it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

DEPOSIT_CENTS = 100  # the $1 deposit, in cents (USD)
API = "https://api.stripe.com/v1/checkout/sessions"


# --- Pure logic (unit-tested offline) ----------------------------------------------------
def count_deposits(sessions: list, cents: int = DEPOSIT_CENTS) -> int:
    """A deposit = a Checkout Session that was actually paid for the deposit amount."""
    return sum(1 for s in sessions
               if s.get("payment_status") == "paid" and s.get("amount_total") == cents)


def fetch_all(fetch_page) -> list:
    """Follow Stripe list pagination. `fetch_page(starting_after)` returns a Stripe list dict
    ({"data": [...], "has_more": bool}). Injected so the loop is testable without the network."""
    out: list = []
    after = None
    while True:
        page = fetch_page(after)
        data = page.get("data", [])
        out.extend(data)
        if not page.get("has_more") or not data:
            break
        after = data[-1]["id"]
    return out


def go_no_go(n: int) -> tuple[str, str]:
    """The M1 bands (M1-DISTRIBUTION-TEST.md), read against ~2 weeks / $100-200 of traffic."""
    if n >= 10:
        return ("VALIDATED", "Real demand — build the MVP; take deposits to first paid month.")
    if n >= 3:
        return ("WARM", "Message/price close — iterate copy/price once and re-run.")
    if n >= 1:
        return ("EARLY", "A signal, not a verdict yet — keep driving traffic through the window.")
    return ("NONE YET", "No deposits — keep driving traffic; if it stays here, the niche/message is off.")


# --- Live Stripe fetch -------------------------------------------------------------------
def _stripe_fetcher(key: str):
    def _f(starting_after):
        url = f"{API}?limit=100" + (f"&starting_after={starting_after}" if starting_after else "")
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    return _f


def _fmt_when(unix: int) -> str:
    # Stamp without Date.now: just format the epoch the API gave us.
    import datetime
    return datetime.datetime.utcfromtimestamp(int(unix)).strftime("%Y-%m-%d %H:%M UTC")


def run(key: str, show_list: bool) -> int:
    if key.startswith("sk_"):
        print("WARNING: that's a SECRET key (sk_…). Use a RESTRICTED read-only key (rk_…) instead —"
              " this tool only needs to read Checkout Sessions.\n", file=sys.stderr)
    try:
        sessions = fetch_all(_stripe_fetcher(key))
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            sys.exit("Stripe rejected the key (401/403). Is STRIPE_API_KEY a valid key with "
                     "read access to Checkout Sessions?")
        raise
    paid = [s for s in sessions
            if s.get("payment_status") == "paid" and s.get("amount_total") == DEPOSIT_CENTS]
    n = len(paid)
    band, advice = go_no_go(n)
    print(f"\n  ReplyQuill $1 deposits: {n}")
    print(f"  Go/no-go: {band} — {advice}")
    print(f"  (bands: >=10 build · 3-9 iterate · 0-2 switch niche — read after ~2 weeks / $100-200)\n")
    if show_list and paid:
        print("  Depositors (for your follow-up email):")
        for s in sorted(paid, key=lambda s: s.get("created", 0)):
            cd = s.get("customer_details") or {}
            print(f"    {_fmt_when(s.get('created', 0))}  {cd.get('email', '(no email)'):32} {cd.get('name', '')}")
        print()
    return n


# --- Offline selftest --------------------------------------------------------------------
def selftest() -> int:
    fails = []

    def check(name, cond):
        print(f"  {'ok  ' if cond else 'FAIL'} {name}")
        if not cond:
            fails.append(name)

    sess = [
        {"id": "cs_1", "payment_status": "paid", "amount_total": 100},
        {"id": "cs_2", "payment_status": "paid", "amount_total": 100},
        {"id": "cs_3", "payment_status": "unpaid", "amount_total": 100},   # abandoned
        {"id": "cs_4", "payment_status": "paid", "amount_total": 9900},    # a different product
        {"id": "cs_5", "payment_status": "no_payment_required", "amount_total": 0},
    ]
    check("counts only paid $1 sessions", count_deposits(sess) == 2)
    check("ignores unpaid / other amounts / free", count_deposits(sess) == 2)
    check("empty -> 0", count_deposits([]) == 0)

    # Pagination: three pages of two, has_more until the last.
    pages = [
        {"data": [{"id": "a", "payment_status": "paid", "amount_total": 100},
                  {"id": "b", "payment_status": "paid", "amount_total": 100}], "has_more": True},
        {"data": [{"id": "c", "payment_status": "unpaid", "amount_total": 100},
                  {"id": "d", "payment_status": "paid", "amount_total": 100}], "has_more": True},
        {"data": [{"id": "e", "payment_status": "paid", "amount_total": 100}], "has_more": False},
    ]
    seen = []

    def fake(after):
        # after is the last id of the previous page; map to the next page in sequence
        idx = 0 if after is None else {"b": 1, "d": 2}[after]
        seen.append(after)
        return pages[idx]

    allrows = fetch_all(fake)
    check("pagination walks every page", len(allrows) == 5)
    check("pagination passes starting_after correctly", seen == [None, "b", "d"])
    check("count across pages is right", count_deposits(allrows) == 4)

    single = fetch_all(lambda a: {"data": [{"id": "x", "payment_status": "paid", "amount_total": 100}],
                                  "has_more": False})
    check("single page (has_more false) stops", len(single) == 1)
    check("has_more true but empty data stops (no infinite loop)",
          fetch_all(lambda a: {"data": [], "has_more": True}) == [])

    check("go/no-go: >=10 validated", go_no_go(10)[0] == "VALIDATED" and go_no_go(25)[0] == "VALIDATED")
    check("go/no-go: 3-9 warm", go_no_go(3)[0] == "WARM" and go_no_go(9)[0] == "WARM")
    check("go/no-go: 1-2 early", go_no_go(1)[0] == "EARLY" and go_no_go(2)[0] == "EARLY")
    check("go/no-go: 0 none-yet", go_no_go(0)[0] == "NONE YET")

    print(f"\n{'ALL PASS' if not fails else f'{len(fails)} FAILED'} — offline, no Stripe call")
    return 1 if fails else 0


def main() -> None:
    ap = argparse.ArgumentParser(description="ReplyQuill $1 deposit counter (Q0252 M1 gauge)")
    ap.add_argument("--list", action="store_true", help="list each depositor (date, email) for follow-up")
    ap.add_argument("--selftest", action="store_true", help="offline logic check — no key, no network")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(selftest())
    key = os.environ.get("STRIPE_API_KEY", "").strip()
    if not key:
        sys.exit("Set STRIPE_API_KEY (a restricted, read-only rk_live_… key). See the header of "
                 "this file, or ops/README.md, for how to create and store it.")
    run(key, args.list)


if __name__ == "__main__":
    main()
