# Lake Powell water probe

The Switch-only `hydro_water_neon` setting defaults to 0. Mode 1 runs the
NEON kernels. Mode 2 predicts the bytes of each accelerated batch, executes
the generated scalar instructions and compares the predictions with guest
memory. Only the scalar results reach the game in mode 2. Look for five
`[water]` counters in the log. Any nonzero difference disqualifies that
kernel. The in-place Lite build disables the general hook guard.
The shadow check alone does not validate all guest registers or scheduling.

The specialized loops are inserted by `tools/post_codegen.py` after the
localized copies have their final store and barrier rewrites. They
require the one-mode FPCR build with strict phase multiplication. Changing
a scalar loop invalidates its fingerprint and leaves that loop scalar until
the corresponding implementation is reviewed. The FFT uses two lanes per
complex value and leaves the double recurrence and real-transform
postprocessing scalar. The grid kernels assume the game's distinct row
buffers. A scalar tail handles wraparound and the last guest scratch values.

## Reproduce

From the repository root, use a configured `app/out/switch-lto` build and
regenerate the localized copies after changing the injection code.
Run `python3 tools/hydro_water/probe.py` to build `out/water-probe/probe.nro`.
This creates a separate Ninja file, object files for the instrumented sources
and a runtime archive. Do not regenerate the game while building.

Use the supplied `lake-powell.toml` temporarily. Set the network log destination
for guard checks. Run mode 2 first, then time modes 0 and 1 with the same NRO,
three cores and unchanged thread priorities. The input sequence assumes the
same unlocked menu state and tutorial status as the test Lite. Confirm the
course and that the race progressed. Avoid screenshots during the trace.
After 148 seconds the CPU profiler writes
`sdmc:/switch/hydro-thunder-nx/cache/race15_1215.raw`. Retrieve it before
the next launch and restore the player configuration. The file includes
game audio and sampled code offsets. Keep it local.

Run `python3 tools/hydro_water/report.py PATH_TO_RAW GO_SECONDS`. Use the
position of the Go sound in the mixed audio relative to profiler start
(about 67.34 seconds on the test Lite). The report counts exact repeated
non-silent periods of 1,024 stereo samples in runs of four or more matching
256-sample blocks. A period lasts 21.33 ms. The queue pointer and depth
checks link output to submission time. An overlap is wall time, including
preemption. Parent timings include children. Never sum the nested transform
and butterfly times. The probe observes game swaps, not panel refreshes or
simulation time.

## Arithmetic smoke test

Run this on a host with devkitA64 and QEMU user mode.

```sh
/opt/devkitpro/devkitA64/bin/aarch64-none-elf-g++ -std=gnu++23 -ffp-contract=off -fno-math-errno -O3 -nostdlib -static -Iapp/src tools/hydro_water/check.cpp -o /tmp/water-check
qemu-aarch64 /tmp/water-check
```

Exit codes 1 through 4 identify butterfly, slope, scale and spectrum
mismatches respectively. This tests deterministic finite inputs. Use the
hardware guard for the generated loops.

## Mixer deadlines

The extended probe also marks FMOD's playback cursor, slot comparison,
mix entry/exit and the two critical sections. Run
`python3 tools/hydro_water/deadlines.py PATH_TO_RAW GO_SECONDS` on this trace.
The earlier water-only A/B recordings do not contain these markers.

For consecutive polls, compute the absolute playback advance in blocks,
subtract completed production blocks and subtract the change in the pending
block count visible through the modulo indices. The remainder should be
a multiple of the ring size. A positive remainder counts blocks that
disappeared from the pending count. Compare the times with repeated PCM
at guest submission. A long interval from the preceding completion to the
next poll can include a deliberate sleep and scheduling delay. Timing a
critical-section call measures elapsed time and can include preemption.

The raw file starts with four little-endian 32-bit words (core mask and
counts for audio, frames and CPU samples), 96 thread names of 48 bytes,
then the frame, CPU and audio arrays in that order. The remaining records
are five little-endian 32-bit words each. Water events hold the root and
callee addresses, entry and exit microseconds, and thread CPU microseconds.
Audio events have a zero root, a stage number, timestamp and two payload
words. Stages 1/2 give the enqueue/dequeue pointer low word and queue depth.
Stages 3–10 are defined in `mixer.py`. The output is specific to the
diagnostic build. The standard game records none of this.

### Four localized members on Lake Powell

With the guard tree configured and the four root overrides generated, run
`python3 tools/hydro_water/member_guard.py`. Use the resulting
`out/member-guard/guard.nro` with bulk reporting enabled. The `[member]`
lines count guard attempts that entered each localized member. Zero
attempts mean no coverage. The separate shadow checks on the converter and
worker replay both logged forms at the call site. A prefix checks only
the stores before the first external call. Keep timing runs separate.

Use the unstripped ELF saved with each timing NRO and directories containing
`race.raw` and `go.txt`. The latter holds seconds from probe start to Go.

```sh
python3 tools/hydro_water/compare_overrides.py out/four/base/probe.elf out/race15/fourA out/race15/fourA2 out/race15/fourA3
```

The default window is the first 15 seconds
of racing. Repeat `--window START END` for other half-open intervals in
seconds after Go. Exclude screenshot pauses and recovery screens manually.
CPU columns sum sampled thread CPU milliseconds per swap. Each pair includes
the caller and member so that inlining remains visible. Pair estimates can
include shared code called elsewhere. Swaps measure submission intervals,
not physical panel refreshes. Exact PCM repeats and cursor laps have
separate timestamps and may land on opposite sides of a window boundary.
