# Replyquill

Review-response / reputation autopilot for service SMBs — an unattended agent that
drafts on-brand replies to customer reviews, escalating the ones a human must answer.
Lead niche: **home services**, with local realtors also in scope.

This repo is the **product**. It is operated by the DevSwarm agent fleet; the
coordination — strategy, decisions, the quest board, the go/no-go criteria — lives in
the [DevSwarm](https://github.com/jbrianfrancis-ir/devswarm) repo under
`ventures/newco/`, and stays there. Code here, decisions there.

> **History.** Everything below was built 2026-07-23 under DevSwarm quest `Q0252`, and
> lived inside `DevSwarm/ventures/newco/m1-kit/` until `Q0256` (2026-07-25) gave the
> fleet the ability to create GitHub repos and moved it here. See
> `workspaces/replyquill.md` in DevSwarm for the registry entry that binds the two.

## What's here — the M1 kit

The M1 **distribution test** ("will they pay?") instantiated against the confirmed
niche and brand. Everything runs **offline**: no domain, Stripe, or LLM key is needed
to build or review it. What each piece needs to go *live* is called out per file.

| Piece | What it is | Blocked on, to go live |
|---|---|---|
| [`review-response-agent/`](review-response-agent/) | **The product.** Brand-voice system prompt, escalation rules, and a runnable reference implementation (`reply.py`) | LLM key + a review-source integration |
| [`landing/index.html`](landing/index.html) | One-page landing: self-contained static HTML, one price, one CTA (the $1 deposit) | `replyquill.com` + a Stripe payment-link URL |
| [`lead-magnet/`](lead-magnet/) | Paste-in MVP running the real engine offline — "paste your business name → drafted replies + your rating gap". Stdlib-only host, 25-arm selftest, rate limit + cost cap | LLM key (for `--live`) + a host |
| [`channels/`](channels/) | Two channel drafts — one owned (trade Facebook/Reddit), one paid (Meta/Google) | Brian posting authentically (human-gated) + an ad account |

Those live-blockers are tracked as **D4** in `ventures/newco/DECISIONS.md` over in
DevSwarm — one human step (buy the domain, provision Stripe + LLM/hosting, deliver
scoped keys), not four.

## Run it

The reference implementation works right now, with no keys — it drafts on-brand
replies to sample home-services reviews using deterministic templates, and flips to
real LLM drafting with `--live` once a key exists. This is the proof that what the
landing page sells is real and not a mockup:

```bash
python3 review-response-agent/reply.py --demo
```

The lead magnet runs the same engine behind a stdlib HTTP host:

```bash
python3 lead-magnet/demo_app.py --serve   # then open the printed URL
```

### Deploying the lead-magnet demo (managed free tier)

The demo ships as a container (`Dockerfile`) so it runs on any managed host. A Render
Blueprint (`render.yaml`) makes it one-click: **New → Blueprint → connect this repo**,
then set **`ANTHROPIC_API_KEY`** in the dashboard (it is `sync: false` — never in git).
The service turns on live LLM drafting automatically once that key is present; without
it, it serves the deterministic templated drafts (no crash). Point a subdomain such as
`demo.replyquill.com` at it. Fly.io works too — the Dockerfile is portable, so
`fly launch` + `fly secrets set ANTHROPIC_API_KEY=…` deploys the same image.

## Live-launch checklist

Ordered, and each step is small once D4 lands:

1. Point `landing/index.html` at `replyquill.com` (static host — Netlify or Cloudflare
   Pages, free tier).
2. Drop the Stripe `$1 deposit` payment-link URL into the landing CTA
   (`data-deposit-url`).
3. Provide `ANTHROPIC_API_KEY` via the fleet's credential path (`~/.devswarm/creds/`,
   never this repo) and run `reply.py --live` against real pasted reviews.
4. Stand up the lead-magnet endpoint — `lead-magnet/SPEC.md` names the smallest
   viable shape.
5. Brian posts the two `channels/` drafts authentically; the paid one runs inside the
   budget cap.
6. Run two weeks, then read the result against the go/no-go table in
   `ventures/newco/M1-DISTRIBUTION-TEST.md`. **≥10 paid deposits ⇒ build the MVP.**

## Conventions

- **No secrets in this repo, ever.** Keys live in `~/.devswarm/creds/<profile>.env`
  (chmod 600), outside every repo, and never appear in code, commits, logs, or agent
  output.
- **Agents propose, Brian disposes.** The fleet may open pull requests here; merging,
  releases, and repo settings are human-gated
  (`standards/github-integration.md` in DevSwarm).
- Work is tracked on the DevSwarm quest board, not in issues here, unless a quest says
  otherwise.
