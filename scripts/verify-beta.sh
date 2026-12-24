#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
OUT="${SUNNO_OUT:-$ROOT/dist}"
VERSION="$(cat Beta/version.txt)"
TEMP="$(mktemp -d)"
trap 'rm -rf "$TEMP"' EXIT
(cd "$OUT" && shasum -a 256 -c SHA256SUMS)
ditto -x -k "$OUT/Sunno-Beta-$VERSION-macOS-arm64.zip" "$TEMP"
APP="$TEMP/Sunno Beta.app"
ENGINE="$APP/Contents/Resources/engine"
codesign --verify --deep --strict "$APP"
test "$(plutil -extract CFBundleIdentifier raw "$APP/Contents/Info.plist")" = com.desigrit.sunno.beta
test "$(plutil -extract SunnoReleaseVersion raw "$APP/Contents/Info.plist")" = "$VERSION"
if plutil -extract SUFeedURL raw "$APP/Contents/Info.plist" 2>/dev/null; then exit 1; fi
for BINARY in "$APP/Contents/MacOS/SunnoBeta" "$ENGINE/python/bin/python3" "$ENGINE"/*-service/.build/release/*-service; do
  lipo "$BINARY" -verify_arch arm64
  codesign --verify --strict "$BINARY"
done
cd "$ENGINE"
export PYTHONDONTWRITEBYTECODE=1
python/bin/python3 -B - <<'PY'
import subprocess
import av, sherpa_onnx, onnxruntime, soxr
from Beta.bench import cases
from Beta.engines import METHODS
from server.asr_whisperkit import _exchange
assert len(METHODS) == 15
assert len(list(cases("endurance"))) == 121
with subprocess.Popen(["beta-service/.build/release/beta-service"],stdin=-1,stdout=-1) as p:
    assert _exchange(p,dict(op="probe"))["version"] == "0.18.8"
PY
python/bin/python3 -B -m Beta.run --suite smoke --methods zip --output "$TEMP/check"
python/bin/python3 -B - "$TEMP/check" <<'PY'
from pathlib import Path
import json, sys
out = next(Path(sys.argv[1]).glob("*/results.json"))
data = json.loads(out.read_text())
assert data["summary"]["zip"]["issues"] == 0
assert data["summary"]["zip"]["first"] > 0
assert out.with_name("Report.html").stat().st_size > 2000
print("Packaged speech and report passed")
PY
codesign --verify --deep --strict "$APP"
