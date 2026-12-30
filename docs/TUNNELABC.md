# Tunnel Setup Guide — cloudflared (dari GitHub) + script pastebox → `r{sid}.abc-tunnel.us`

Panduan lengkap buat agent lain biar bisa setup tunnel publik ke service lokal
(full tunnel) dengan URL tetap `r{sid}.abc-tunnel.us`.

> ⚡ **Cepet**: script watchdog & tunnel diambil dari pastebox.sbs (link §3),
> gak perlu nulis ulang. `cloudflared` di-download dari GitHub release (bukan dari
> bundle mana pun).

---

## 0. Arsitektur

```
[client internet]
      │  GET https://r{sid}.abc-tunnel.us/...
      ▼
worker abc-tunnel.us  (register shortId → URL tetap)
      │  (reverse proxy)
      ▼
cloudflared quick tunnel  (URL trycloudflare.com, ganti tiap respawn)
      │
      ▼
127.0.0.1:{PORT}  ← service lokal (full tunnel / solver / dll)
```

- `cloudflared tunnel --url http://127.0.0.1:{PORT}` → dapet URL trycloudflare sementara.
- Watchdog register URL sementara ke worker `https://abc-tunnel.us/api/tunnel/register`
  pake `shortId` (**TANPA huruf `r`**). Worker yang nambahin `r` depan → publik:
  **`https://r{sid}.abc-tunnel.us`**.
- Kalau tunnel mati / URL berubah, watchdog auto-respawn + re-register. URL publik
  `r{sid}.abc-tunnel.us` **tetap sama**.

---

## 1. Prasyarat

- Linux (amd64), `python3`, `curl`. Bisa non-root (semua user-space, gak perlu sudo).

---

## 2. Install cloudflared dari GitHub

```bash
mkdir -p ~/.tunnel/bin

curl -sL \
  https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 \
  -o ~/.tunnel/bin/cloudflared

chmod +x ~/.tunnel/bin/cloudflared
~/.tunnel/bin/cloudflared --version   # contoh: cloudflared version 2026.8.2
```

> Arsitektur beda? Ganti nama file: `cloudflared-linux-arm64` / `cloudflared-linux-arm`
> (cek release page GitHub).

---

## 3. Ambil script dari pastebox.sbs

| File | Link | Fungsi |
|---|---|---|
| **tunnel.py** | https://pastebox.sbs/pastebox/api/view?id=iRHpr | Multi-tunnel manager (bisa by-pass `TUNNELS` env, state di `tunnels.json`) |
| **watchdog (worker)** | https://pastebox.sbs/pastebox/api/view?id=1mMqE | Watchdog satu tunnel: spawn cloudflared + register + auto respawn |

Contoh ambil + simpen:

```bash
mkdir -p ~/proxyqu-go && cd ~/proxyqu-go

# tunnel.py
curl -sL "https://pastebox.sbs/pastebox/api/view?id=iRHpr" -o raw_tunnel.json
python3 -c "import json,sys; print(json.load(open('raw_tunnel.json'))['paste']['content'])" > tunnel.py

# watchdog
curl -sL "https://pastebox.sbs/pastebox/api/view?id=1mMqE" -o raw_watchdog.json
python3 -c "import json,sys; print(json.load(open('raw_watchdog.json'))['paste']['content'])" > watchdog_tunnel.py

chmod +x tunnel.py watchdog_tunnel.py
```

> Isi paste itu JSON `{"paste": {"content": "...script..."}}` → di-extract pake python
> biar dapet file `.py` asli.

---

## 4. Konfigurasi & jalankan

### 4a. Pakai `watchdog_tunnel.py` (paling gampang, 1 tunnel)

```bash
# pastiin service lokal lo udah jalan di PORT tujuan dulu
curl -s http://127.0.0.1:20128/api/health   # contoh cek

cd ~/proxyqu-go
SID=nousgw PORT=20128 nohup python3 watchdog_tunnel.py > watchdog.log 2>&1 &
sleep 12
cat watchdog.log
# expect:
# [watchdog] nousgw start, target :20128 -> https://rnousgw.abc-tunnel.us
# [nousgw] https://xxxx-xxxx-xxxx.trycloudflare.com register=True public=https://rnousgw.abc-tunnel.us
```

- `SID` = shortId **tanpa `r`** → publik jadi `r{sid}.abc-tunnel.us` (`nousgw` → `rnousgw`).
- Script ini auto-strip `r` di depan SID kalau lo kecepetan nulis `rnousgw`.
- State ke-save: `~/proxyqu-go/{SID}.json` → `{shortId, port, public, url}`.
- Cek baris `CFBIN` di script watchdog — sesuaikan path binary cloudflared lo (§2).

### 4b. Pakai `tunnel.py` (multi-tunnel, 1 proses banyak service)

`tunnel.py` baca env `TUNNELS` format `nama:port,nama2:port2`. Default-nya `telesyncbeta:6969`.

```bash
cd ~/proxyqu-go
TUNNELS="telesyncbeta:6969" nohup python3 tunnel.py > tunnel.log 2>&1 &
```

State di `tunnels.json`. Note: versi Windows di paste itu pake `cloudflared.exe` —
kalau di Linux, edit baris `CFBIN` jadi `~/.tunnel/bin/cloudflared` (atau path binary lo).

---

## 5. Verifikasi end-to-end

```bash
# health / endpoint service via URL publik
curl -s https://rnousgw.abc-tunnel.us/api/health
# {"ok":true}

# kalau service punya dashboard, cek redirect
curl -sL -o /dev/null -w "%{http_code} -> %{url_effective}\n" https://rnousgw.abc-tunnel.us/dashboard
# 200 -> https://rnousgw.abc-tunnel.us/login

# solver captcha: cek /pool
curl -s https://r{sid}.abc-tunnel.us/pool
```

---

## 6. Troubleshooting

| Gejala | Sebab → Fix |
|---|---|
| 502 / 1016 (Origin DNS error) pas baru register | Propagasi DNS transient. Tunggu 10–30 detik, retry. Kalau persist cek log |
| `Tunnel not found for shortId` / register 404 | SID ke-register **dengan** `r`. Harus **tanpa** `r` (worker tambah sendiri) |
| register=False terus | Worker down / network. Cek: `curl -s https://abc-tunnel.us/api/health` |
| Port EADDRINUSE | Proses lama masih nge-bind. Kill: `pkill -f "cloudflared.*:{PORT}"`, `pkill -f custom-server.js` (pakai script, jangan kill shell sendiri) |
| `cloudflared: command not found` | Path binary salah. Cek `~/.tunnel/bin/cloudflared --version` |
| Tunnel cepat mati | `--retries 99` udah ada di script. Cek network outbound ke `trycloudflare.com` |
| Service gak punya `/api/health` | Ganti endpoint di fungsi `healthy()` watchdog → `/pool` atau `/` |
| Script paste versi Windows (`cloudflared.exe`) | Edit `CFBIN` jadi path binary Linux |

---

## 7. Multi-instance di 1 mesin

Tiap instance butuh `PORT` beda + `SID` beda:

```bash
SID=boxa PORT=5032 nohup python3 watchdog_tunnel.py > watchdog_a.log 2>&1 &
SID=boxb PORT=5033 nohup python3 watchdog_tunnel.py > watchdog_b.log 2>&1 &
```

SID bebas asal unik & tanpa `r` di awal. Publik otomatis `r{sid}.abc-tunnel.us`.

---

## 8. Catatan box ini (Hermes /opt/data)

- **Persisten**: simpen script + state di `/opt/data` (bukan `/tmp`), root FS reset tiap restart.
- **Cloudflared** udah terinstall dari GitHub di `/opt/data/.tunnel/bin/cloudflared`.
- **Restart** tinggal jalankan ulang service lokal, terus watchdog sesuai §4.

---

Selamat farming Tuan 😎
