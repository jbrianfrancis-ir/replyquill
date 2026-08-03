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
