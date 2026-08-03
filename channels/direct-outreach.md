# ReplyQuill — direct outreach (the M1 channel that actually fits)

**Why this, not group posting.** The owner Facebook groups where the buyer gathers **ban
promotion** — the best one (Tommy Mello's "Home Service Expert") explicitly forbids *"CTAs, links,
or asking people to contact you—directly or indirectly. Any form of promotion will be removed."*
The rooms where owners gather are the rooms where you can't convert. **Direct 1:1 outreach**
sidesteps every moderator, is fully in your control, and is the best fit for a $1 willingness-to-pay
test. M1 needs ~10 deposits — a few dozen personal, genuinely-helpful messages gets a real read.

**The killer move:** your message contains ReplyQuill's **actual drafted reply to one of the
recipient's own unanswered reviews.** You hand them something useful *before* asking for anything.

---

## 1. Find good targets (Google Maps, your own signed-in browser)

Search `"[trade] [city]"` — HVAC / plumbing / electrical / roofing, or `"realtor [city]"`. Open
businesses and look for the wedge:
- **Real reviews (10+), rating ~3.7–4.6** — they care, and there's visible room to improve.
- **Unanswered reviews** — no *"Response from the owner."* The pain, visible before you reach out.
- **Bonus: a recent *negative* sitting unanswered** — highest urgency, best hook.

Grab per target: business name, niche, **owner first name** if findable (their site/About page), a
**contact path** (website contact form / email / Instagram DM), and **one unanswered review**
(rating + reviewer first name + text).

> **Why this step is yours, not automated:** browser automation only sees Google's *limited
> logged-out view* — business info shows, but the customer reviews are hidden behind a "Sign in"
> wall. In your normal signed-in browser it's ~30 seconds per shop. (The fleet *can* pull the target
> **list** — names, ratings, phones, sites — if you want volume; the reviews you eyeball.)

## 2. Draft the reply (the demo, or hand it to Claude)

Paste the review into **demo.replyquill.com** (set business name + niche + owner name) and copy the
draft — or send me the review and I'll draft it. That draft is what goes in the message.

## 3. The message — three variants

### A — Email, unanswered review *(primary)*
> **Subject:** a reply for that review on your Google page
>
> Hi {owner name / there},
>
> I built a little tool that drafts review replies for {niche} shops in the owner's own voice.
> Looking at {Business}'s Google page, I noticed a few reviews sitting without a response — including
> this one from {Reviewer}:
>
> > "{review text}"
>
> Here's the reply it drafted (you'd approve anything before it posts):
>
> > "{ReplyQuill draft}"
>
> If that's useful, you can watch it draft replies to the rest of your reviews, free — just paste
> them in at demo.replyquill.com. No pitch beyond that; even if you never use it, figured the draft
> above might save you a couple minutes.
>
> — Brian, ReplyQuill

### B — Email, a rough negative *(empathetic)*
Same shape, but open on the specific sting: *"Saw a rough one from {Reviewer} sitting unanswered —
those are the ones the next customer reads. Here's how I'd answer it so it shows you handled it:"*
then the draft.

### C — Short DM / Instagram
> Hey {name} — I make a tool that drafts Google review replies in your voice. Saw {Business} has a
> few unanswered ones; here's what it'd post for {Reviewer}'s: "{draft}". Want to try it on the rest,
> free? demo.replyquill.com — no pressure.

**Fallback (no specific review handy):** lead with the rating gap — *"You're at 4.1; the top shop in
your zip is at 4.7 and answers every review"* — then the free demo.

## 4. Worked example (a real draft)

Target: a Denver HVAC shop with this 2-star from "Kevin" sitting unanswered:

> "Booked a maintenance visit and the tech showed up almost 90 minutes late without a call. The work
> itself was fine but I sat around all afternoon waiting."

ReplyQuill's live draft (dropped straight into variant A):

> "Kevin, that's on us. Ninety minutes with no call is exactly the kind of thing that ruins
> somebody's whole afternoon, and you shouldn't have been left wondering. Glad the maintenance itself
> got done right, but that doesn't make up for the wait. Give us a call at the office and ask for
> Mike so I can find out who was on that route and why nobody called you — want to make sure it
> doesn't happen again. — Mike"

That's the whole pitch: a reply they can *actually post today*, on their real review, for free.

## 5. Cadence, follow-up, tracking

- **~5–10 a day, each personalized.** Not a blast — 1:1 is the point.
- **One follow-up** after ~4 days if no reply: *"No worries if it's not for you — here's the demo
  link again if you ever want it."* Then stop.
- **When someone deposits:** `python3 ops/deposit_counter.py --list` → send the personal email in
  `onboarding/deposit-confirmation.md`.
- **Track** a simple list: sent → replied → tried demo → deposited.

## 6. Keep it clean (so it stays *helpful*, not spam)

- It genuinely *is* helpful — you're handing over a usable reply for free. Keep that spirit; drop
  anyone who isn't interested.
- **Email hygiene (CAN-SPAM):** identify yourself + ReplyQuill / Francis Properties LLC, use a real
  reply-to address, honor any "stop." One follow-up max.
- **Never fabricate** — only quote reviews they actually have, only draft from the real text.
- **Personalize every one.** A copy-paste blast reads as spam and burns the brand before it starts.
