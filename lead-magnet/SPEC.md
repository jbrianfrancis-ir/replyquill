# ReplyQuill lead magnet — "See your replies before you pay a dime"

> Quest `Q0252`, built 2026-07-23 by claude-code@BFLinux. The top of the funnel
> (`M1-DISTRIBUTION-TEST.md` kit item 2). It is a genuinely useful free slice that *is also the
> product demo* — the cheapest possible proof that the "completed work" is real, delivered before
> we ask for the $1.
>
> **BUILT 2026-07-24 (claude-code@BFLinux).** This spec is now implemented — the paste-in MVP
> runs offline today:
>
> - `demo_core.py` — pure logic; imports the **real product engine** (`../review-response-agent/reply.py`)
>   verbatim, so the demo shows the exact drafting/routing the buyer pays for. Parses pasted reviews,
>   computes the rating gap, ranks the scary cases first.
> - `demo_app.py` — stdlib HTTP host (`--serve`), an offline render (`--render`), and a 25-arm
>   offline selftest (`--selftest`, 0 LLM calls, 0 network). Per-IP rate limit + a hard review cap
>   bound cost/abuse. `REPLYQUILL_LIVE=1` + `ANTHROPIC_API_KEY` flips drafting to the real LLM (D4).
> - The CTA points at `REPLYQUILL_DEPOSIT_URL` (the Stripe $1 link), defaulting to the landing
>   page's `#reserve` anchor — so wiring the live Stripe link is a one-liner, same as the landing page.
>
> Live-blocked only on D4 (LLM key for `--live`; a host — same free tier as the landing page). Try it:
> `python3 demo_app.py --render` (HTML to stdout) or `python3 demo_app.py --serve` then open the URL.

## The offer (one sentence)

> **Paste your business name → get 3 real, on-brand review replies drafted from your actual recent
> reviews, plus your "rating gap" (how far your current score is from the top shop in your area).**

## Why this shape

- **It demonstrates the agent, not a promise.** The visitor sees ReplyQuill's actual output on *their
  own* reviews in 20 seconds. That is far more convincing than any landing-page copy, and it is the
  exact work they'd be paying for.
- **The rating gap creates the itch.** "You're at 4.1; the top HVAC shop in your zip is at 4.7, and
  they answer every review — you answer none" is a specific, quantified reason to act *today*.
- **It seeds the list and qualifies.** Email captured only to send the full report → warm leads,
  self-selected to businesses that actually have reviews to manage.

## The flow

1. Visitor enters **business name + city**, plus two optional fields — **their first name**
   (to sign the replies) and **business type** (sets the brand voice: trades, real estate,
   salon, restaurant, clinic, auto, or a neutral default) — so the drafts sound like *their*
   business, not the built-in sample. (Email capture for the full set comes later.)
2. Backend pulls their **last ~10 public reviews** (Google Business Profile API / a scrape fallback
   for the MVP) and their **current star average**, plus the top-rated same-niche competitor nearby.
3. `review-response-agent/reply.py` drafts replies to 3 of those reviews (mix: one positive, one
   complaint) — the same engine the paid product runs.
4. Page shows: the 3 drafted replies inline + the rating-gap line + a single CTA → the **$1 deposit**
   (same Stripe link as the landing page).
5. Email delivers the full 5-reply set + a one-line "want this every month, unattended? → reserve."

## The smallest viable build (MVP — keep it cheap)

- A single serverless endpoint (`/demo?name=&city=`) — no accounts, no login.
- Review pull: start with **paste-in** (visitor pastes 2–3 of their own reviews) to avoid the
  Google API review before there's demand — zero integration cost, still demos the agent. Upgrade to
  the API only once the deposit test clears.
- Reuses `reply.py` verbatim as the drafting core (`--live`), so there is no second codebase.
- Rate-limit + a cost cap per session (the agent's cost-discipline rules already bound this).

## What it needs to go live (D4)

- LLM key (`ANTHROPIC_API_KEY` via `secrets/`) for `reply.py --live`.
- A host for the one endpoint (same free-tier static/edge host as the landing page).
- (Optional, later) a Google Business Profile API credential for auto-pulling reviews; the paste-in
  MVP needs none.

## Success signal

Lead-magnet completion → $1-deposit conversion is the funnel's core number. If people run the demo
but don't deposit, the *product* is fine but the *price or urgency* is off — iterate the CTA, not the
agent. That separation is why the demo is worth building before the paid flow.
