#!/usr/bin/env python3
"""ReplyQuill lead-magnet demo — host + offline selftest (Q0252).

Wraps the pure `demo_core.run_demo()` in the smallest viable host so the funnel top
(SPEC.md) can go live the moment D4 keys land. Three modes:

  --selftest   Offline assertions on the core (no network, no key). CI/smoke proof.
  --render     Print the rendered HTML for a built-in sample to stdout (eyeball it).
  --serve      Run a stdlib HTTP server: GET / = the paste-in form, POST /demo = results.
               Per-IP rate limit + a hard per-request review cap bound cost/abuse.

Design notes:
  * Stdlib only (http.server) — no framework, no deps, obeys standards/tool-packaging.md and
    hosts on any free tier. A serverless deploy can import `demo_core` and skip this file.
  * Offline by default. `REPLYQUILL_LIVE=1` (with ANTHROPIC_API_KEY via secrets/) flips the
    drafting to the real LLM through the engine — same gate as reply.py --live (D4).
  * The CTA points at REPLYQUILL_DEPOSIT_URL (the Stripe $1 link); until it is set it falls
    back to the landing page's #reserve anchor, so wiring Stripe later is a one-liner.
"""
from __future__ import annotations

import argparse
import html
import http.client
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import demo_core  # noqa: E402

DEPOSIT_URL = os.environ.get("REPLYQUILL_DEPOSIT_URL", "https://buy.stripe.com/9B68wPalM8FAfiB9bK83C00")
# Live LLM drafting requires BOTH the opt-in flag AND a key present — so a container
# with REPLYQUILL_LIVE=1 but no ANTHROPIC_API_KEY serves the templated drafts instead
# of erroring the moment a visitor pastes a complaint (draft_live would sys.exit).
LIVE = os.environ.get("REPLYQUILL_LIVE", "") == "1" and bool(os.environ.get("ANTHROPIC_API_KEY"))

# Per-IP rate limit: N requests / window seconds. Cheap dict, fine for the MVP's traffic.
_RATE_MAX = 8
_RATE_WINDOW = 60.0
_hits: dict[str, list[float]] = {}

_ACTION_BADGE = {
    "auto-post": ("Auto-post", "#1f9d55", "on brand, ready to publish"),
    "escalate": ("Needs your OK", "#c77700", "we draft it, you approve before it posts"),
    "flag-red": ("Flag — do not reply", "#c0392b", "legal/safety signal; you handle personally"),
}


def _rate_ok(ip: str, now: float) -> bool:
    hits = [t for t in _hits.get(ip, []) if now - t < _RATE_WINDOW]
    hits.append(now)
    _hits[ip] = hits
    return len(hits) <= _RATE_MAX


# --- HTML rendering (self-contained; ReplyQuill navy+gold identity) ----------------------
_PAGE_HEAD = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>See your replies free — ReplyQuill</title>
<style>
  :root{--navy:#0a1122;--card:#141d33;--gold:#f4a723;--ink:#e8ecf5;--dim:#93a0bd;--line:#26314d}
  *{box-sizing:border-box}
  body{margin:0;background:var(--navy);color:var(--ink);
    font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
  .wrap{max-width:720px;margin:0 auto;padding:40px 20px 72px}
  .brand{font-weight:800;letter-spacing:.2px;font-size:20px}
  .brand span{color:var(--gold)}
  h1{font-size:30px;line-height:1.2;margin:.4em 0 .2em;text-wrap:balance}
  .sub{color:var(--dim);font-size:17px;margin:0 0 28px}
  label{display:block;font-weight:600;margin:18px 0 6px}
  .opt{color:var(--dim);font-weight:400;font-size:13px}
  input,textarea{width:100%;background:var(--card);color:var(--ink);border:1px solid var(--line);
    border-radius:10px;padding:12px 14px;font:inherit}
  textarea{min-height:150px;resize:vertical}
  .row{display:flex;gap:14px;flex-wrap:wrap}.row>div{flex:1;min-width:220px}
  .hint{color:var(--dim);font-size:13px;margin:6px 0 0}
  button{margin-top:22px;background:var(--gold);color:#1a1300;border:0;border-radius:10px;
    padding:14px 22px;font-size:17px;font-weight:700;cursor:pointer}
  .gap{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--gold);
    border-radius:10px;padding:16px 18px;margin:8px 0 26px;font-size:17px}
  .card{background:var(--card);border:1px solid var(--line);border-radius:12px;
    padding:18px 20px;margin:14px 0}
  .stars{color:var(--gold);font-weight:700}
  .who{color:var(--dim)}
  .quote{margin:8px 0 14px;color:var(--ink)}
  .badge{display:inline-block;font-size:12px;font-weight:700;color:#fff;
    padding:3px 10px;border-radius:999px}
  .badgenote{color:var(--dim);font-size:13px;margin-left:8px}
  .reply{background:#0d1428;border:1px dashed var(--line);border-radius:10px;padding:12px 14px;
    margin-top:12px}
  .reply .lbl{color:var(--gold);font-size:12px;font-weight:700;text-transform:uppercase;
    letter-spacing:.5px}
  .cta{display:block;text-align:center;background:var(--gold);color:#1a1300;text-decoration:none;
    font-weight:800;font-size:18px;padding:16px;border-radius:12px;margin:30px 0 10px}
  .fine{color:var(--dim);font-size:13px;text-align:center}
  a{color:var(--gold)}
  .err{background:#2a1414;border:1px solid #5a2020;color:#f4c7c7;padding:12px 14px;border-radius:10px}
</style></head><body><div class="wrap">
<div class="brand">Reply<span>Quill</span></div>"""

_PAGE_FOOT = '<p class="fine" style="margin-top:40px">ReplyQuill · operated by Francis Properties LLC</p></div></body></html>'


def render_form(err: str = "") -> str:
    err_html = f'<p class="err">{html.escape(err)}</p>' if err else ""
    return _PAGE_HEAD + f"""
<h1>See how your reviews should have been answered.</h1>
<p class="sub">Paste your business name and a few of your real Google reviews. In 20 seconds
you'll see the exact replies ReplyQuill would post for you — on brand, in your voice.
Free, no signup.</p>
{err_html}
<form method="post" action="/demo">
  <div class="row">
    <div><label for="biz">Business name</label>
      <input id="biz" name="business" placeholder="Blue Ridge Heating &amp; Air" required></div>
    <div><label for="city">City</label>
      <input id="city" name="city" placeholder="Asheville, NC"></div>
  </div>
  <div class="row">
    <div><label for="owner">Your first name <span class="opt">— so we can sign your replies</span></label>
      <input id="owner" name="owner" placeholder="Dave"></div>
    <div><label for="niche">What kind of business? <span class="opt">— sets your voice</span></label>
      <input id="niche" name="niche" placeholder="Plumbing, real estate, salon…"></div>
  </div>
  <label for="reviews">Paste 2&ndash;5 of your reviews</label>
  <textarea id="reviews" name="reviews" required
    placeholder="5 stars — Same-day AC fix, fair price, super polite! — Dana&#10;&#10;2 stars Tech was late and left a mess. — Sam&#10;&#10;1 They damaged my floor and won't call back. — Jordan"></textarea>
  <p class="hint">One review per line (or leave a blank line between them). Start a line with the
    star rating if you have it — we'll figure out the rest.</p>
  <button type="submit">Draft my replies &rarr;</button>
</form>""" + _PAGE_FOOT


def render_result(res: demo_core.DemoResult) -> str:
    if res.error:
        return render_form(res.error)
    gap = demo_core.gap_line(res)
    parts = [_PAGE_HEAD, f'<h1>Here’s what {html.escape(res.business_name)} should be posting.</h1>']
    if gap:
        parts.append(f'<div class="gap">{html.escape(gap)}</div>')
    for h in res.shown:
        label, color, note = _ACTION_BADGE.get(h.action, ("Reviewed", "#555", ""))
        # Never draw stars we did not read — a rendered ★★★☆☆ is an assertion about the
        # visitor's own review, and a defaulted one is a false one.
        stars = ("★" * h.review.rating + "☆" * (5 - h.review.rating)
                 if h.review.rating is not None else "No star rating read")
        star_cls = "stars" if h.review.rating is not None else "who"
        who = html.escape(h.review.reviewer if h.review.reviewer != "a customer" else "A customer")
        parts.append(
            f'<div class="card"><span class="{star_cls}">{stars}</span> '
            f'<span class="who">— {who}</span>'
            f'<div class="quote">&ldquo;{html.escape(h.review.text)}&rdquo;</div>'
            f'<span class="badge" style="background:{color}">{label}</span>'
            f'<span class="badgenote">{html.escape(note)}</span>'
        )
        if h.draft:
            parts.append(
                f'<div class="reply"><div class="lbl">ReplyQuill’s draft</div>'
                f'{html.escape(h.draft)}</div>')
        parts.append("</div>")
    n = res.total_parsed
    parts.append(
        f'<a class="cta" href="{html.escape(DEPOSIT_URL)}">Reserve your spot for $1 &rarr;</a>'
        f'<p class="fine">Refundable, credited to your first month. We’ll do this for every '
        f'review you get{"" if n<=len(res.shown) else f" (you pasted {n}; the rest are in your emailed set)"}, '
        f'every month, unattended.</p>')
    parts.append(_PAGE_FOOT)
    return "".join(parts)


class Handler(BaseHTTPRequestHandler):
    server_version = "ReplyQuillDemo/1.0"

    def _send(self, body: str, status: int = 200, *, with_body: bool = True) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if with_body:  # HEAD sends GET's headers (Content-Length included) and no body
            self.wfile.write(data)

    def log_message(self, *a):  # quiet by default
        pass

    def _status_for(self, path: str) -> int:
        return 200 if path.split("?")[0] in ("/", "/demo") else 404

    def do_GET(self):
        self._send(render_form(), self._status_for(self.path))

    def do_HEAD(self):
        # Outreach emails carry the demo URL, and mail security gateways / link scanners
        # probe those links with HEAD before delivery. Without this, BaseHTTPRequestHandler
        # answers its default 501 and the link reads as broken to the filter — on a brand-new
        # sending domain that is a deliverability cost we cannot afford.
        self._send(render_form(), self._status_for(self.path), with_body=False)

    def do_POST(self):
        if self.path.split("?")[0] != "/demo":
            self._send(render_form(), 404)
            return
        ip = self.client_address[0] if self.client_address else "?"
        if not _rate_ok(ip, time.monotonic()):
            self._send(render_form("Slow down a moment and try again."), 429)
            return
        length = min(int(self.headers.get("Content-Length", 0) or 0), 64 * 1024)
        raw = self.rfile.read(length).decode("utf-8", "replace") if length else ""
        form = parse_qs(raw)
        biz = form.get("business", [""])[0]
        city = form.get("city", [""])[0]
        owner = form.get("owner", [""])[0]
        niche = form.get("niche", [""])[0]
        reviews = form.get("reviews", [""])[0]
        try:
            res = demo_core.run_demo(biz, city, reviews, owner_name=owner, niche=niche, live=LIVE)
        except Exception:
            # An LLM/API hiccup must never 500 a visitor mid-funnel — fall back to the
            # deterministic templated drafts, which always work offline.
            res = demo_core.run_demo(biz, city, reviews, owner_name=owner, niche=niche, live=False)
        self._send(render_result(res))


def serve(host: str, port: int) -> None:
    srv = ThreadingHTTPServer((host, port), Handler)
    mode = "LIVE (LLM)" if LIVE else "offline (templated)"
    print(f"ReplyQuill lead-magnet demo on http://{host}:{port}  [{mode}]  CTA -> {DEPOSIT_URL}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()


# --- Offline selftest (negative-control convention: each assert is meaningful) -----------
def selftest() -> int:
    fails = []

    def check(name, cond):
        print(f"  {'ok  ' if cond else 'FAIL'} {name}")
        if not cond:
            fails.append(name)

    # 1. Parsing: ratings, glyphs, reviewer attribution, blank-line + one-per-line splits.
    revs = demo_core.parse_reviews(
        "5 stars — Great job! — Dana\n\n2 Tech was rude. — Sam\n\n★ Damaged floor, lawyer. — Jordan")
    check("parses three reviews", len(revs) == 3)
    check("parses leading '5 stars'", revs[0].rating == 5 and revs[0].reviewer == "Dana")
    check("parses bare leading '2'", revs[1].rating == 2)
    check("parses single glyph ★ as 1", revs[2].rating == 1)
    check("strips reviewer from body", "Dana" not in revs[0].text and "Great job" in revs[0].text)

    one_liners = demo_core.parse_reviews("Good work but late.\nRude tech.\nDamaged my floor.")
    check("falls back to one-review-per-line", len(one_liners) == 3)
    check("no rating found stays UNREAD (None), never a silent 3", one_liners[0].rating is None)

    # 1b. Ratings where real pastes actually put them — trailing and spelled out — and the
    #     separator line that used to become a phantom 3★ review with a drafted public reply.
    trail = demo_core.parse_reviews("Came out same day and didn't upsell me. 5 stars.")
    check("reads a TRAILING '5 stars.'", len(trail) == 1 and trail[0].rating == 5)
    check("trailing rating is stripped from the body", "5 stars" not in trail[0].text)
    words = demo_core.parse_reviews("Two stars. Booked a 9am window, tech showed at 2pm.")
    check("reads a spelled-out leading 'Two stars.'", len(words) == 1 and words[0].rating == 2)
    attributed = demo_core.parse_reviews("Fair price, quick work. 5 stars. — Dana")
    check("trailing rating survives an attribution",
          len(attributed) == 1 and attributed[0].rating == 5 and attributed[0].reviewer == "Dana")
    check("a bare numeral in prose is NOT a rating (under-read, never over-read)",
          demo_core.parse_reviews("They waited 2 hours and charged 3 times what was quoted.")[0]
          .rating is None)
    sep = demo_core.parse_reviews("Fair price. 5 stars.\n---\nTech was rude. Two stars.")
    check("a separator line is not a review", len(sep) == 2)
    check("separator split keeps both ratings", [r.rating for r in sep] == [5, 2])
    multi = demo_core.parse_reviews("5 Great job\nreally pleased\n\n---")
    check("filtering a separator can't shred a multi-line review", len(multi) == 1)

    check("empty paste yields no reviews", demo_core.parse_reviews("   ") == [])
    check("caps at MAX_REVIEWS_PARSED",
          len(demo_core.parse_reviews("\n\n".join(f"3 review {i}" for i in range(30))))
          == demo_core.MAX_REVIEWS_PARSED)

    # 2. run_demo: routing matches the engine, gap computes, ranking leads with the scary ones.
    res = demo_core.run_demo(
        "Test HVAC", "Denver",
        "5 Great! — A\n\n2 Rude and late. — B\n\n1 Damaged floor, calling my lawyer. — C")
    check("run_demo counts all parsed", res.total_parsed == 3)
    check("avg rating computed", res.avg_rating == round((5 + 2 + 1) / 3, 1))
    check("gap = benchmark - avg", res.gap == round(demo_core.BENCHMARK_RATING - res.avg_rating, 1))
    crisis = [h for h in res.shown if h.klass == "crisis"]
    check("crisis review surfaced in shown set", len(crisis) == 1)
    check("crisis is flagged, never drafted", crisis and crisis[0].action == "flag-red" and not crisis[0].draft)
    check("crisis ranked first (leads with the scary one)", res.shown[0].action == "flag-red")
    neg = [h for h in res.shown if h.klass == "negative"]
    check("negative escalates (never auto-posts)", neg and neg[0].action == "escalate")
    check("negative HAS a draft (owner approves it)", neg and bool(neg[0].draft))
    check("unanswered counts the non-clean-positive ones (neg+crisis, not the 5★)", res.unanswered == 2)

    # 3. gap_line + empty-input handling produce sane, non-crashing output.
    check("gap_line mentions the business + a star figure",
          "Test HVAC" in demo_core.gap_line(res) and "★" in demo_core.gap_line(res))
    empty = demo_core.run_demo("X", "Y", "")
    check("empty reviews -> friendly error, no crash", bool(empty.error) and not empty.shown)

    # 3b. An UNREAD rating is missing data: it never auto-posts, never enters the average,
    #     and is never rendered or prompted as a star count. (The plain-prose paste is the
    #     common case — a real owner does not put "5 stars" first.)
    plain = demo_core.run_demo(
        "Sunrise Plumbing", "",
        "Came out at 7pm on a Sunday and charged the normal rate.\n\n"
        "Booked a 9am window, nobody showed and nobody called.")
    check("unread ratings are counted", plain.unrated == 2 and plain.total_parsed == 2)
    check("unread ratings NEVER auto-post", all(h.action != "auto-post" for h in plain.shown))
    check("no average is invented from unread ratings", plain.avg_rating is None and plain.gap is None)
    check("the hook says it couldn't read them, instead of asserting 3.0",
          "couldn't read" in demo_core.gap_line(plain) and "3.0" not in demo_core.gap_line(plain))
    check("an unread rating still gets a draft (the demo still demos)",
          all(bool(h.draft) for h in plain.shown))
    check("render shows no stars for an unread rating",
          "No star rating read" in render_result(plain) and "★★★☆☆" not in render_result(plain))
    mixed = demo_core.run_demo("Mix", "", "4 Good work, fair price. — A\n\nNobody called us back all week.")
    check("a mixed paste averages only the ratings it READ", mixed.avg_rating == 4.0)
    check("mixed paste discloses the unread one", "no star rating we could read" in demo_core.gap_line(mixed))
    check("subject-verb agrees on a count of 1", "1 here that needs a reply" in demo_core.gap_line(mixed))

    # 4. Rendering: real product output reaches the HTML, CTA points at the deposit URL.
    htmlout = render_result(res)
    check("render includes a drafted reply", "ReplyQuill’s draft" in htmlout)
    check("render includes the $1 deposit CTA", "for $1" in htmlout and DEPOSIT_URL in htmlout)
    check("render escapes the crisis review (no raw injection)", "<script" not in render_result(
        demo_core.run_demo("X", "Y", "1 <script>alert(1)</script> bad — Z")))
    check("form renders without a session", "Draft my replies" in render_form())
    check("form offers the per-shop fields", 'name="owner"' in render_form() and 'name="niche"' in render_form())

    # 5. Per-shop personalization — drafts sound like THEIR business, not the Mike/HVAC sample.
    check("voice: trades keyword -> blue-collar", "blue-collar" in demo_core._voice_for("plumbing"))
    check("voice: real estate -> relationship-first", "relationship" in demo_core._voice_for("Realtor / real estate"))
    check("voice: unknown -> neutral default", demo_core._voice_for("zzz widgets") == demo_core._DEFAULT_VOICE)
    pv = demo_core.run_demo("Dave's Plumbing", "Reno", "2 Rude tech, showed up late. — B",
                            owner_name="Dave", niche="plumbing")
    negd = [h for h in pv.shown if h.klass == "negative"]
    check("owner name signs the templated negative", bool(negd) and "Dave" in negd[0].draft)
    nn = demo_core.run_demo("Someshop", "Reno", "2 Rude tech, showed up late. — B")  # no owner name
    negn = [h for h in nn.shown if h.klass == "negative"]
    check("blank owner name -> no dangling 'ask for'", bool(negn) and "ask for" not in negn[0].draft)

    # 6. HTTP surface — the outreach email carries the demo URL, and mail security gateways
    #    probe it with HEAD before delivering. A 501 there reads as a broken link.
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]

        def probe(method, path):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                conn.request(method, path)
                r = conn.getresponse()
                return r.status, r.read(), r.getheader("Content-Length")
            finally:
                conn.close()

        get_status, get_body, get_len = probe("GET", "/")
        head_status, head_body, head_len = probe("HEAD", "/")
        check("GET / is 200", get_status == 200)
        check("HEAD / is 200, not the stdlib default 501", head_status == 200)
        check("HEAD sends no body (GET does)", head_body == b"" and get_body != b"")
        check("HEAD reports GET's Content-Length", head_len == get_len and int(head_len) == len(get_body))
        check("HEAD /demo is 200", probe("HEAD", "/demo")[0] == 200)
        check("HEAD on an unknown path still 404s", probe("HEAD", "/nope")[0] == 404)
        check("GET on an unknown path still 404s", probe("GET", "/nope")[0] == 404)
    finally:
        srv.shutdown()
        srv.server_close()

    print(f"\n{'ALL PASS' if not fails else f'{len(fails)} FAILED: ' + ', '.join(fails)} "
          f"— offline, 0 LLM calls")
    return 1 if fails else 0


def main() -> None:
    ap = argparse.ArgumentParser(description="ReplyQuill lead-magnet demo (Q0252)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--selftest", action="store_true", help="run offline assertions (no key/network)")
    g.add_argument("--render", action="store_true", help="print rendered sample HTML to stdout")
    g.add_argument("--serve", action="store_true", help="run the demo HTTP server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8790)
    args = ap.parse_args()
    if args.selftest:
        sys.exit(selftest())
    if args.render:
        print(render_result(demo_core.run_demo(
            "Blue Ridge Heating & Air", "Asheville, NC",
            "5 stars — Same-day AC fix, fair price, super polite! — Dana\n\n"
            "2 stars Tech was rude and left a mess. Won't call back. — Sam\n\n"
            "1 They damaged my floor and won't return calls. Talking to my lawyer. — Jordan")))
        return
    serve(args.host, args.port)


if __name__ == "__main__":
    main()
