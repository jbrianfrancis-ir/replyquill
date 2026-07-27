# ReplyQuill review-response agent — the core IP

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

The exact system prompt is built by `_system_prompt(klass, shop)` in `reply.py` — this section
is its design rationale. It is grounded in research on what real, human owner replies sound like
and the specific tells that make a reply read as AI-written (sources catalogued in the Q0252 work
log). The earlier version of this prompt produced replies that "sound exactly like an AI wrote it";
this rewrite is the fix. Four levers do the work:

1. **Force one concrete detail from the review.** The highest-leverage rule: every draft must work
   in one specific thing the reviewer actually mentioned (the job, the part, the timing). That
   single grounded detail is what proves a person read it — and it's the one thing a template
   physically cannot do, which is why the live path exists. Never invent a detail not in the review.
2. **Ban the tells, by name.** The prompt hard-bans the stock phrases ("we value your feedback",
   "we're sorry to hear", "rest assured", "your satisfaction is our priority", "reach out",
   "we're thrilled", "make it right" as a reflex closer), the AI-vocabulary ("delve", "elevate",
   "seamless", "testament"…), and the structural tells (the "not just X — it's Y" construction,
   escalating three-part lists, em-dash overuse). A named ban beats "avoid corporate filler".
3. **Enforce spoken voice + varied structure.** Contractions, short sentences, fragments, the
   read-it-aloud test — and explicitly *break the fixed thank→apologise→reassure→invite shape*,
   because that uniform structure across a shop's whole feed is itself the giveaway. Match length
   to the review: a 5-star gets two lines, not a paragraph.
4. **Register per class.** `_REGISTER` gives each class its own guidance — happy (brief, echo the
   praise, no CTA), neutral (name the specific gripe, don't grovel), negative (own the specific
   failure in plain words, real offline contact, no defensiveness). Crisis never drafts (§1).

The legal guardrails are non-negotiable and in the prompt: apologise for the *experience*, not an
unconfirmed fault; never put the reviewer's private details in a public reply; never threaten legal
action or removal; never blame the customer/manufacturer/another company; don't offer refunds or
discounts (the owner's call). The user turn is the review (rating + text + reviewer name if public).
**Temperature 0.8** — voice needs variance; at 0.4 every reply came out the same bland shape, and
that sameness was itself the tell.

## 3. Cost discipline (a first-class product constraint — `STRATEGY.md §5`)

- Classify with **zero LLM calls** (rules above); crisis reviews never call the model at all.
- Drafts use the cheapest tier that clears the voice bar: **Haiku for positives** (a short warm
  thank-you that echoes their one specific compliment), **Sonnet for the nuanced ones** (neutral
  gripes and angry reviews, where getting the voice and the ownership right actually matters). A
  Haiku positive is a fraction of a cent, so drafting positives live — rather than templating them —
  costs almost nothing and buys the specific detail that a template can't provide.
- With **no key**, everything falls back to deterministic templates (`reply.py --demo`) — short and
  plainspoken, but generic by nature; the live path is the real product.
- Target: **< $0.02 of LLM cost per review handled**, so at $99/mo a shop with 40 reviews/mo costs
  well under a dollar to serve — the unit-economics guardrail holds with huge margin.

## 4. What it needs to go live (D4)

- An `ANTHROPIC_API_KEY` (scoped, via `secrets/` SOPS) for `--live` drafting.
- A review-source integration (Google Business Profile API / Yelp / a paste-in box for the MVP).
- Per-shop config (`business_name`, `niche`, `voice`, `owner_name`, `auto_post_positive`).

Until then, `reply.py --demo` proves the whole pipeline offline against built-in sample reviews.
