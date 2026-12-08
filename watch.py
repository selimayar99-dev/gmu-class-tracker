#!/usr/bin/env python3
"""GMU seat watcher.

Polls George Mason's public class search for the sections listed in
sections.json and sends an alert the moment one of them has an open seat.
It only reads public seat counts. It never signs in or registers for anything.

Alerts go to every channel that is configured:
  - GitHub issue in this repo (always on inside GitHub Actions)
  - ntfy.sh push         (set the NTFY_TOPIC secret)
  - Discord webhook      (set the DISCORD_WEBHOOK_URL secret)

Usage:
  python3 watch.py               keep polling for run_minutes, then exit
  python3 watch.py --once        poll one time, print the counts, exit
  python3 watch.py --test-alert  send a clearly marked test alert, then exit
"""
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "sections.json"), encoding="utf-8") as fh:
    CFG = json.load(fh)

TERM = CFG["term"]
SECTIONS = CFG["sections"]
STOP_AFTER = date.fromisoformat(CFG["stop_after"])
POLL_SECONDS = float(os.environ.get("POLL_SECONDS") or CFG.get("poll_seconds", 60))
RUN_MINUTES = float(os.environ.get("RUN_MINUTES") or CFG.get("run_minutes", 340))
REMIND_MINUTES = float(os.environ.get("REMIND_MINUTES") or CFG.get("remind_minutes", 15))
FAILURES_BEFORE_ALERT = 10
REGISTER_URL = CFG.get("register_url", "").strip()


def label_of(section):
    """Class and meeting time, e.g. 'ECE 321 lab 202 (Mon 1:30-2:45 pm)'."""
    if section.get("when"):
        return f"{section['name']} ({section['when']})"
    return section.get("name") or section.get("label") or f"CRN {section['crn']}"

SEAT_URL = (
    "https://ssbstureg.gmu.edu/StudentRegistrationSsb/ssb/searchResults/"
    "getEnrollmentInfo?term={term}&courseReferenceNumber={crn}"
)
USER_AGENT = "gmu-seat-watch/1.0 (personal seat alert)"
NY = ZoneInfo("America/New_York")


def now_ny():
    return datetime.now(NY)


def log(msg):
    print(f"[{now_ny():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


def set_output(name, value):
    """Pass a value to later steps of the GitHub Actions job."""
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{name}={value}\n")


def http(url, data=None, headers=None, method=None, timeout=20):
    hdrs = {"User-Agent": USER_AGENT}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "replace")


def parse_counts(raw):
    """Pull the numbers out of the enrollment page, whatever its markup."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    text = re.sub(r"\s+", " ", text)

    def grab(label, required=False):
        m = re.search(label + r"\s*:\s*(-?\d+)", text, re.I)
        if m:
            return int(m.group(1))
        if required:
            raise ValueError(f"could not find '{label}' in the page")
        return None

    return {
        "seats": grab("Enrollment Seats Available", required=True),
        "enrolled": grab("Enrollment Actual"),
        "capacity": grab("Enrollment Maximum"),
        "waitlisted": grab("Waitlist Actual") or 0,
    }


def fetch_counts(crn):
    return parse_counts(http(SEAT_URL.format(term=TERM, crn=crn)))


# ---------------------------------------------------------------- alerts


def ascii_only(s):
    return s.encode("ascii", "replace").decode("ascii")


def send_ntfy(title, body, urgent=True):
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return
    headers = {
        "Title": ascii_only(title),
        "Priority": "urgent" if urgent else "default",
        "Tags": "rotating_light" if urgent else "information_source",
    }
    if urgent and REGISTER_URL:
        headers["Click"] = REGISTER_URL
        headers["Actions"] = f"view, Open registration, {REGISTER_URL}"
    http(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"), headers=headers, method="POST")


def send_discord(title, body, urgent=True):
    hook = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not hook:
        return
    content = ("@everyone " if urgent else "") + f"**{title}**\n{body}"
    http(
        hook,
        data=json.dumps({"content": content}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )


def github_api(path, payload, method="POST"):
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not token or not repo:
        return None
    out = http(
        f"https://api.github.com/repos/{repo}/{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
        },
        method=method,
    )
    return json.loads(out) if out else None


def open_issue(title, body):
    mention = os.environ.get("MENTION", "").strip()
    prefix = f"@{mention} " if mention else ""
    res = github_api("issues", {"title": title, "body": prefix + body.replace("\n", "  \n")})
    return res.get("number") if res else None


def close_issue(number, comment):
    if not number:
        return
    github_api(f"issues/{number}/comments", {"body": comment})
    github_api(f"issues/{number}", {"state": "closed"}, method="PATCH")


def safely(fn, *args, **kwargs):
    """One broken alert channel must never stop the others or the loop."""
    try:
        return fn(*args, **kwargs)
    except Exception as exc:  # noqa: BLE001
        log(f"alert channel {fn.__name__} failed: {exc}")
        return None


# ------------------------------------------------------------- the watch


def is_open(section, counts):
    if counts["seats"] <= 0:
        return False
    # A seat that shows while people are waitlisted is being held for them.
    if counts["waitlisted"] > 0 and not section.get("alert_with_waitlist"):
        return False
    return True


def open_message(section, counts):
    n = counts["seats"]
    title = f"Seat open: {label_of(section)}"
    lines = [f"Class: {section.get('name') or label_of(section)}"]
    if section.get("when"):
        lines.append(f"Time: {section['when']}")
    lines.append(f"Open seats: {n} (CRN {section['crn']})")
    if section.get("swap_from"):
        lines.append(
            f"To switch: add CRN {section['crn']} and drop CRN "
            f"{section['swap_from']} in the same submit."
        )
    if REGISTER_URL:
        lines.append(f"Register: {REGISTER_URL}")
    lines.append(f"Checked {now_ny():%a %b %d, %I:%M:%S %p} ET.")
    return title, "\n".join(lines)


def poll_once(state):
    """Check every section once. Returns how many could not be read."""
    failed = 0
    for section in SECTIONS:
        crn = section["crn"]
        st = state.setdefault(crn, {"open": False, "notified_at": 0.0, "issue": None})
        try:
            counts = fetch_counts(crn)
        except Exception as exc:  # noqa: BLE001
            failed += 1
            log(f"{label_of(section)}: could not read ({exc})")
            continue

        log(
            f"{label_of(section)}: {counts['seats']} open "
            f"({counts['enrolled']}/{counts['capacity']}, {counts['waitlisted']} waitlisted)"
        )
        opened = is_open(section, counts)
        now = time.time()

        if opened and not st["open"]:
            title, body = open_message(section, counts)
            log(f"ALERT {title}")
            safely(send_ntfy, title, body)
            safely(send_discord, title, body)
            st["issue"] = safely(open_issue, title, body)
            st["notified_at"] = now
        elif opened and now - st["notified_at"] >= REMIND_MINUTES * 60:
            title, body = open_message(section, counts)
            title = "Still open: " + label_of(section)
            log(f"REMINDER {title}")
            safely(send_ntfy, title, body)
            safely(send_discord, title, body)
            st["notified_at"] = now
        elif not opened and st["open"]:
            msg = f"The seat in {label_of(section)} is gone again."
            log(msg)
            safely(send_ntfy, "Seat gone: " + label_of(section), msg, urgent=False)
            safely(send_discord, "Seat gone: " + label_of(section), msg, urgent=False)
            safely(close_issue, st["issue"], msg)
            st["issue"] = None

        st["open"] = opened
    return failed


def test_alert():
    """Send a marked test alert through every configured channel."""
    section = SECTIONS[0]
    _, body = open_message(section, {"seats": 1})
    title = f"TEST alert: {label_of(section)}"
    body = "This is a test. No seat is open.\n\n" + body
    for name, env in (("ntfy", "NTFY_TOPIC"), ("Discord", "DISCORD_WEBHOOK_URL")):
        log(f"{name}: {'configured' if os.environ.get(env, '').strip() else 'not set up'}")
    safely(send_ntfy, title, body)
    safely(send_discord, title, body)
    number = safely(open_issue, title, body)
    if number:
        log(f"GitHub issue #{number} opened")
        safely(close_issue, number, "Test finished. The watcher keeps running.")
        return 0
    log("GitHub issue could not be opened")
    return 1


def main():
    if "--test-alert" in sys.argv[1:]:
        return test_alert()
    once = "--once" in sys.argv[1:]
    if now_ny().date() > STOP_AFTER:
        log(f"Past {STOP_AFTER}, the last day to add. Nothing left to watch.")
        return 0

    log(
        f"Watching {len(SECTIONS)} section(s), every {POLL_SECONDS:g}s"
        + ("" if once else f" for {RUN_MINUTES:g} min")
    )
    state = {}
    bad_polls = 0
    told_about_failures = False
    deadline = time.time() + RUN_MINUTES * 60

    while True:
        started = time.time()
        failed = poll_once(state)
        bad_polls = bad_polls + 1 if failed == len(SECTIONS) else 0

        if bad_polls >= FAILURES_BEFORE_ALERT and not told_about_failures:
            title = "Seat watch cannot read GMU's schedule"
            body = (
                f"The last {bad_polls} checks in a row failed, so no seats are "
                "being watched right now. Check the Actions log in the repo."
            )
            log(title)
            safely(send_ntfy, title, body, urgent=False)
            safely(send_discord, title, body, urgent=False)
            safely(open_issue, title, body)
            told_about_failures = True

        if once:
            return 1 if failed else 0
        if now_ny().date() > STOP_AFTER:
            log("Reached the stop date. Exiting.")
            return 0
        pause = POLL_SECONDS - (time.time() - started)
        if time.time() + max(pause, 0) >= deadline:
            log("Run window finished. Handing over to the next run.")
            set_output("chain", "true")
            return 0
        if pause > 0:
            time.sleep(pause)


if __name__ == "__main__":
    sys.exit(main())
