#!/bin/bash
# run_ryubing.sh [seconds] [marker-regex]: copies the built NRO and test settings onto Ryubing's SD card
# (sdmc:/switch/hydro-thunder-nx/, game in game_root/ beside it) and runs it headless through kisak-switch-v2's runner.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SECONDS_MAX="${1:-90}"
MARKER="${2:-a marker that never appears}"
: "${RYUJINX_CONFIG_DIR:=$HOME/.config/ryubing-multipass}"
: "${RYUBING_CLI:=$HOME/Experiments/kisak-ops/ryubing/publish/Ryujinx}"
: "${RYUBING_UNTIL:=$HOME/Projects/kisak-switch-v2/scripts/platform/switch/run-ryubing-until.sh}"
export RYUJINX_CONFIG_DIR RYUBING_CLI
export KISAK_RYUBING_FAST_LOG=0
export KISAK_EMU_LOCK_WAIT="${KISAK_EMU_LOCK_WAIT:-600}"
export VK_DRIVER_FILES="${VK_DRIVER_FILES:-/usr/share/vulkan/icd.d/nvidia_icd.json}"
export __NV_PRIME_RENDER_OFFLOAD=1 __VK_LAYER_NV_optimus=NVIDIA_only

SD="$HOME/.config/Ryujinx/sdcard/switch/hydro-thunder-nx"
NRO="$ROOT/app/out/switch/renut.nro"
[ -f "$NRO" ] || { echo "no NRO at $NRO: build first"; exit 2; }
[ -f "$SD/game_root/default.xex" ] || { echo "no game at $SD/game_root"; exit 2; }

cp "$NRO" "$SD/hydro-thunder-nx.nro"
cp "$ROOT/tools/hydro-thunder.ryubing.toml" "$SD/hydro-thunder.toml"
rm -rf "$SD/captures"
mkdir -p "$ROOT/out/runs"
LOG="$ROOT/out/runs/ryubing_$(date +%Y%m%d_%H%M%S).log"
"$RYUBING_UNTIL" "$SD/hydro-thunder-nx.nro" "$LOG" "$MARKER" "$SECONDS_MAX" > /dev/null 2>&1
status=$?
echo "ryubing: exit $status (0 = marker seen), log $LOG"
ls -la "$SD/captures" 2>/dev/null || true
exit $status
