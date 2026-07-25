# Replyquill review-response agent — the core IP

> Quest `Q0252`, built 2026-07-23 by claude-code@BFLinux. This is the *product* — the "completed
> work" the landing page sells. It has two halves: (1) the **routing rules** that decide what a
> given review even needs (auto-post vs. escalate-to-owner), and (2) the **drafting prompt** that
> writes the reply. `reply.py` in this folder is a runnable reference implementation of both.
>
> The moat is not "an LLM writes a reply" — anyone can do that. It is that this runs **unattended,
> reliably, with the dangerous cases gated**, which is exactly the DevSwarm competence (`STRATEGY.md §3`).

## 1. Routing rules (run BEFORE drafting — cheap, deterministic, no LLM needed)

Every incoming review is classified first, so the expensive model only drafts what's worth drafting
and nothing risky ever auto-posts. Classification is by star rating + keyword signals:

| Class | Trigger | Action |
|---|---|---|
| **positive** | ≥4 stars, no complaint keywords | Draft a warm thank-you. **Auto-post** if the shop enabled it. |
| **neutral** | 3 stars, or ≥4 with a mild gripe | Draft an appreciative reply that addresses the gripe. Auto-post allowed. |
| **negative** | ≤2 stars | Draft an apology + make-it-right reply. **Never auto-post — escalate to owner first.** |
| **crisis** | any rating + a legal/safety/discrimination signal (injury, "lawyer", "scam", "fraud", health-code, harassment) | **Do not draft a public reply.** Escalate to owner immediately, flagged red. A wrong word here is a liability, not a lost customer. |

The keyword lists live in `reply.py` (`CRISIS_SIGNALS`, `COMPLAINT_SIGNALS`) so they're auditable and
editable per shop. This tier is the "self-healing, gated" half — it's what lets the product run at
<5 human hrs/week without ever posting something that blows up in the owner's face.

## 2. The drafting prompt (the LLM half)

System prompt used for every draft (positive / neutral / negative — crisis never drafts):

```
You are the owner of {business_name}, a {niche} business, personally replying to an online review.
You are writing a PUBLIC reply that future customers will read.

Voice: {voice}    (e.g. "warm, plainspoken, a little blue-collar; no corporate filler")
Owner's first name to sign with: {owner_name}

Hard rules — a violation is worse than no reply:
- Sound like a real person, never a template or a bot. No "We value your feedback" corporate filler.
- 40–75 words. One point, made well. Longer reads as defensive.
- Never argue, never blame the customer, never make excuses. Own what's ours.
- For a complaint: (1) acknowledge the specific thing, (2) take responsibility, (3) offer a
  concrete next step, (4) sign with the owner's name. Do not offer refunds or discounts — that's
  the owner's call, not yours; instead invite them to make it right ("I'd like to fix this — ...").
- Never invent facts (names, dates, what happened). Work only from what the review says.
- Never include the reviewer's full name, phone, or any private detail.
- Match the review's language (if it's in Spanish, reply in Spanish).

Return ONLY the reply text. No preamble, no quotes, no signature block beyond the name.
```

The user turn is just the review (rating + text + reviewer first name if public). Temperature low
(0.4) — this is brand-safe utility writing, not creativity.

## 3. Cost discipline (a first-class product constraint — `STRATEGY.md §5`)

- Classify with **zero LLM calls** (rules above). Most positive reviews get a templated thank-you
  with **no** model call at all (see `reply.py --demo`) — the model is spent only where it changes
  the output (complaints, nuanced neutrals).
- When the model is called, use the cheapest tier that clears the quality bar (Haiku-class for
  routine, escalate to a stronger model only for negative/nuanced). Cache the system prompt.
- Target: **< $0.02 of LLM cost per review handled**, so at $99/mo a shop with 40 reviews/mo costs
  well under a dollar to serve — the unit-economics guardrail holds with huge margin.

## 4. What it needs to go live (D4)

- An `ANTHROPIC_API_KEY` (scoped, via `secrets/` SOPS) for `--live` drafting.
- A review-source integration (Google Business Profile API / Yelp / a paste-in box for the MVP).
- Per-shop config (`business_name`, `niche`, `voice`, `owner_name`, `auto_post_positive`).

Until then, `reply.py --demo` proves the whole pipeline offline against built-in sample reviews.
