#!/usr/bin/env bash
# ht_lite_run.sh NRO TOML SECONDS NAME [CACHE_DIR]
#
# One Hydro Thunder test run on the Switch Lite (results land in out/lite/NAME/net.log):
#   wake + hbmenu (lite.hbmenu()), Sphaira (hbmenu's first tile) by the ESP32's A,
#   FTP (Sphaira, 10.0.0.119:5000): the SD's logs/rex/*.log and pipeline_list.bin back into out/lite/<NAME>/sd_before/,
#   TOML up as hydro-thunder.toml, CACHE_DIR's deko3d_shaders.bin(.idx) up when given,
#   '+' back to hbmenu, ESP32 'y' (netloader), nxlink -s of NRO (never FTP'd) for SECONDS, then the game closed.
# Logs: the game's TCP log (port 9999) into out/lite/<NAME>/net.log, nxlink's stdout into stream.log.
# The NRO's ELF must be kept beside it (renut_*.elf): the CPU profile blocks name offsets into it.
set -u
NRO=$1; TOML=$2; SECS=$3; NAME=$4; CACHE=${5:-}
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/out/lite/$NAME"; mkdir -p "$OUT/sd_before"
LITE=${LITE:-$HOME/Projects/switch-lite/lite.py}
export SWITCH=${SWITCH:-10.0.0.119}
HOST=$SWITCH

if fuser /dev/ttyUSB0 >/dev/null 2>&1 || pgrep -f "nxlink -s -a $HOST" >/dev/null; then
  echo "the Lite is in use by another session"; exit 3
fi
cp "$NRO" "$OUT/"; cp "$TOML" "$OUT/hydro-thunder.toml"
python3 -I - "$LITE" "$OUT" "$TOML" "$CACHE" <<'EOF' || exit 1
import ftplib, os, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1]).resolve().parent))
import lite

out, toml, cache = sys.argv[2:]
with lite.hbmenu() as press:
    time.sleep(2)
    press("a")
    time.sleep(7)
    with ftplib.FTP() as f:
        f.connect(lite.HOST, 5000, timeout=60)
        f.login()
        base = "/switch/hydro-thunder-nx/"
        for rel in ["logs/rex/banjo_profiler.log", "logs/rex/rex_profile.log", "logs/rex/rex_stderr.log", "pipeline_list.bin"]:
            try:
                with open(os.path.join(out, "sd_before", rel.replace("/", "_")), "wb") as o:
                    f.retrbinary("RETR " + base + rel, o.write)
            except ftplib.error_perm as e:
                print("not on the SD:", rel, e)
        with open(toml, "rb") as h:
            f.storbinary("STOR " + base + "hydro-thunder.toml", h)
        if cache:
            for n in ["deko3d_shaders.bin", "deko3d_shaders.bin.idx"]:
                p = os.path.join(cache, n)
                if os.path.isfile(p):
                    with open(p, "rb") as h:
                        f.storbinary("STOR " + base + n, h, blocksize=1 << 20)
                elif n.endswith(".idx"):
                    try:
                        f.delete(base + n)
                    except ftplib.error_perm:
                        pass
    print("FTP done")
    press("plus")
    time.sleep(5)
    press("y")
    time.sleep(2)
EOF
python3 -I "$ROOT/tools/ht_log_listen.py" "$OUT/net.log" & LISTEN=$!
timeout "$SECS" /opt/devkitpro/tools/bin/nxlink -s -a "$HOST" -p hydro-thunder-nx/hydro-thunder-nx.nro "$NRO" > "$OUT/stream.log" 2>&1
echo "nxlink exit $? (124 = the time limit ended the run)"
python3 -I "$LITE" kill || true
kill $LISTEN 2>/dev/null
echo "logs in $OUT"
