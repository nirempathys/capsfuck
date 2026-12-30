#!/data/data/com.termux/files/usr/bin/bash
# capsfuck installer — paste satu baris, sisanya otomatis.
set -u

REPO="${CAPSFUCK_REPO:-nirempathys/capsfuck}"
BRANCH="${CAPSFUCK_BRANCH:-main}"
RAW="https://raw.githubusercontent.com/$REPO/$BRANCH"
DIR="${CAPSFUCK_DIR:-$HOME/capsfuck}"

B=$'\033[1m'; D=$'\033[2m'; R=$'\033[0m'
CY=$'\033[36m'; GR=$'\033[32m'; YL=$'\033[33m'; RD=$'\033[31m'

say() { printf "  %s\n" "$1"; }
ok() { printf "  %s%s%s\n" "$GR" "$1" "$R"; }
warn() { printf "  %s%s%s\n" "$YL" "$1" "$R"; }
die() { printf "  %s%s%s\n" "$RD" "$1" "$R"; exit 1; }

printf "\n%s capsfuck installer %s\n\n" "$B" "$R"

case "$(uname -o 2>/dev/null)" in
  Android) ;;
  *) warn "ini bukan Termux. lanjut kalau kamu yakin." ;;
esac

if ! command -v pkg >/dev/null 2>&1; then
  warn "pkg tidak ada. ini bukan Termux?"
fi

say "cek python"
if command -v python3 >/dev/null 2>&1; then
  ok "python3 $(python3 -V 2>&1 | cut -d' ' -f2)"
else
  say "python belum ada, install"
  pkg install -y python >/dev/null 2>&1 || die "gagal install python"
  ok "python3 terpasang"
fi

if ! command -v curl >/dev/null 2>&1; then
  pkg install -y curl >/dev/null 2>&1
fi

say "cek root"
HAS_ROOT=0
if command -v su >/dev/null 2>&1 && su -c id >/dev/null 2>&1; then
  HAS_ROOT=1
  ok "root tersedia"
else
  warn "tanpa root, browser harus dipasang manual"
fi

say "ambil source"
if [ -d "$DIR/.git" ]; then
  (cd "$DIR" && git pull -q --ff-only) || true
else
  rm -rf "$DIR"
  mkdir -p "$DIR"
  if command -v git >/dev/null 2>&1; then
    git clone -q --depth 1 -b "$BRANCH" "https://github.com/$REPO.git" "$DIR" \
      || die "clone gagal"
  else
    curl -fsSL "$RAW/archive/$BRANCH.tar.gz" -o /tmp/capsfuck.tgz \
      || die "download gagal"
    tar -xzf /tmp/capsfuck.tgz -C "$DIR" --strip-components=1 || die "extract gagal"
    rm -f /tmp/capsfuck.tgz
  fi
fi
ok "$DIR"

say "install module python"
python3 -m pip install -q --upgrade pip >/dev/null 2>&1 || true
python3 -m pip install -q fastapi uvicorn loguru || die "pip gagal"
ok "fastapi uvicorn loguru"

say "cloudflared"
CF="$HOME/.capsfuck/bin/cloudflared"
if [ ! -x "$CF" ]; then
  mkdir -p "$HOME/.capsfuck/bin"
  case "$(uname -m)" in
    aarch64|arm64|armv8l) A=arm64 ;;
    armv7l|arm) A=arm ;;
    x86_64|amd64) A=amd64 ;;
    *) A=386 ;;
  esac
  curl -fsSL "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$A" -o "$CF" \
    || die "download cloudflared gagal"
  chmod +x "$CF"
fi
"$CF" --version >/dev/null 2>&1 && ok "$("$CF" --version 2>&1 | head -1)" || warn "cloudflared gagal jalan"

APK="$DIR/clone/build/capsfuck.apk"

if [ "$HAS_ROOT" = "1" ]; then
  say "install browser"
  if [ -f "$APK" ]; then
    dst=/data/local/tmp/capsfuck.apk
    su -c "cp '$APK' $dst" >/dev/null 2>&1
    if su -c "pm install -r -g $dst" 2>&1 | grep -q Success; then
      ok "browser terpasang"
    else
      warn "install browser gagal, cek manual"
    fi
  else
    warn "apk tidak ada di $APK"
  fi
else
  say "browser manual"
  if [ ! -f /sdcard/capsfuck.apk ]; then
    warn "taruh APK di /sdcard/capsfuck.apk"
    warn "kalau belum bisa akses storage: termux-setup-storage lalu izinkan"
    if [ -f "$APK" ]; then
      cp "$APK" /sdcard/capsfuck.apk 2>/dev/null && ok "apk disalin ke /sdcard/capsfuck.apk"
    fi
  else
    ok "apk ada di /sdcard/capsfuck.apk"
  fi
fi

say "shortcut"
SH="$PREFIX/bin/capsfuck"
mkdir -p "$PREFIX/bin"
cat > "$SH" <<EOF
#!/data/data/com.termux/files/usr/bin/bash
exec python3 "$DIR/capsfuck" "\$@"
EOF
chmod +x "$SH"
if ! grep -q "capsfuck" "$HOME/.bashrc" 2>/dev/null; then
  printf '\n# capsfuck\nalias cf="capsfuck"\n' >> "$HOME/.bashrc"
fi
ok "capsfuck (alias: cf)"

CONF="$DIR/config.json"
if ! python3 -c "import json,sys;sys.exit(0 if json.load(open('$CONF'))['sid'] else 1)" 2>/dev/null; then
  printf "\n%s isi dulu %s\n" "$B" "$R"
  python3 "$DIR/capsfuck" setup || true
fi

printf "\n%s siap %s\n" "$GR" "$R"
say "capsfuck status"
say "capsfuck start"
say "capsfuck stats"
say "capsfuck stop"
printf "\n"
