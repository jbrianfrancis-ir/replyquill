# The $1 deposit — what a founder gets after they pay

Two pieces: the message Stripe shows the instant they pay, and the personal email you (Brian)
send within a day. Both are written in ReplyQuill's voice — plain, human, no corporate filler —
because the product *is* "sounds like a real person," so the onboarding has to as well.

Get the list of who to email with: `python3 ops/deposit_counter.py --list`.

---

## 1. Stripe confirmation message (set once, shown to everyone)

Set this in Stripe → your payment link → **After payment → Show confirmation page → custom
message**. Keep it short; they just paid, they want reassurance, not a speech.

> **You're in — thanks for reserving your ReplyQuill founding spot.**
> Your $1 is fully refundable and comes off your first month. It locks your founding price and
> your place in the first group of shops we set up. I'll email you personally within a day to get
> you going. — Brian

---

## 2. Personal follow-up email (send within ~24h, one at a time)

Send from your own address, to one person at a time — not a blast. The whole point of the $1 was
to find real buyers; treat each like one. Personalize the first line with anything you know (their
business name, city).

**Subject:** You're in — quick question about your reviews

> Hi {first name},
>
> Brian here, from ReplyQuill — thanks for putting down the deposit. That's a real vote of
> confidence and I don't take it lightly.
>
> Quick housekeeping: your $1 is fully refundable and it comes off your first month, so you're not
> committed to anything yet. What it does lock in is your founding price and a spot in the first
> group of shops we onboard over the next couple of weeks.
>
> To set yours up so the drafts sound like *you* and not a robot, two quick questions:
>
> 1. Which reviews matter most to you — Google, Yelp, Facebook, or a mix?
> 2. Roughly how many reviews do you get in a month, and which ones eat at you most — the angry
>    ones, or just never getting to any of them?
>
> Just hit reply. I read every one of these myself.
>
> — Brian
> ReplyQuill · operated by Francis Properties LLC

### Why it's shaped this way
- **Refundable/credited stated again** — removes any "did I just get scammed for $1" worry.
- **"Founding price + first group"** — the deposit bought *status*, so honor it.
- **Two real questions** — starts a conversation (which is the actual asset in M1), and the answers
  are exactly the per-shop config the product needs (`niche`, review platforms, volume, pain).
- **"I read every one myself"** — the founder-does-support signal that a big incumbent can't send.
- **No pushy next step** — at this stage the relationship is worth more than a fast upsell.

### A note on volume
In M1 you'll have ≤ ~10 of these. Send them by hand. If ReplyQuill works and this becomes hundreds,
*that's* when the fleet automates the send — the same product that drafts review replies drafts
these, with you approving. Don't automate it before there's volume to justify losing the personal touch.
