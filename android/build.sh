#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
cd "$(dirname "$0")"

PKG="com.capsfuck"
OUT="build/capsfuck.apk"
KS="build/capsfuck.keystore"
LIBS="${ANDROID_JAR:-$HOME/android-sdk/platforms/android-34/android.jar}"

for t in javac d8 aapt2 apksigner keytool zip; do
    command -v "$t" >/dev/null || { echo "missing: $t (pkg install openjdk-17 aapt2 d8 apksigner)"; exit 1; }
done
[ -f "$LIBS" ] || { echo "missing android.jar: $LIBS (set ANDROID_JAR=...)"; exit 1; }

rm -rf build/classes build/dex build/res.zip build/base.apk build/unsigned.apk "$OUT"
mkdir -p build/classes build/dex

echo "[1/5] javac"
javac -nowarn -source 8 -target 8 -bootclasspath "$LIBS" -d build/classes \
    $(find src -name '*.java')

echo "[2/5] d8"
d8 --min-api 26 --lib "$LIBS" --output build/dex $(find build/classes -name '*.class')

echo "[3/5] aapt2"
aapt2 compile --dir res -o build/res.zip
aapt2 link -o build/base.apk -I "$LIBS" --manifest AndroidManifest.xml \
    -R build/res.zip --auto-add-overlay --min-sdk-version 26 --target-sdk-version 34

echo "[4/5] package"
cp build/base.apk build/unsigned.apk
(cd build/dex && zip -q -j ../unsigned.apk classes.dex)

echo "[5/5] sign"
if [ ! -f "$KS" ]; then
    keytool -genkeypair -keystore "$KS" -storepass android -keypass android \
        -alias capsfuck -keyalg RSA -keysize 2048 -validity 10000 \
        -dname "CN=capsfuck" >/dev/null 2>&1
fi
apksigner sign --ks "$KS" --ks-pass pass:android --key-pass pass:android \
    --ks-key-alias capsfuck --out "$OUT" build/unsigned.apk

echo "ok $OUT ($(du -h "$OUT" | cut -f1))"
