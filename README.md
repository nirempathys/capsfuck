# capsfuck

Turnstile solver buat Android. WebView farm, tanpa activity, jalan di background.

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/nirempathys/capsfuck/main/install.sh | bash
```

Installer cek sendiri: python, curl, cloudflared, root. Kalau root ada, browser
langsung dipasang. Kalau tidak, taruh APK di `/sdcard/capsfuck.apk` (pakai
`termux-setup-storage` dulu kalau belum bisa akses storage), lalu install manual.

Setelah itu `capsfuck setup` nanya SID dan proxy. SID wajib, proxy opsional.

## Pakai

```bash
capsfuck            # status
capsfuck start      # nyalain browser + server + tunnel
capsfuck stop       # matiin semua
capsfuck stats      # statistik
capsfuck link       # URL publik
capsfuck set sid xyz
capsfuck set proxy http://user:pass@host:port
```

Alias `cf` otomatis ditambah ke `.bashrc`.

Status menunjukkan sid, proxy, mode (root/manual), jumlah worker, pid server,
URL tunnel, dan ringkasan sukses/gagal.

## API

```bash
curl "https://r<sid>.abc-tunnel.us/turnstile?url=https://target.com&sitekey=0xAAAA"
# {"task_id":"...","status":"accepted","workers":16}

curl "https://r<sid>.abc-tunnel.us/result?id=<task_id>"
# 202 proses
# 200 {"status":"success","value":"<token>","elapsed":1.8}
# 500 gagal
```

Param: `url`, `sitekey` (wajib), `action`, `cdata`, `timeout`, `sid`.

Endpoint lain: `/health`, `/stats`.

## Proxy

`config.json` → `proxy`. Format `http://user:pass@host:port`.

Kalau `proxy` kosong, tiap SID dapat nomor port sendiri dari base port yang sama
(`{host}:{port+sid_hash}`), jadi tiap instance keluar lewat IP berbeda. Bisa juga
pakai placeholder `{sid}`:

```json
"proxy": "http://user-{sid}:pass@p.webshare.io:80"
```

## Config

```json
{
  "sid": "",
  "proxy": "",
  "workers": 16,
  "width": 400,
  "height": 720,
  "port": 5032,
  "task_timeout": 25
}
```

`workers` maksimal 16 (APK punya 16 proses). `width`/`height` = ukuran overlay
WebView; jangan turunkan di bawah ~200x300, renderer bisa di-suspend Chromium.

## Isi repo

```
capsfuck          CLI
install.sh        installer satu baris
main.py           server FastAPI
config.json       config
utils/            cdp, worker, pool, routes, stats, tunnel, config, logger
clone/            source APK (Java) + build.sh
docs/             TUNNELABC.md
```

APK `capsfuck.apk` ikut di `clone/build/`.

## Cara kerja

```
cloudflared quick tunnel → https://r{sid}.abc-tunnel.us
uvicorn :5032
16 proses worker, tiap proses 1 WebView + 1 port CDP
```

Tiap worker proses terpisah karena WebView tidak boleh multi-proses dengan data
dir sama. WebView-nya overlay 400x720 alpha 0.01 — kelihatan "ada" buat Chromium
(tidak di-suspend) tapi tidak kelihatan di layar.

## Catatan

- Quick tunnel Cloudflare hidup terbatas (~1 menit per koneksi pada device ini) dan
  watchdog langsung respawn + register ulang, jadi URL publik tetap sama.
- RAM ~250-700 MB per WebView. 16 worker ≈ 5 GB.
- Kalau server jalan tapi `/health` 200 dari lokal dan 530 dari publik, berarti
  cloudflared sedang mati — `capsfuck start` lagi.
- Statistik disimpan di `logs/capsfuck.db` (sqlite), bukan di memori.
