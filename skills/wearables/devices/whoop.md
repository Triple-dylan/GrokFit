# Whoop

Checked against developer.whoop.com (OAuth, Getting Started and API pages), 2026-12-01; refresh failure modes checked against live box logs and Whoop community reports, 2026-12-22. Whoop API v1 is no longer supported; use v2.

## For you (about 10 minutes)

**Prefer zero DIY OAuth?** Check the Grok Bot plugin marketplace for a managed wearable connector — **Memory.fit** (marketplace id `96252749`, unverified). That option handles Whoop sign-in and token upkeep for you. Use DIY below only if you want GrokFit talking to Whoop through your own developer app.

1. Go to developer.whoop.com and sign in with your Whoop account. Open the **Developer Dashboard** and create a team if asked. Already made a Whoop app? Reuse it: check steps 3 and 4 match, then skip to step 5. (Whoop allows up to 5 apps per account.)
2. Create an app. Name: "GrokFit (personal)".
3. Scopes: tick **read:recovery, read:cycles, read:sleep, read:workout, read:profile, read:body_measurement**, and **offline** (without offline, Whoop gives no refresh token and you get disconnected every hour).
4. Redirect URI: an **https** address. Simpler options if you do not already own a domain:
   - A free **GitHub Pages** page (even a one-line `index.html` repo) such as `https://yourname.github.io/whoop-callback/` — the page never needs to load successfully; Whoop only redirects the browser there.
   - Any https URL you control (Netlify/Cloudflare Pages work the same way).
   - Whoop's docs show forms like `https://…` or `whoop://…`. They do not list `http://localhost` as allowed, so only use localhost if the dashboard accepts it.
   Write the redirect URI down exactly: the Bot must use the same string.
5. Save. Copy the **Client ID** and **Client Secret**.
6. Tell your Bot "connect Whoop". Paste the ID, secret and redirect URI into the secure secret card when it asks, never into chat.
7. The Bot sends you a Whoop link. Open it, sign in, approve. Your browser lands on the redirect address (an error page is fine). Copy the **whole address** from the address bar and paste it into the secure secret card. Do this within a few minutes: the code in it expires fast.
8. The Bot confirms it can see last night's sleep and recovery. Done.

## Why Whoop disconnects (read this once)

Whoop OAuth2 uses **single-use rotating refresh tokens**. Every successful refresh **invalidates** the previous refresh token and returns a new pair. There is **no grace period** on Whoop's side.

Two failure modes kill the connection:

1. **Parallel refreshes.** Two processes POST the same refresh token; the first wins and rotates; the second gets HTTP 400 (`invalid_request` / `invalid_grant`).
2. **Dropped connection mid-refresh.** Whoop accepts the refresh and rotates server-side, but the TCP response never reaches the client (`RemoteDisconnected`, `IncompleteRead`, short client timeout, or a 502 after rotation). The new token is lost; the old one is already dead. The next refresh returns HTTP 400 forever until browser re-authorization.

Live evidence (Dylan's box, Dec 17–22 2026): 36+ GET retries for `IncompleteRead` / `RemoteDisconnected` on the Whoop API path; twice a refresh POST hit `RemoteDisconnected`, then every later refresh returned HTTP 400 until a browser re-auth (`--exchange`). The daily keepalive that called `--refresh` near access-token expiry was one of those two killers.

### What client-side hardening fixes vs cannot fix

| Client can harden | Client cannot fix alone |
| --- | --- |
| Serialize refreshes with a file lock | Whoop's lack of refresh-token grace period |
| `Connection: close`, full body buffering, 60s token timeout | A network path that drops mid-response after Whoop already rotated |
| Skip refresh when the access token is still valid | Unattended browser re-auth when an approval card expires unanswered |
| Mark auth dead after mid-drop / HTTP 400 so routines stop hammering | Recovering a refresh token that never reached disk |
| Prefer `--health` (lightweight GET) for keepalive instead of forced rotation | DIY https redirect setup friction (use Memory.fit if that is the blocker) |

**Realistic expectation:** if the refresh response is lost after Whoop rotates, you **must** open the Whoop authorize link again. Routines must not pause; they should alert the same day and keep coaching from `program.md` while re-auth is pending. Do not expect unattended browser login to always finish without you.

## Hardened token helper (`whoop.py`)

Use the script next to this guide: `skills/wearables/devices/whoop.py` (after setup: `/workspace/grokfit/skills/wearables/devices/whoop.py`). It is the only supported way to refresh and call Whoop from GrokFit routines. Unit tests: `python3 -m unittest skills.wearables.devices.test_whoop` from the repo root.

What the helper does:
- Exclusive `fcntl.flock` on `tokens.lock` around every token read, refresh and code exchange.
- HTTPS via stdlib `http.client` with **`Connection: close`**, full response buffering, TCP_NODELAY best-effort, **60s** timeout on token POSTs (API GETs stay at 30s). No third-party HTTP deps.
- Refuses to overwrite `tokens.json` unless both `access_token` and `refresh_token` are present.
- Backs up `tokens.json` to `tokens.json.prev`, then writes with tempfile + `fsync` + `os.replace` (chmod 0600).
- Never blindly retries a failed refresh with the same single-use refresh token. Re-reads `tokens.json` under the lock in case another process already saved a fresh pair.
- On mid-refresh drop or token HTTP 400/401: writes `auth_dead.json`, prints `WHOOP AUTH FAILED: re-authorize`, exits **2**. Later calls short-circuit on the dead marker (no HTTP 400 hammer loop). Cleared only by a successful `--exchange` (or a successful refresh that somehow obtained a new pair).
- `--health`: for keepalive. If access is still valid, does a lightweight GET (`/v2/user/profile/basic`) and **does not rotate**. Refreshes only when access is near expiry or the GET returns 401.
- `--refresh`: refreshes only if access is within 120s of expiry (or already expired). Prefer this once before multi-endpoint pulls; do **not** use it as the keepalive probe.
- `--force-refresh`: always rotates (manual / recovery only).
- On GET HTTP 401: one locked force-refresh, then retry the GET once.
- Read-only GETs retry up to 3 times with backoff on transient drops.
- `--status` prints dir, dead-token state, token age/expiry only (no secrets). Logs redact tokens and client secrets.

### Where secrets live

Default: `~/.grokfit/whoop/` (override with `GROKFIT_WHOOP_DIR`), never under `/workspace`:
- `client.json`: `client_id`, `client_secret`, `redirect_uri` (chmod 0600).
- `tokens.json`: written only by the helper.
- `tokens.json.prev`, `tokens.lock`, `refresh.log`, `auth_dead.json`: managed by the helper.

**Legacy layout:** older boxes used `~/.whoop/` with `app.json` (same fields as `client.json`) and `tokens.json` that used `obtained_at` + `expires_in` instead of `expires_at`. If `GROKFIT_WHOOP_DIR` is unset and `~/.grokfit/whoop/` has no client/tokens, the helper auto-selects `~/.whoop/` and accepts `app.json` + legacy token fields. Safe migration when ready:
1. `mkdir -p ~/.grokfit/whoop && chmod 700 ~/.grokfit/whoop`
2. Copy `app.json` → `~/.grokfit/whoop/client.json` (chmod 0600) and copy `tokens.json` / `tokens.json.prev` if present.
3. Point routines at the repo `whoop.py`; leave `GROKFIT_WHOOP_DIR` unset (modern path wins once populated) or set it explicitly to `~/.grokfit/whoop`.
4. Run `whoop.py --status` then `whoop.py --health`. Do not run two helpers against the same tokens in parallel.

Commands:
```text
python3 /workspace/grokfit/skills/wearables/devices/whoop.py --status
python3 /workspace/grokfit/skills/wearables/devices/whoop.py --health
python3 /workspace/grokfit/skills/wearables/devices/whoop.py --exchange <code>
python3 /workspace/grokfit/skills/wearables/devices/whoop.py --refresh
python3 /workspace/grokfit/skills/wearables/devices/whoop.py --force-refresh
python3 /workspace/grokfit/skills/wearables/devices/whoop.py get /v2/recovery --start ... --end ... --limit 25
```

**Keepalive** must use `--health` (not `--refresh` / `--force-refresh`). **Before any multi-endpoint pull** (morning, evening, daytime watch, weekly recap): run `--refresh` **once, sequentially**, then `get` each path one after another. Never open parallel Whoop API calls that might each try to refresh.

## For the Bot
- Authorize: `https://api.prod.whoop.com/oauth/oauth2/auth` with `response_type=code`, `client_id`, `redirect_uri` (exactly as on the dashboard), `scope` (the scopes above, space-separated, including `offline`) and a random `state` of exactly 8 characters. Check `state` in the returned address, then take `code` from it.
- Code exchange: run `whoop.py --exchange <code>` (or the equivalent POST to `https://api.prod.whoop.com/oauth/oauth2/token` with `grant_type=authorization_code`, `code`, `redirect_uri`, `client_id`, `client_secret`). Save both tokens only through the helper's atomic write. Exchange clears `auth_dead.json`.
- Refresh: only via `whoop.py --refresh` / `--force-refresh` / the locked step inside `get` or `--health`. A refresh invalidates the old access and refresh tokens; a second refresh at the same time fails. Always one at a time, always save the new refresh token at once.
- Keepalive / connection probe: `whoop.py --health` only.
- Refresh failure (HTTP 400 on the token URL, mid-refresh drop, `auth_dead=yes` on `--status`, or exit code 2 / `WHOOP AUTH FAILED: re-authorize`): do not retry the same refresh token. Re-authorize immediately using the Authorize URL above, per `grokfit-wearables` rule 6. Prefer the user's saved browser login. If a routine run cannot complete the login on its own, surface the re-auth to the user the **same day** (one short ask for the redirect address in the secure secret card). Never let a broken Whoop connection sit unaddressed across multiple days, and never pause routines while re-auth is pending. Unattended approval cards can expire — that is expected; alert promptly instead of waiting.
- Data: use `whoop.py get` against base `https://api.prod.whoop.com/developer`. Paths: `/v2/recovery`, `/v2/activity/sleep`, `/v2/cycle`, `/v2/activity/workout`. Params: `start`, `end` (ISO date-times), `limit` (max 25), `nextToken` (from the response's `next_token`). Results are in `records`. Use only records with `score_state` `SCORED`.
- Map: `score.recovery_score` to `recovery_pct`, `score.hrv_rmssd_milli` to `hrv_ms` (rounded), `score.resting_heart_rate` to `rhr_bpm`, sleep `score.stage_summary.total_in_bed_time_milli` minus `total_awake_time_milli` (converted to hours) to `sleep_hours`, workouts to `session_done`. Skip naps when picking last night's sleep.
- Still to confirm on first run: the code-exchange body format (try form-encoded first, then JSON) and which redirect addresses the dashboard accepts.

## Known quirks
- Racket and paddle sports get mixed up: pickleball often comes through as "squash" or as an unlabeled activity (`sport_id` -1). Log what the user actually played, inferring from duration, heart rate and their usual sports; ask only if you cannot tell.
- Recovery and sleep can rescore hours after a partial early score, and the change can be large. Act only on records with `score_state` `SCORED`, re-pull recent days on every run, and correct anything you said that a rescore changed.
