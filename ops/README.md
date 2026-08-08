# ops — running the M1 test

## `find_prospects.py` — the direct-outreach sourcing engine

Finds local businesses in given ZIP(s), pulls their Google reviews, and surfaces the ones with
**unanswered** reviews (negatives first) — the target list for `channels/direct-outreach.md`.

```bash
python3 ops/find_prospects.py --zip 30024 30041 --categories hvac plumber electrician roofing
python3 ops/find_prospects.py --zip 30024 --draft      # also drafts a reply for each lead review
python3 ops/find_prospects.py --selftest               # offline logic check (no key/network)
```

**Why a paid-tier API, not a scraper:** logged-out browser automation only gets Google's throttled
"limited view" (no reviews), and the official Google Places API doesn't expose owner responses — so
neither can tell *answered* from *unanswered*. **SerpApi** does both, on a free tier that's plenty
for a local test.

### The key (free, ~2 min)
1. Sign up at **serpapi.com** → copy your API key (free plan ≈ 100 searches/month).
2. Store it outside the repo:
   ```bash
   printf "SERPAPI_KEY='...'\n" > ~/.devswarm/creds/serpapi.env
   chmod 600 ~/.devswarm/creds/serpapi.env
   ```
3. Load + run:
   ```bash
   set -a; . ~/.devswarm/creds/serpapi.env; set +a
   python3 ops/find_prospects.py --zip 30024 30041
   ```

Cost is 1 search per category×ZIP plus 1 per business whose reviews it pulls; `--max-businesses`
caps it. Output is a ranked list of shops + their best unanswered review — feed each into the demo
(or `--draft`) to fill the outreach email. Never commit the key.

## `deposit_counter.py` — the $1 deposit gauge

Counts paid $1 deposits from Stripe so you can read the go/no-go signal without living in the
dashboard. Stdlib only (no `stripe` package). The metric is completed Checkout Sessions of $1.

```bash
python3 ops/deposit_counter.py            # count + go/no-go band
python3 ops/deposit_counter.py --list     # also list each depositor (date, email) to follow up
python3 ops/deposit_counter.py --selftest # offline logic check (no key, no network)
```

### The Stripe key (read-only — do this once)

Use a **restricted** key, not your secret key, so this tool (and its on-disk copy) can only read:

1. Stripe → **Developers → API keys → Create restricted key**.
2. Give it **read** access to **Checkout Sessions** (everything else "None"). Name it `replyquill-deposit-counter`.
3. Copy the `rk_live_…` value into a creds file **outside the repo**, locked down:
   ```bash
   printf "STRIPE_API_KEY='rk_live_...'\n" > ~/.devswarm/creds/stripe.env
   chmod 600 ~/.devswarm/creds/stripe.env
   ```
4. Load it before running:
   ```bash
   set -a; . ~/.devswarm/creds/stripe.env; set +a
   python3 ops/deposit_counter.py
   ```

**Never** commit the key, paste it in chat, or use your `sk_live_…` secret key here (the tool warns
if you do). The go/no-go bands: **≥10 = build the MVP · 3–9 = iterate once · 0–2 = switch niche**,
read after ~2 weeks / $100–200 of traffic (`ventures/newco/M1-DISTRIBUTION-TEST.md` in DevSwarm).

## What the demo can cost — the ceiling, before you buy a click

`ops/` reads the RESULT of the M1 test; this is the bill the test can run up while producing it.
Both numbers below come from `ventures/newco/probes/` in DevSwarm and are re-derived there, not
retyped here — check them with `throughput-probe.py --cost` and `cost-note-probe.py --note`.

**The ceiling the live limiter permits.** `demo_app` rate-limits 8 submissions / 60 s and
`demo_core.MAX_REVIEWS_PARSED` is 10, and the service drafts **every parsed review** before it
truncates to the 3 cards it shows — so 8 x 10 = **80 drafts/min = 115,200/day**, of which 70%
are never displayed. At ~606 input + <=220 output tokens per draft:

| model | per draft | per day at the ceiling | per 30d |
|---|---|---|---|
| Haiku 4.5 (positives) | $0.00171 | ~$197 | ~$5,896 |
| Sonnet 5 (to 2026-08-31) | $0.00341 | ~$393 | ~$11,792 |
| Sonnet 5 (from 2026-09-01) | $0.00512 | ~$590 | ~$17,688 |

**D3's approved envelope is $500-1000 per MONTH. Every row passes it in days.** This is a
ceiling, not a forecast — it needs someone to actually send that traffic — but nothing in the
deployed code stops them, and the limiter is one global bucket rather than per-visitor. The
daily draft cap that bounds it is written and **not applied**:
`ventures/newco/patches/2026-08-04-demo-throttle-budget-and-throttled-cta.patch`. Land it before
Channel B spends a dollar.

**One run of the quality probe.** `tier-quality-probe.py` is the only tool here that spends
money on purpose: 12 submissions x 6 reviews = 72 parsed, minus the ones the crisis gate skips
(it returns early with no draft) = **70-71 billed drafts**, ~$0.24 on Sonnet 5. It is 70 while
the substring crisis gate is live and 71 once the word-boundary patch lands, because one of the
two it skips today is a false positive that patch removes. It also eats 12 of the demo's
8-per-60s global allowance, and a throttled visitor gets a 429 page with **no**
`buy.stripe.com` link -- so do not run it while Channel B is spending.
