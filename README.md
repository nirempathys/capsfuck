# capsfuck

Turnstile solver for Android. WebView farm running as a background service, no
activity, no visible window. Exposes an HTTP API locally and through a
Cloudflare quick tunnel.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/nirempathys/capsfuck/main/install.sh | bash
```

The installer detects Python (installs it when missing), fetches cloudflared for
the device architecture, installs the Python modules, and drops a `capsfuck`
command plus a `cf` alias into `~/.bashrc`. With root it installs the browser
APK automatically; without root it expects the APK at `/sdcard/capsfuck.apk`
(run `termux-setup-storage` first if storage is not reachable).

After installing, `capsfuck setup` asks for a SID and an optional proxy, then
starts everything.

## Usage

```bash
capsfuck            # status
capsfuck start      # browser, server, tunnel
capsfuck stop       # stop all of it
capsfuck stats      # success / failure / average / rate
capsfuck link       # public URL
capsfuck set sid probe9
capsfuck set proxy http://user:pass@host:port
```

## API

Full reference with request and response bodies: [`docs.html`](docs.html).
Served at `/docs.html` while the server runs.

```bash
curl "https://r<sid>.abc-tunnel.us/turnstile?url=https://example.com&sitekey=0xAAAA"
curl "https://r<sid>.abc-tunnel.us/result?id=<task_id>"
```

```
POST /solve      unified submit; dispatch by "type"
GET  /turnstile  shortcut for type=turnstile
GET  /recaptchav2, /recaptchav2invisible, /recaptchav2enterprise
GET  /recaptchav3, /recaptchav3enterprise
GET  /hcaptcha   shortcut for type=hcaptcha
GET  /cloudflare harvest cf_clearance
GET  /result     poll; 202 process, 200 token, 500 fail
GET  /health     worker count, sid, proxy flag, types, stats
GET  /stats      aggregated history, per-SID breakdown
GET  /docs.html  API reference page
```

### Types

| type | status | returns |
|---|---|---|
| `turnstile` | working | token |
| `recaptcha` v2 | working | token |
| `recaptcha` v2 invisible | working | token |
| `recaptcha` v2 enterprise | working | token |
| `recaptcha` v3 / v3 enterprise | working | token |
| `hcaptcha` | working | token |
| `cloudflare`, `datadome`, `perimeterx`, `akamai`, `awswaf` | cookie harvest | cookie JSON |

The widget templates are served at the target origin through CDP `Fetch`
interception, not from `data:` URLs. reCAPTCHA and hCaptcha reject a null origin,
which is why a `data:` stub never returns a token; intercepting the real page
request keeps the origin intact and the widget behaves normally.

Measured on this device: 20 mixed tasks (turnstile + reCAPTCHA v2 + hCaptcha)
finish in 19 s, 20/20. Single solves: turnstile 3.9 s, reCAPTCHA v2 8.0 s,
hCaptcha 7.0 s.

Cookie types depend on the target actually issuing the clearance cookie to a
WebView user agent.


### Behaviour under load

Submissions go through a bounded queue. Worker count comes from RAM unless
`workers` is set in `config.json`; when the device is under pressure the pool
resets idle workers and shrinks itself instead of failing requests.

```
POST /solve          -> 202 accepted (queued), 429 when the queue is full
GET  /result         -> 202 queued/process, 200 token, 408 timeout, 500 fail
POST /cancel?id=     -> drops a queued task
GET  /queue          -> workers, idle, running, queued, capacity
GET  /health         -> the same plus RAM, pressure and stats
```

A task whose worker dies mid-solve is retried on a healthy worker instead of
returning an error. A renderer that stops responding is detected by an in-app
heartbeat and the worker process restarts itself, so a stuck tab cannot poison
the pool. Tasks never disappear: every submission ends as success, error,
timeout or cancelled.

Two separate limits govern throughput and both are configurable:

- `max_concurrent` caps how many solves run at once. Oversubscribing the
  renderers makes Turnstile return no token at all, so extra tasks wait in the
  queue instead of failing. On a 7 GB phone with the WebView farm, 4 is the
  measured ceiling.
- `workers` caps how many browser processes exist. More workers than the ceiling
  only costs RAM.

Measured on a 7 GB device: 4 concurrent solves of a managed sitekey finish 4/4
in 14 s; 10 submissions with `max_concurrent: 4` land 8-10 tokens instead of
failing; single solves run 9-16 s. Queue cap, cancel, duplicate polls, unknown
ids and worker-death retry all behave.

## Configuration

`config.json`:

```json
{
  "sid": "",
  "proxy": "",
  "workers": 20,
  "width": 180,
  "height": 320,
  "port": 5032,
  "task_timeout": 25
}
```

- `workers` — 20 maximum, one WebView process each.
- `width` / `height` — overlay size. Keep it above roughly `200x300`; a
  degenerate viewport makes Chromium suspend the renderer.
- `proxy` — optional. Format `http://user:pass@host:port`. With it empty, each
  SID derives its own exit port from the base host so instances rotate IPs.
  A `{sid}` placeholder is supported: `http://user-{sid}:pass@host:80`.

## How it works

```
cloudflared quick tunnel  ->  https://r<sid>.abc-tunnel.us
uvicorn :5032
20 worker processes, one WebView and one CDP port each
```

Each WebView lives in its own process because Android refuses to share a WebView
data directory across processes. The view is a 180x320 overlay at alpha 0.01: it
counts as visible to Chromium, so the renderer is never throttled, but nothing
shows on screen.

The public host is stable while the underlying quick tunnel is not. A watchdog
respawns cloudflared, registers the new URL against the tunnel worker, and the
`r<sid>.abc-tunnel.us` address keeps working.

## Layout

```
capsfuck.apk      prebuilt browser
capsfuck          CLI
install.sh        one-line installer
main.py           HTTP server
docs.html         API reference
config.json       configuration
utils/            cdp, worker, pool, routes, stats, tunnel, config, logger
android/          browser source and build script
```

Rebuild the APK after changing `android/`:

```bash
cd android && ANDROID_JAR=/path/to/android.jar bash build.sh
```

## Measured

20 workers on a 7 GB device: 20 parallel solves complete in about 5.5 seconds,
100% success on the Cloudflare test sitekey. Roughly 5 GB of RSS across the
twenty renderers.

## Notes

- Quick tunnels are short-lived by design. `capsfuck status` shows whether the
  tunnel process is alive; if the local `/health` answers but the public host
  returns 530, restart with `capsfuck start`.
- Managed challenges can hold a renderer for up to a minute. Only that worker
  stalls; the rest of the pool keeps serving.
- Statistics persist in `logs/capsfuck.db` (SQLite).

MIT licensed.
