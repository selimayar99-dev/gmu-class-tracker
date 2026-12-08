# GMU seat watch

Checks George Mason's public class search once a minute and alerts you the
moment a watched section has an open seat. It only reads public seat counts.
It never signs in to Patriot Web and never registers, drops or waitlists.

It stops on its own after the date in `sections.json` (the last day to add).

## Set up (about 3 minutes)

1. Create a **public** GitHub repo and upload everything in this folder,
   keeping the `.github/workflows/` folder path. Public repos get free
   Actions minutes; a private repo would burn through the free allowance
   in a day or two at this speed.
2. In the repo, open **Actions**, pick **GMU seat watch**, and press
   **Run workflow** once to start it now. After that it keeps itself running:
   each run polls for about 5 hours 40 minutes and then starts the next one.
   To read the current counts without starting a long run, press
   **Run workflow** with mode set to `check`. Mode `test-alert` sends a
   marked test alert through every channel, so you can confirm it reaches
   your phone.
3. Open the run's log. Within a minute you should see lines such as
   `ECE 321 lab 202 (Mon 1:30-2:45 pm): 0 open (24/24, 0 waitlisted)`.

## How you get alerted

- **GitHub (works with no setup):** the watcher opens an issue that mentions
  you, so you get GitHub's email and, with the GitHub mobile app installed
  and notifications on, a push on your phone. When the seat is gone again the
  issue is closed with a comment.
- **ntfy push (fastest, optional):** install the ntfy app, subscribe to a
  long random topic name, then add it as a repo secret named `NTFY_TOPIC`
  (Settings > Secrets and variables > Actions). Alerts arrive as urgent
  pushes within seconds.
- **Discord (optional):** add a channel webhook URL as the secret
  `DISCORD_WEBHOOK_URL`.

While a seat stays open, ntfy and Discord repeat the alert every 15 minutes.

## Change what is watched

Edit `sections.json`. Each section needs the CRN, a name and the meeting time; `swap_from`
is the CRN you would drop, and is only used in the alert text.

```json
{ "crn": "16801", "name": "ECE 445 lab 202", "when": "Fri 9:30-11:20 am", "swap_from": "16802" }
```

`poll_seconds` sets how often it checks. Please keep it at 30 or more.

## Test it yourself

```
python3 watch.py --once
```

prints the current counts once and exits.
