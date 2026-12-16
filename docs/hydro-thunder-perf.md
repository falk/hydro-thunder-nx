# Hydro Thunder Hurricane on the Switch Lite: performance notes

Goal (the user, 2026-12-14): **locked 30 fps at full quality**, 720p handheld at Nintendo's mild overclock (GPU 460.8 MHz,
EMC 1331.2 MHz), three cores, with headroom; hot paths native ARM64 / NEON where profiles show them. (60 fps was the
first goal; dropped once the race showed ~2,400 draws a frame.) Only Lite numbers count.

Locked 30: `frame_cap = "30"` (the game presents immediately, so "Game" does not cap) and
`street12_present_two_refreshes = true` (targeting even 33.3 ms steps). Later Lite runs reached 37–39 fps
uncapped and averaged about 30 fps capped. A steady two-refresh cadence still needs verification.

## 1. First Lite race (2026-12-14, build 225f7fa4 + changes, three cores)

Lake Powell, novice, Vector boat; input script `tools/hydro-thunder.lite.toml` (reaches the race with the
`A@3r` presses every 5 s). Clocks confirmed by `[apm]`: CPU 1020 MHz, GPU 460.8 MHz, memory 1331.2 MHz.

| | Race (steady 10-s windows) | Locked 30 with headroom |
|---|---|---|
| Frame rate | 27-29 fps | 30, no frame over 33.3 ms |
| GPU | 27.4-29.0 ms a frame | ~24 ms |
| Render thread | 27.6-29.5 ms a frame, ~2,400 draws (11.6 us a draw) | ~22 ms |
| CPU | the three cores oversubscribed (every busy thread ~80 % "running") | |

The 3D scene renders at 1024x576 (the game's own size); the game's composite `80B4210AC4A9FC13` scales it to
1280x720. The game presents with `D3DPRESENT_INTERVAL_IMMEDIATE` (0x80000000): no 30 fps cap in the original.

### GPU (renut_gpu_profile + banjo_renut_diag_gpu_shaders), 27.5 ms

| Work | ms | |
|---|---|---|
| Resolves (+ 0.58 depth resolves) | 6.35 | only ~0.6 Mpx of colour copied a frame (window deltas of the counter), so most of the label is the clears after resolves, depth resolves and barrier waits: per-resolve labels next |
| Shadow maps 1024^2 + 512^2, PS 71C82A60 | 4.15 | 980 draws a frame, alpha-tested |
| Big material shaders at 1024x576 (B7732C23, CA16DE0E, 0EBC3211, 76DEFE13, F45B4C46, 68E4096D, 39A2BACD) | ~6.5 | 2,500-3,200 Maxwell instructions (default variant), 18-22 textures |
| Opaque scene, PS AC7107F3 | 1.91 | 590 draws |
| Planar water reflection 640x360 | ~2.0 | |
| Present and overlays | 0.5 | |

Next GPU data: `sasrt_gpu_diag_profile_vs = true` labels every resolve by size, format and clear.

### CPU (banjo_cpu_profiler; mapped with tools/ht_map_old_profile.py)

- Render thread: 20 % of its samples in svcWaitForAddress (idle), then flat: FastDrawLocked 25.7 %,
  WholeGeometryTry ~10 % (mesh object lookups: guest-memory cache misses), PushFloatConstantsGroups 3.4 %,
  DeviceForDraw 2.8 %, PrepareGeometry 2.7 %, ExpandElement<2> 1.9 %. No line above ~1 % (tools/ht_profile_lines.py
  with a `-g` compile of draw.cpp). The in-run switch tests are ~3.5 % (SSASR_NO_AB folds part of it).
- Game threads: flat recompiled code (main thread's top function sub_823FBD18 6.4 %).
- XMA decoding ~19 % of a core (FFmpeg decode_frame); the audio worker mostly waits.

## 2. Findings

- **No machine copies at all** before 2026-12-14: localized.txt, localized_bulk.txt and hot_functions.txt were emptied
  (Katamari's addresses) and never refilled, so no hand native was active either (memcpy/memset included).
  2026-12-14: 1,073 bulk copies from the race profile (tools/switch_hot_bulk.py on the translated profile) and six
  hand natives with their hooks (memcpy, memset, memmove, the two float-constant writers, the state flush).
  Unverified until a guard run (`tools/hydro-thunder.lite-guard.toml` on app/out/switch-guard).
- **Three cores**: nxlink runs start under hbmenu's title override (0100EA80032EA000), so the four-core NPDM is never
  written ("Too few processor cores"). A Sphaira forwarder of sdmc:/switch/hydro-thunder-nx/hydro-thunder-nx.nro
  (id 05B9B7E2B0ED7000, now `banjo_forwarder_program_id`) gets CPU 0-3 from its second launch.
- **Resolution scaling was inert**: `banjo_renut_smaa_after_ps` held Katamari's composite. The Lite test config
  `tools/hydro-thunder.lite-lowres.toml` names this game's (80B4210AC4A9FC13) with 540 lines, bilinear, no AA.
- `banjo_renut_stream_redeem = false` (0 streams redeemed in the whole session; docs/render-thread-turn-offs.md).
- Shader variants precompiled on the PC (tools/deko3d_variant_cache.py over the package's GLSL, extracted with
  tools/deko3d_package_extract.py): 700 variants, keys match the console's; removes the ~20 s race-load stall.
- `tools/run_ryubing.sh` runs Ryubing under xvfb-run: not used (the user's rule).

## 2a. Frame pacing (the user: consistent pacing matters for feel)

- The pass mark is no frame over 33.3 ms in the race (1 % and 0.1 % lows), not the average.
- `street12_present_two_refreshes = true`: every frame shown on an even 33.3 ms step.
- **A hitch every 10 s**: in both Lite runs the slowest frame of each window came exactly 10.0 s apart (110-190 ms,
  render thread and GPU normal, no waits), with or without the CPU sampler. The renderer's 10-s report is built on the
  game thread (port 681). Players: `prototype_report_seconds = 0` (built-in defaults); Lite tests: 60 (one report
  hitch a minute, pacing measured over 60-s windows). Confirm on the next run that the period follows the setting.
- Other spikes: the shader-compile hitches (1-2 s) go with the precompiled DKSH cache; the 50-75 ms frames are
  frames over budget, which the CPU and GPU work removes.

## 2b. The Resolve hook read the wrong arguments (fixed 2026-12-14)

Hydro Thunder's D3DDevice_Resolve (XDK 2.0.11164, sub_822C71D8) takes r3 device, r4 Flags, r5 pSourceRect,
r6 pDestTexture, r7 pDestPoint, r8 pClearColor, f1 ClearZ (r9 its unused slot), r10 ClearStencil: no DestLevel or
DestSliceOrFace (read in the generated code). The hook used N&B's order, so the level was the colour pointer, the slice
a stale register (0x8219C1F0 in a trace) and the colour the stencil. With the slice never 0, no colour resolve was ever
handed over, and resolve-with-clear used the wrong colour and stencil. After the fix (Ryubing, real display): slices 0,
the colour hand-over took 4,263 resolves (2,485 images taken at a whole clear, never copied; 1,778 drawn later), 0 lost,
the race picture unchanged by eye. Its GPU effect is for the Lite to measure.

All 99 D3D hooks audited with tools/ht_hook_arg_audit.py (each handler's register use against the guest function's
argument reads): 23 flagged by the heuristic; Resolve was the one real mismatch. Read by hand and fine: Clear (r4 count
read only with rects, r8 ClearZ's slot), CreateTexture (r9 the unused pool), the vertex/index buffer Locks (whole
buffer, flags in r6), SetStreamSource and SetTexture (their r3-r7 / r3-r5 as the handlers take them).

## 2c. Guard run of the copies (Ryubing on the real display, 2026-12-14)

app/out/switch-guard with banjo_hot_guard_calls = 4000, period 64, 240 s (menus to the race start): 676 copies reached
(671 of the 1,056 bulk copies), 943,444 calls compared, **0 differences** (35 differed once and agreed when repeated:
inputs changed by another thread). Hand natives: memcpy 8,010 compared, memset 14,824, memmove 7,329, the vertex
constant writer 4,023, the pixel one 5,438, all 0 differences. The state flush (822DB630) is never called: Renut's native
draw entry points replace the D3D draw path that would flush. A console guard run remains the final word.

## 3. Plan, by expected size

1. Guard run of the copies and natives, then a timed run of the everyday build (copies in place).
2. (Set aside by the user, 2026-12-14: the fourth core. Targets are met on three cores.)
3. LTO (app/out/switch-lto) and then PGO (one instrumented race session on the Lite). (SSASR_NO_AB does not build in the base as of 67a15767:
   ssasr_no_ab.h's g_ab_off conflicts, n_82277E70 misses rex::LatchedFlag; ~1 % of the render thread, left.)
4. GPU: per-resolve labels, then the resolve work (hand-overs, skips, formats); lower 3D resolution (540 lines) and
   dynamic resolution; shadow and reflection quality options (the user decides picture changes).
5. Hand natives for what the next profile still shows hot (NEON for vertex expansion, constants, game math).
6. A/B tests: banjo_xma_frame_cache (Blur, same XDK: XMA decoder 15.2 -> 10.9 ms a frame with 256 MB).

## 4. Procedures

- Use `tools/ht_lite_run.sh` with `~/Projects/switch-lite/lite.py` (override via `LITE`).
  The runner calls `lite.hbmenu()` to wake and launch hbmenu (Sphaira is hbmenu's first tile; hbmenu takes the ESP32's
  presses, not botbase's), Sphaira's FTP on 10.0.0.119:5000 (anonymous) for files, `+` back to hbmenu, ESP32 `y`,
  then `nxlink -s -a 10.0.0.119 -p hydro-thunder-nx/hydro-thunder-nx.nro app/out/switch/renut.nro`. Logs over TCP to
  this PC's port 9999 (`tools/ht_log_listen.py`). Close the game afterwards.
- Keep the ELF of every NRO that runs on the console (copy app/out/<dir>/renut with the NRO): the CPU profile
  blocks need it. Without it: `tools/ht_translate_profile.py OLD.nro NEW.nro LOG OUT` maps them onto a newer build.

## 5. The next Lite session (prepared 2026-12-14)

Builds with the 1,062 copies and six hand natives, each with its ELF: `out/console/20261214-resolvefix/`.
Shader cache (700 variants): `out/lite/cache/`. One command a run (`tools/ht_lite_run.sh NRO TOML SECONDS NAME [CACHE]`):

1. Guard (every copy and native against its original; pass = no `[hot] DIFFERENCE` in net.log, and each native's
   compared count above 0):
   `tools/ht_lite_run.sh out/console/20261214-resolvefix/renut_switch-guard.nro tools/hydro-thunder.lite-guard.toml 300 guard1 out/lite/cache`
2. Timed race, locked 30 (frame pacing over 60-s windows; the 10-s hitch should be gone):
   `tools/ht_lite_run.sh out/console/20261214-resolvefix/renut_switch-lto.nro tools/hydro-thunder.lite.toml 300 locked30_lto`
   (and the same with renut_everyday.nro to separate LTO from the copies).
3. Profiling race (per-resolve GPU labels, CPU sampler; uncapped):
   `tools/ht_lite_run.sh out/console/20261214-resolvefix/renut_everyday.nro tools/hydro-thunder.lite-prof.toml 300 prof_resolves`
4. Then: PGO training race with renut_switch-pgo-gen.nro (its streams land in pgo/ next to the NRO on the SD), merged
   with `tools/pgo_merge.py ... pgo-inplace`, and the optimised build (`-DBANJO_PGO=use -DBANJO_SWITCH_LTO=ON`).
After each run: remake the shader cache with the run's pipeline_list.bin (`deko3d_variant_cache.py --merge`), and the
bulk list with `switch_hot_bulk.py PROFILE ELF --merge` from its CPU profile.

## 6. Lite session of 2026-12-14 afternoon (three cores, GPU 460.8 MHz)

- **Guard on the console** (guard1, app/out/switch-guard): 711 copies reached, 1,133,635 calls compared, one real
  difference: sub_823A6560 leaves f3 0x3efb1f65c0000000 where the original leaves 0x3efab1b1c0000000 (three passes in a
  row). Marked `off` in localized_bulk.txt. The five hand natives that run: 0 differences (4,041-15,169 calls each).
- **The 10-s report hitch confirmed**: "the last 10 s report took 95.59 ms on the game thread".
- **Shader cache**: the first cache missed the race's variants (its Lite pipeline list predates the race); the race then
  had 5-6.6 s stalls of runtime compiles. out/lite/cache2 (1,018 variants from every pipeline list): 0 compiles.
- **Locked 30, racing (60-s windows, LTO + copies, cache2)**:

  | | GPU | render thread | fps | frame times 50/90/99 % |
  |---|---|---|---|---|
  | old Resolve hook | 25.5-26.7 ms | 20.2-20.5 ms | 29.95 | 33.4 / 39.6-40.4 / 44.9-45.9 |
  | fixed hook (copy off) | 22.2-23.7 ms | 20.2-23.4 ms | 29.9 | 33.1-33.4 / 41.4-41.9 / 47.4-47.9 |

  (First race, old build, uncapped: GPU 27.5, render thread ~28, 27-29 fps.) The picture with the fix matches the old
  hook's (screenshots out/lite/ab_oldhook, ab_fix).
- **Pacing**. GPU and render thread means fit 33.3 ms. The 90th percentile of game swap intervals is about
  41 ms. A swap interval includes limiter waits and does not directly tell us how long the image stayed on screen.
- **Sine native** (sub_826A14E0, Blur's 82954478 with this image's constants 0x828164E8, 0x82000E90, 0x82816898): the
  main thread's hottest code in an uncapped race profile is sub_8218A6C0 (17 % of its samples: an n x n grid step that
  calls sub_821D3EF8, which calls the sine per element). Guard on the Lite (guard2_sine): 8,118 calls compared,
  0 differences; the whole run 0 differences.
- No attract demo: the title screen stays idle past 110 s, so the benchmark stays the scripted race (judge windows of
  2,000+ draws a frame; the throttle-only script hits walls at varying places).
- **Priority test** (switch_thread_priorities = "Main XThread=0x3A"): no measurable change (boat select, the same scene in
  both: 90th / 99th percentile 40.1 / 44.6 ms against 39.4 / 45.4). The late frames are the main thread's own work.
- **sub_823A5140 native** (half-float difference pass, 6-7 % of the main thread in the race; idea and ranking from the
  user's split of the profile by window): the rows in registers, the 656-byte frame replayed from the last row only
  (no pass reads a byte the previous pass wrote: 36 reads checked), every register the original leaves reproduced
  (r3-r12, f0-f13; hand_live_out marks nearly all live). Guard in Ryubing on the desktop: 4,192 calls compared,
  0 differences. Builds: out/console/20261214-halflerp/. Lite guard and timing pending.
- **Recover button**: Y and Back do not recover the boat after a crash; LB / RB untested (the ESP32 stopped linking).
- **Shadows** (the user's trace): the main scene has four 1024^2 cascades and the reflection two 512^2 (sub_8214C458,
  sub_821926F0); the original HLSL of the six material families is in the game's AkShaderAsset files. Plan: rewrite the
  shared shadow filtering from that source (all four cascades kept), through XenosRecomp's BANJO_HLSL_OVERRIDE, checked
  by image comparison; after the race GPU profile.

## 2026-12-14 — Point transform and pacing verification

- The guest loads the aligned blocks containing bytes 0 and 11 of the point in `sub_823FBD18`.
  At offsets 1 through 4, both blocks are the same. A contiguous 16-byte load gives the right xyz
  but can leave different bytes in v60. The NEON path uses the guest shift table and both blocks.
  Run `python3 tools/tests/ht_neon_transform.py` after code generation. It compares guest RAM and
  output registers against the generated reference for 32,768 cases under qemu-aarch64, including
  overlapping stores. It models ordinary RAM and does not check the guard's write logging.
- All three current Switch builds define `REX_FPCR_ONE_MODE` and `REX_FPCR_SET_AT_START`.
  The grid estimate should exclude per-element FPCR switches. Recheck the compiled instructions
  before assigning savings to condition-register construction or stack traffic.
- `tools/hydro-thunder.lite-release-pacing.toml` keeps the cap at 30 and reports every 60 s at
  warning level. It skips the full renderer report. Run `python3 tools/ht_pacing.py out/lite/NAME/net.log`.
  The p90 and p99 columns describe game swaps. The four counts describe observed refresh events
  between images considered ready by the display thread's fence test. Two is the target at 30 fps.
  The last column is the percentage of intervals of three or more refreshes. This is a software
  estimate that can miss coalesced vsync events. It does not measure panel scanout.
- Use the same LTO binary for boat comparisons. The four `boat-*.toml` files in
  `out/console/20261214-neon1/` use `25:START,30:A,34:A,38:A`. A further press at 42 s advanced past boat select.
  They toggle only `katamari_hand_vec4_update` (half) and `katamari_hand_vector_set` (point).
  Confirm the scene before comparing steady windows. The scripted race needs a separate run.

### Verification results

- Regular, guard and LTO binaries and matching ELFs are in `out/console/20261214-neon1/`.
  Use the files at the top level. The subdirectories contain superseded builds.
- Ryubing guard, `out/runs/neon1-switch-guard-bACmpv/game.log`. Last complete summary had
  1,020,775 comparisons and zero repeatable differences. Of these, `sub_823FBD18` had 11,889
  comparisons with zero differences on the first attempt. `sub_823A5140` had 4,184 comparisons
  with five discrepancies that did not repeat. Recheck on the Lite.
- Ryubing regular build, `out/runs/neon1-switch-XYtZji/game.log`. Used 10 s windows, local logs
  and `menu_shared_fonts = false` for this emulator. Nine complete warning-level windows contained
  game timing and refresh gaps. The timed stop cut off the tenth. No full renderer reports.
  The original Ryubing NRO and settings were restored.
- The Lite became available later that evening. Hardware results follow below.

### Grey Lite results, 2026-12-14 evening

The guard run in `out/lite/guard_neon1/net.log` reached the main menu. The guard ran too slowly to
follow the race script. The last report counted 1,056,816 comparisons with zero repeatable differences.
The point transform had 12,003 comparisons with no discrepancies. The half-float path had 4,256
comparisons and eight discrepancies that cleared on retry. Both remained enabled.

The LTO run in `out/lite/race_neon1/` reached Lake Powell at the 30 cap with both natives on.
The first minute included loading. The following windows had these results.

| Window | FPS | Game p90 / p99 ms | Ready image gaps 1 / 2 / 3 / 4+ refreshes | 3+ |
|---|---:|---:|---:|---:|
| 2 | 29.95 | 38.62 / 43.12 | 72 / 1657 / 63 / 5 | 3.78% |
| 3 | 30.00 | 39.88 / 45.12 | 84 / 1632 / 84 / 0 | 4.67% |
| 4 | 30.00 | 39.88 / 45.62 | 7 / 1787 / 7 / 0 | 0.39% |

The throttle-only script hit walls and eventually stopped at a recovery prompt. Across windows 2–4,
5,076 of 5,398 intervals lasted two observed refreshes (94.03%) and 159 lasted at least three (2.95%).
This run measures a mix of workloads, including a stationary boat. The console went offline before
another complete report. No native speedup can be inferred from this run alone.

### Vector boat select on the Lite

The same `renut_switch-lto.nro` ran all variants. Screenshots confirmed the Vector selection screen.
At the 30 cap, after excluding the first 60 s, the display thread saw only two-refresh intervals
for both steady minutes with both optimizations disabled (3,600 intervals) and enabled (3,601).
The corresponding runs are `out/lite/select2_base` and `out/lite/select2_both`. Exclude the earlier
`boat_neon1_base` and `select1_base` runs, which advanced to the tutorial.

Uncapped, each row averages three 30 s windows after the first 60 s. The run order was base, half,
both, point. The inputs and logs are in `out/lite/unc_neon1_*/`. Each toggle falls back to the
generated copy when off. All other optimizations stayed enabled.

| Hand natives enabled for this test | Mean fps | Window range | Mean game frame ms | Mean GPU ms |
|---|---:|---:|---:|---:|
| Neither | 43.03 | 42.64–43.51 | 23.24 | 22.99 |
| Half-float only | 43.22 | 42.88–43.48 | 23.14 | 22.98 |
| Point transform only | 43.35 | 43.20–43.60 | 23.07 | 22.88 |
| Both | 43.51 | 43.49–43.54 | 22.99 | 22.94 |

Together they averaged 0.48 fps more (1.1%) and 0.26 ms less per game frame, using unrounded means.
This is one run per variant and the ranges overlap. The GPU occupies almost the entire frame interval.
Use main-thread CPU time in a matched race workload to measure CPU savings directly.

## 30 fps image quality on the grey Lite

In `out/lite/quality_gpu/net.log`, GPU profile reports 10–12 cover the beginning of Lake Powell.
They sampled 38 frames each. The 30 cap, original filtering, 1× samples and full-resolution
game SSAO were active. The table gives GPU milliseconds per sampled frame.

| Work | Report 10 | Report 11 | Report 12 |
|---|---:|---:|---:|
| Total | 20.766 | 17.422 | 21.558 |
| Main shadow maps, 71C82A60 | 1.789 | 1.083 | 2.246 |
| Reflection shadows, 71C82A60 | 0.540 | 0.248 | 0.570 |
| B7732C23 blended material | 1.847 | 2.437 | 2.319 |
| SSAO, CA16DE0E | 1.364 | 1.365 | 1.366 |
| Colour and depth resolves | 2.276 | 1.938 | 2.332 |

The game already draws SSAO once per scene at 1024×576. The `AkShaderAsset/SSAO` source in
`Base.apf` matches `CA16DE0EC6C5B621` by its centre depth fetch, four groups of diagonal depth
taps, decreasing multipliers and 1/16 normalization. The earlier material estimate included this
pass. The generic `renut_ambient_occlusion` resolution switch does not control this game's SSAO
on deko3d. Keep the existing SSAO and all shadow cascades.

`out/lite/quality_check/net.log` confirms that the 1024×576 scene and 640×360 reflection depth targets
request 4× samples and use 2× at `msaa_level = 2`. The two shadow sizes and 1280×720 output stay
single-sampled. The sampler creation log confirms 4× AF on mipmapped textures. The old sampler
census reports the game's requests before overrides. Point sampling and single-level textures
do not get forced AF.

### Player preset and cadence

The regular and LTO binaries, matching ELFs and player TOML are in `out/console/20261214-quality/`.
The preset in `app/katamari_switch.toml` targets 30 fps with 4× AF and 2× MSAA. The in-game AF
row and MSAA apply on menu close. Reset restores these and the 30 cap. A pre-existing player file
overrides the bundled template. The test config `tools/hydro-thunder.lite-release-pacing.toml`
adds automation and 30 s warning reports. Keep that file out of player packages.

The grey Lite ran the LTO builds with the cached shaders and the same throttle-only Lake Powell
script. The table summarizes complete 30 s windows from 90 s onward to exclude loading, the
tutorial and the countdown. Each row has four windows except the 9.5 ms experiment with three.
Read the logs with `python3 tools/ht_pacing.py out/lite/quality_*/net.log`.

| Run under out/lite | AF | Frame start | Mean fps | Ready-image gaps of 3+ refreshes |
|---|---:|---|---:|---:|
| quality_a4m2 | 4× | Auto | 30.00 | 13.80% |
| quality_a2m2 | 2× | Auto | 30.00 | 3.58% |
| quality_phase | 4× | 9.5 ms | 29.99 | 6.22% |
| quality_phase5 | 4× | 5 ms | 29.99 | 9.44% |
| quality_final | 4× | Auto | 29.98 | 4.72% |

The paths diverged after contact with walls. The first 4× run ended pointing at rock, with
23.97% and 23.67% long intervals even at 19.4 ms GPU time. The 2× run continued towards a gate.
The 5 ms offset reached 56.7 ms estimated input-to-display time in the final window. Retain auto.
The final build's four windows had 170 / 3261 / 167 / 3 intervals of 1 / 2 / 3 / 4+ refreshes.
Mean GPU time ranged from 21.42 to 26.87 ms and its highest window p99 was 33.62 ms. During
the preceding transition into racing, 21.52% of intervals lasted three or more refreshes.
The preset achieves the average target on this route. Cadence varies and other tracks remain
untested. No shadow or material shader was replaced.

## 2026-12-14 — Pace the swap chain after submission

The previous wait ran before the final scan-out commands and GPU submission. With
`street12_present_two_refreshes` enabled, the regular and staged render paths now submit
first. At 30 fps on the Lite, the presenting thread queues the image 1 ms after the
second refresh relative to the frame's display anchor, targeting the third refresh.
Anchors are two refreshes apart. Early frames wait while the GPU works. A frame already
past its queue time goes immediately. The stage records its own display sample after
publishing the matching fence. Turning the switch off queues immediately.

The test used the same Lake Powell inputs and 720p handheld preset with 4× AF, 2× MSAA,
the game's SSAO and unchanged shadows. Run
`python3 tools/ht_pacing.py --first 4 --last 7 out/lite/quality_*/net.log` for the
two-minute race sample. Window 3 covers the transition into the race. A long interval
means at least three observed refreshes between fence-ready images. This estimates
presentation cadence from software. It cannot confirm physical scanout or panel latency.
Input times below are the range of the four window means.

| Run | Build and timing | Transition long | Race fps | Race gaps 1/2/3/4+ | Race long | Input to ready refresh |
|---|---|---:|---:|---|---:|---:|
| quality_final | LTO, previous wait | 21.52% | 29.98 | 170/3261/167/3 | 4.72% | 41.7–51.2 ms |
| quality_early | LTO, no wait | 20.27% | 30.00 | 83/3436/81/1 | 2.28% | 41.2–51.1 ms |
| quality_post | Regular, after submit | 1.56% | 29.64 | 251/3030/255/23 | 7.81% | 50.1–61.0 ms |
| quality_post_clean | Regular, after submit | 2.12% | 30.00 | 38/3528/36/1 | 1.03% | 49.9–50.5 ms |
| quality_post_lto | LTO, after submit | 2.34% | 30.00 | 125/3355/120/3 | 3.41% | 50.0–51.8 ms |

The most repeatable gain was at race start, at a cost of about 8 ms more estimated
input latency in that window. In the LTO race sample the mean of the four latency
estimates rose from 47.2 to 50.6 ms. Long intervals peaked at 8% in window 6,
despite a GPU p99 of 27.62 ms. CPU and GPU work can each fit a 33.3 ms budget
while the whole pipeline still misses the targeted refresh.

The boat's path can diverge after wall contact. The first regular build run had a
cluster of 109–120 ms GPU frames near 165 s and 17% long intervals in window 7.
The two subsequent runs omitted screenshots and did not reproduce that GPU spike.
This does not isolate its cause. The change improves the transition consistently
in this sample. It cannot guarantee a lock through every race.

The regular and LTO builds with matching ELFs, player config and SHA256SUMS are
under `out/console/20261214-pacing/`. The NROs ran via nxlink. The Lite uses its
normal player config outside tests.

## 2026-12-15 — Standalone AMD RCAS on Switch

The player preset enables `renut_rcas = true` and `renut_rcas_stops = 1.0`.
Open the port's in-game **Settings** with **A+B+X+Y+L+R** (default shortcut).
Select **AMD RCAS** below AF and use left or right to preview Off, 25%, 50% or
100%. Press **+** to save and close. The default 50% is 1.0 stop. The other
strengths are 2.0 and 0.0 stops respectively. Off disables RCAS and preserves
the saved strength. Custom TOML strengths are displayed as rounded percentages
and preserved until this row is edited. Older SD configs can enable RCAS here.

The presentation pixel shader runs the five-tap RCAS filter at one source texel
per output pixel, before the existing gamma conversion. It clamps neighbours
at the image border and skips the sharpening math for low-contrast areas using
`renut_fsr_flat`. It includes the game's own HUD. The renderer draws its menus
afterwards. The filter uses the existing scan-out draw and allocates no new image.
It skips diagnostic texture views and filtered scan-out. Selecting FSR Full
disables standalone sharpening to prevent applying RCAS twice.

On the grey Lite with 4× AF and 2× MSAA, the regular build logged 1280×720 and
weight 0.500. GPU profiles in `out/lite/quality_rcas_false` and
`out/lite/quality_rcas_true` used the same executable and 10-second reports.
The last three "present and overlays" samples averaged 0.525 ms disabled and
1.311 ms enabled, about 0.79 ms extra. The profiles include screenshot captures
and use separate runs. Use the clean LTO test for race pacing.

The LTO run `out/lite/quality_rcas_lto` used pacing reports without the GPU
profiler or screenshots. Windows 4–7 averaged 30.00 fps with 194/3213/193/1
one/two/three/four-plus refresh gaps. Long intervals were 5.39% across the
sample and 12.11% in the last window. The previous build's LTO run had 3.41%
across those windows. The route can diverge after wall contact, so this is
an observed difference across runs, not an isolated cost of RCAS. GPU window
means were 23.21–25.83 ms. See `out/console/20261214-rcas/` for the regular
and LTO NROs, matching ELFs, player TOML and checksums.

## 2026-12-15 — Asset loading on the grey Lite

The benchmark used the 20261215-rcas-menu LTO NRO and the Lake Powell script
with the 30 fps player preset, including 4× AF, 2× MSAA and RCAS at 50%.
The comparison runs under `out/lite/quality_load_*` kept the 4 MiB transfer cap,
used 15-second I/O summaries and disabled CPU sampling, trace recording and GPU
profiling. The inputs wait for scheduled times. Do not equate time to first
scripted button press with time to load.

### File access

`quality_load_cpu` recorded the read-only mount for 86 seconds. Inspect with
`python3 tools/ht_load_trace.py out/lite/quality_load_cpu/trace.bin --timeline`.
Each timestamp is when a read was requested. The trace contains 11,648 reads
and five opens. Its periodic SD snapshots can perturb timing. They were disabled
for the comparison runs.

- The first 7,589 Base.apf requests took place between 0.866 and 0.936 seconds
  after mount. Together they requested 0.20 MiB, including 2,542 reads of 24 bytes
  and 2,524 of four bytes. This looks like archive index parsing.
- The 256 KiB read-ahead window accepts requests up to 64 KiB. A replay of the
  first 15 seconds predicted 10,178 hits, 147 fills and 161 direct reads on the
  read-only mount. The console reported the same hits and fills, plus one more
  direct read across the full filesystem. The model excludes the range cache
  and assumes one active handle per path.
- The main course burst requested about 52 MiB at 45.59–47.19 s. The next
  traced read came at 58.49 s for Hydroelectric.fsb. No guest reads of the
  traced files occurred in between. This gap can include processing, waits or
  scripted transitions. It is not a measurement of decompression time.

### Buffer comparison

Startup is the first I/O report, always 10,484 guest reads and 65.0 MiB.
Course loading combines reports 3 and 4, including some audio streaming.
Reporting is triggered by reads, so these windows can vary in length.
The times are summed across callers inside the guest file read, including
copies and waits. They do not measure screen-to-screen load time.

| Run suffix | Window | Range cache cap | Startup hits / fills / direct | Startup read time | Course requested | Course read time |
|---|---:|---:|---|---:|---:|---:|
| stock | 256 KiB | 64 MiB | 10178 / 147 / 162 | 1.522 s | 62.9 MiB | 1.477 s |
| small | 64 KiB | 64 MiB | 9903 / 323 / 261 | 1.621 s | 64.5 MiB | 1.470 s |
| mid | 128 KiB | 64 MiB | 10084 / 204 / 199 | 1.540 s | 63.7 MiB | 1.489 s |
| nocache | 256 KiB | Off | 10178 / 147 / 162 | 1.564 s | 62.9 MiB | 1.460 s |

One run per setting. The stock read-ahead window was quickest at startup.
Although replay estimates that switching from 256 to 64 KiB reduces startup traffic
from 81.65 to 68.86 MiB, the smaller window more than doubled fills. Replay matched
the hardware hit/fill counts for all three sizes. A 512 KiB window would fetch
about 103.45 MiB with only 17 fewer fills. The slow-read log showed only one
Base.apf request above 4 MiB on the stock run. Leave both transfer limits at 4 MiB.

By report 4 the stock exact-range cache held 63.7 MiB and had served only
1.6 MiB in four hits. Disabling it is a candidate for memory savings. Test
repeated tracks before removing it. All four runs finished the same 1,176,360-byte
Base.apf request at offset 316479593 between 46.89 and 47.03 seconds after mount.
The observed course read times differ by at most 29 ms.

### CPU

In `quality_load_cpu`, all three 30-second profiles reported zero dropped samples.
Symbolize with `tools/switch-cpu-profile.py` using the matching
`out/console/20261215-rcas-menu/renut_switch-lto.elf`. On the main thread,
`sub_823FAB68` accounted for 1,276 of 6,425 running samples in the first
window and 1,569 of 7,829 in the second. It was absent from the third report.
These percentages include other work and some system calls in the denominator.

The guest code identifies this as LZX aligned-block decoding. `sub_823F7FE8`
dispatches block type 2 to `sub_823FAF90`, which handles the first 257 bytes
specially and calls `sub_823FAB68`. The latter decodes 256 literal symbols,
a three-bit length header with a secondary tree at 7 and aligned offset bits.
Compare the generated recompilation units 29, 32 and 26 with
`sdk/thirdparty/libmspack/libmspack/mspack/lzxd.c`. The current build already
includes a generated localized copy of this loop in the bulk set.

A separate LTO diagnostic build under `out/load/` sampled the main thread at
a nominal 2 ms interval, buffered the PC, timestamp and thread CPU tick delta
and emitted them at 75 s. It did not change the player build. `probe.py` creates
the profiler copy and build manifest. `python3 out/load/timeline.py` maps
`quality_load_timeline/net.log` using `probe.elf`. It attributes each CPU delta
to the sampled PC. These are estimates, particularly around waits and context
switches. The sampler clock and the file trace clock start at slightly different
points in separate runs. Windows are approximate.

| Seconds since sampler start | Main CPU | Aligned LZX loop | Share of main CPU |
|---|---:|---:|---:|
| 0–17, startup | 4.76 s | 2.48 s | 52% |
| 45–60, course transition | 5.10 s | 2.67 s | 52% |
| 47–58, inside course transition | 3.01 s | 2.02 s | 67% |

The main thread accumulated only about three CPU seconds during the 11-second
middle interval. Much of that interval remains outside active main-thread work.
Earlier 30-second profiles show event waits through `sub_823F05B8` from
`sub_8212D1F0` and `sub_8216AA78`. Those samples count wait sites, not wait
durations. Time those events and their producers before drawing conclusions
about dependencies, resource creation or minimum loading-screen times.

Prioritize a guarded native aligned-block decoder and compare output bytes,
window contents, input position, bit state and repeated offsets against the
existing implementation. A hypothetical 2× speedup saves roughly 1.24 s of
startup CPU and 1.33 s of course CPU. Wall time depends on overlap. Compare
time to an interactive menu and the race countdown using real game markers,
not just fixed input times. No change to player settings or runtime defaults.

## 2026-12-15 — Lake Powell race audio on the grey Lite

Three cores (process mask 7), 30 fps cap, handheld dynamic resolution, 4× AF,
RCAS at 1.0 stops, AA off. The test drives straight with RT held. A diagnostic
LTO build records game swaps, render and GPU times, thread CPU ticks sampled
at roughly 2 ms intervals, device counters and the stereo PCM sent to audout.
The trace stays in memory during the measurement. The short build stops at
93 s from profiler start and saves at 95 s. The longer build stops at 146 s
and saves at 148 s. The race starts about 67 s into the run.

Use the countdown and Go waveforms to locate the start in the mixed output.
For each non-silent 256-frame stereo block compare both channels against the
block 1,024 frames earlier. Four consecutive matches mean 21.33 ms replayed
at 48 kHz. Separately, correlate 50 ms windows of the mix with the decoded
music to measure progress through the track. Only compare offsets within a
run because music selection and timing can vary. Local analysis and raw
captures are under `out/race15/`.

| First 15 s after Go | Swaps | p99 / worst frame | Whole stereo repeats | Music time lost |
|---|---:|---:|---:|---:|
| Default XMA worker, short | 450 | 44.5 / 48.5 ms | 9 | 192 ms |
| Default XMA worker, extended | 450 | 44.3 / 47.4 ms | 7 | 171 ms |
| Decode inline, mode 3 | 450 | 43.8 / 45.8 ms | 183 | ~4.07 s |
| Default worker, guest priority test | 450 | 45.4 / 48.0 ms | 1 | 21 ms |

Whole repeats count only exact, contiguous matches across all 1,024 frames.
The waveform comparison also sees discontinuities with partial matches.
Go was 67.335 s and 67.418 s in the baselines. The inline run had extensive
repeats even during countdown, so its start near 67.8 s is approximate.

Both baselines lost up to 107 ms of music progress in a single second around
7–9 s after Go. Between repeats the track advanced normally. Over the first
70 s of the longer race it fell 853 ms behind. The output device counter
advanced at 47,999.94 frames/s over 78.56 s, with at least five queued
256-frame blocks at refill, zero missing frames, zero empty wakes, zero
saturations and zero append failures. Both baseline opening windows had at
least six blocks queued and GPU times below 27 ms.

The Switch driver in `sdk/src/audio/switch/switch_audio_system.cpp` copies
each submission and consumes it once. Guest callback `sub_826293B0` waits
for data and hands 256 frames to `XAudioSubmitRenderDriverFrame`. The output
contains repeated nonzero stereo data at different offsets in the device
buffer. This points to stale audio supplied upstream of the device queue.
The data does not identify a specific ring index or prove a continuous
pitch change.

During the longer baseline, the busiest `XT@823535B8` thread requested XMA
work. In the 10 ms preceding estimated submissions of repeated blocks it
received about 2 ms of CPU against 5 ms typically. Render CPU rose from
about 4 to 8 ms. Submission times are inferred from the queue depth and
position in the buffer, so this is a scheduling correlation. Moving decoding
onto the requester made the symptom much worse.

**Priority comparison.** The same extended build with
`switch_thread_priorities = "@823535B8=0x2D"` reached Go at 67.343 s.
This targets four guest threads sharing a startup function. Over the first
70 race seconds music lag fell from 853 to 85 ms. Over about 78.6 s full
repeats fell from 55 to 5. Total elapsed time handling XMA lock commands
fell from 11.47 to 7.26 s over seven comparable 10 s reports, with about
290,000 requests in each run. Although the log calls this "waiting",
`xma_decoder.cpp` starts the timer before checking pending work and stops
it after `Work()`, `Disable()` and `Block(false)`. This includes fallback
decoding and time descheduled. It cannot isolate mutex contention.

This supports a guest audio production deadline problem under contention.
The priority test averaged 29.97 swaps/s, but p99 increased from 44.1 to
46.3 ms and three frames exceeded 50 ms, including one at 81 ms. Only
the baseline had mid-race screenshots. This was one extended pair with
different music and some variation in boat movement. Keep mode 1 and
measure producer and consumer timing at normal priorities. The broad
priority override remains diagnostic.
The original Lite configuration was restored and checked byte for byte.

**Gameplay timing.** The extended baseline averaged 29.98 swaps/s. Its only
frame above 50 ms lasted 85 ms around the 100 s screenshot. A screenshot
can itself cause a hitch. The HUD showed 0:19, 0:32, 0:49, 1:11 and 1:26
at approximately 87, 100, 117, 139 and 154 s after launch. The race clock
advanced 67 s in 67 s. Around 0:30 the track lost one 21 ms block on this
run. The original live report came after the short trace stopped. The
automatic boat hit a wall and later showed the recovery prompt. These
observations cannot establish physics speed or exclude short simulation
stalls. Swaps measure the game's submission cadence, not unique displayed
images. A follow-up should log physics delta and accumulated simulation
time alongside presentation timestamps in a manually steered race.

**Short screech before the tutorial.** A right-channel whistle near 2.9 kHz
lasted about 60–70 ms when the mix resumed after loading. The best waveform
matches were the related `drop_bomb_1.wav` and `drop_bomb_2.wav` sounds in
`Hydroelectric.fsb`. After fitting offset and constant playback rate, the
short baseline matched at 0.992 correlation (69 ms, offset 0.711 s, rate
1.005×) and the extended baseline at 0.995 (58 ms, offset 0.626 s, rate
0.973×). This identifies the effect family with high confidence. The
trigger and reason for hearing only part of it remain open. Trace the
voice start, mute state and position at the load transition before changing
the sound. A global filter would also affect normal gameplay.

### Switch audio buffer logging

Set `audio_switch_buffer_log = true` before launch. The Lite profiling
preset enables it. The default is off. Look for `[audio-buffers]` once a
second at warning level. The output thread logs after draining released
buffers, so use a responsive log sink. No PCM is written.

- `queue_min/max` samples client queue depths before each refill in units
  of 256 sample frames. A minimum of -1 means no clients were sampled.
- `missing256` counts unsatisfied client reads. `empty_wakes` counts wakes
  that returned all three device buffers. `max_fill_gap_ms` should usually
  be near the 21.33 ms buffer period.
- `matches256` counts nonzero stereo blocks identical to those 1,024 sample
  frames earlier. `repeats1024` counts groups of four consecutive matches,
  including runs across refills and report boundaries. These are clues to
  replay, since periodic source material can also match.
- `clipped` counts saturated samples. Only `append_failures_total` and
  `drops_total` accumulate across reporting windows.

### Lake Powell steering preset

Use `tools/hydro-thunder.lite-lake-powell.toml` for the novice Vector run
at 30 fps on three cores. Keep the throttle-only preset for comparisons
against historical runs. The route uses elapsed time from the first input
poll and assumes the countdown ends around 67 s. If loading shifts, adjust
the stick timestamps by the same amount. Set stick durations in seconds.
The input parser applies read counts only to buttons.

On the Lite, the revised route cleared the first bend and took the right
fork. The boat scraped the bank around 0:18 and 0:27, entered the cave by
0:40, and was still moving near the dam at 0:53. No sampled screenshot
showed a recovery prompt. This is a timed route for the opening section.
Later turns depend on collisions and loading time. Checkpoints are in
`out/race15/helm2/`. The steering test used the previous diagnostic NRO,
CPU profiling off and a 150 s reporting period. The saved preset enables
the new buffer log and 30 s pacing reports for subsequent runs. Avoid
taking screenshots during timing measurements.

### Race progression and contention at normal priority

The grey Lite ran the same instrumented build on three cores, with the
same stick inputs relative to throttle, once accelerating at Go and once
waiting 20 seconds. The Go cue was at 67.337 and 67.332 seconds respectively.
The delayed boat was stationary at 0:16. Screenshots show the same fork at
0:16 and 0:36 and the waterfall at 0:33 and 0:53. The exact lines, traffic
and music varied. The delay also lets the other boats get ahead.

| Time after throttle | Immediate start, full repeats | Delayed start, full repeats |
|---|---:|---:|
| 0–15 s | 27 | 4 |
| 15–30 s | 89 | 63 |
| 30–45 s | 75 | 50 |
| 45–58 s | 120 | 94 |

In the first 15 s after Go, the stationary boat had zero repeats. Both
runs had zero full repeats 9–15 s after throttle, then 59 and 39 in the
next burst 16–23 s after throttle. The music fell behind by about 2.07
and 1.62 s respectively over driving seconds 15–30, including partial
matches. Both windows contained 450 swaps.

For the first 45 s of the immediate run, compare one-second counts of
exact repeats to the delayed run at offsets 0 through 33 s. The Pearson
correlation was 0.03 aligned by race clock and peaked at 0.66 at +20 s.
Render CPU had its strongest match at the same offset (0.90). This
supports a link with the work encountered along the route. A single
pair cannot distinguish scenery from collisions, active sounds or traffic.

The first 78 s after Go averaged 29.99 and 30.00 swaps/s. The output
queues held at least six 256-frame blocks at refill with no missing
frames or empty wakes in either run. The immediate run lost about 10.37 s
of music progress in the first 70 s, even though only one swap exceeded
50 ms in 78 s. This indicates repeated mix data can create a pronounced
slowdown while the game keeps submitting frames. The test did not log
physics time or unique screen presentations.

**Separating the renderer and guest audio workers.** Repeat the delayed
start with only `guest_thread_entry_cores = "823535B8=0x5"` added. The log
confirmed all four guest threads took cores 0 and 2, preferring 2 at
0x3B. The renderer remained pinned to core 1. Both delayed runs used the
same music. Over the first 35 s of driving, exact repeats fell from 83 to
39 and music lag from 2.13 to 0.96 s. A 215 ms frame near the 104 s
screenshot makes the full-window pacing result inconclusive.

Driving seconds 20–30 exclude that hitch and the screenshot calls. Both
runs delivered 300 swaps and about 51% of a core in render CPU. Exact
repeats fell from 44 to 22, music lag from 1.13 to 0.53 s and p99 swap
time from 45.4 to 43.5 ms. Total sampled CPU was about 251% and 256%.
This suggests sensitivity to where work is scheduled even with similar
total load. The trace cannot identify the preempting thread. There was
one trial per placement and the routes diverged later. The host log
stopped near profiler second 130, after this comparison. The on-device
audio, frame and CPU trace continued through second 146.

Keep the placement override experimental. Repeat without screenshots
and measure time waiting to run separately from decoder work before
changing defaults. Local runs are `out/race15/moving`, `delay` and
`cores`. Open `out/race15/lake-powell.html` to change the alignment.
The Lite's original configuration was restored and verified.

### Where the three-core CPU time goes on Lake Powell

Use the immediate steered run in `out/race15/moving`, aligned to the Go cue
at 67.3366 s. These are CPU milliseconds per game swap from registered
thread tick deltas. Three cores at 30 fps provide 100 CPU-ms per frame
before OS and untracked work. The columns overlap in time. A thread's
elapsed frame time and its CPU time are different quantities.

| Group | First 45 s | Quiet 9–15 s | Busy 20–30 s |
|---|---:|---:|---:|
| Game workers at 8269FDF8 | 20.84 | 19.15 | 21.34 |
| Guest threads at 823535B8 including mixer | 18.77 | 19.98 | 18.39 |
| Main | 17.22 | 15.46 | 17.51 |
| Renderer | 14.49 | 6.68 | 16.32 |
| XMA decoder | 7.09 | 7.64 | 6.46 |
| Remaining registered threads | 2.43 | 2.29 | 2.41 |
| Total from unrounded samples | 80.83 | 71.20 | 82.42 |
| Full audio repeats in window | 191 | 0 | 54 |

The render increase was also present on the delayed start (6.28 to
17.03 CPU-ms in the same driving windows). Sampled function estimates
charge the interval to the last observed PC, including inlined code.
A sleep or wait PC may cover work done before blocking. Thread totals
are more reliable than individual functions.

- In the immediate run `FastDrawLocked` went from about 1.03 to 3.99
  CPU-ms. Its samples are spread across the function. Count draws by
  pass and time geometry preparation, binding and constant uploads, then
  test reuse for consecutive draws whose state is provably unchanged.
- `sub_821D31B0` on a worker averaged 3.93 CPU-ms over 45 s. The scalar
  butterfly near ELF offset 0x4B1728 in this build includes byte swapping,
  reloads and store tracking. The main thread's `sub_8218A6C0` averages
  2.35 CPU-ms. Both include water transforms. A guarded shared kernel can
  keep data in native order internally and preserve guest writes at the
  boundaries. Only a fraction of those totals is FFT work.
- The guest audio worker's `sub_823A6B80` averaged 3.00 CPU-ms. The hot
  region near 0x574088 already uses four-lane FMLA. Investigate repeated
  vector permutations and guest write tracking while preserving aliasing,
  exact output and memory notifications. Measure mixer completion deadlines.

**Screen water.** Matching the unpacked shader sources against the translated
HLSL identifies `3D9CB8439C38930B` as LensWaterDroplet (two texture reads,
max and replicated red), `282536696BD7EB60` as LensWaterFade and
`39A2BACD0FA39FA4` as FBEffect (three LensWaterTexture samples, refraction
and color correction). The earlier material grouping included FBEffect.
In the older 1024×576 Lite GPU logs, ten reported droplet entries averaged
0.002–0.023 GPU-ms per sampled frame across their respective windows.
In the last six quality_gpu windows the fade took 0.153–0.154 GPU-ms
and FBEffect 0.465–0.476 GPU-ms, one draw each per frame. These are
window averages from separate runs. No synchronized particle or audio
voice counts were captured. The earlier profiling does not isolate a
splash-triggered CPU spike or the incremental cost of lens distortion.

### Water and physics during audio repeats

The guest image references water texture settings near 821D2C70, ocean
waves near 82189F50, and the AkFluidsObject::addForces assertions inside
821E6230. Bullet markers include performDiscreteCollisionDetection near
82294C94, internalSingleStepSimulation near 822BC7D0 and solveConstraints
near 822BD3C4. The table uses sampled CPU-ms per nominal 30 fps frame.
Each interval starts from throttle. The two runs use normal priorities.

| Sampled work | Immediate 9–15 s | Immediate 20–30 s | Delayed 9–15 s | Delayed 20–30 s |
|---|---:|---:|---:|---:|
| Water texture and ocean jobs (821D31B0 + 8218A6C0) | 5.95 | 6.39 | 5.92 | 6.42 |
| Other wave region (821864C8–8218F01F excluding 8218A6C0) | 1.25 | 1.20 | 1.10 | 1.16 |
| Fluid forces (821E6230) | 0.54 | 0.32 | 0.26 | 0.29 |
| Estimated Bullet region (82290DB0–822C15FF) | 2.44 | 2.31 | 2.30 | 2.07 |
| Render thread | 6.68 | 16.32 | 6.28 | 17.03 |

The address ranges are proxies and can omit callers, inlined code and
work in other modules. Sampled PCs do not identify all physics activity.
Both quiet windows had zero full repeats. The busy windows had 54 and 44.

For the first 58 driving seconds, estimate submission times from refill
ticks, queue depth and position in the buffer. Compare the preceding 10 ms
to nearby 256-frame boundaries 50–1,000 ms away without a repeat onset
and within 0.25 CPU-ms of the same render load. Across 307 and 210 matched
onsets, the game workers consumed 1.87 and 1.99 extra CPU-ms while the
busiest guest audio thread received 1.99 and 2.22 fewer CPU-ms. The
estimated Bullet region accounted for +0.22 and +0.12 CPU-ms. Moving
the estimated boundary by 5 ms changes individual job estimates. These
are correlated samples, with no control for the phase of a game frame.
The timing supports overlapping jobs as a contributor. It does not show
a specific preemption or a physics substep spike.

For a causal test, record step count, contacts, water job start/end,
mixer completion and the consumer's read index on one timeline without
screenshots. Local analysis is in `out/race15/water.py` and `which.py`.

### Lake Powell water kernels and audio deadlines, 2026-12-15

Tested on the grey Lite with core mask 7, normal priorities, cap 30,
4x AF, RCAS, AA off and handheld dynamic resolution. The script in
`tools/hydro_water/lake-powell.toml` drives and steers for the opening
section. No screenshot was taken until after capture. Align each run
to the start sound (Global 504). Water entry and exit ticks, per-thread
CPU ticks, swaps, guest submissions, FIFO pops and mixed PCM share a
clock. The original 131,072 event buffer filled 50.6–50.9 seconds after
Go. This covers the 45-second steering comparison. The independent frame
and PCM arrays cover 78 seconds. The extended probe has a larger buffer.

`hydro_water_neon` defaults to 0. Mode 1 accelerates the initial ocean
spectrum at 8218A85C, texture scaling and gradients at 821D327C/821D32D4
and the 821D3E34 butterflies in both jobs. The following ocean grid,
bit reversal, double recurrence and real-transform postprocessing stay
scalar. Mode 2 runs the scalar stores and compares native predictions
and selected pointer advances. The Lite in-place build disables the
ordinary hook guard, so this is a kernel check. It cannot establish
whole-register equivalence or validate every possible input. The final
logged counters in `out/race15/wguard/net.log` showed zero differences
for 4,858,336 spectrum batches, 14,221,312 each for scaling and slopes,
99,816,192 ocean butterflies and 161,484,288 texture butterflies.
The deterministic AArch64 smoke test also passed 100,000 iterations.

The four timed runs used the same `out/race15/neon/probe.nro` in the
order shown. CPU-ms sum thread time spent in the two water jobs. FFT is
the subset in fourn. Repeat counts are full runs of four exact matching
non-silent stereo blocks at lag 1,024 samples. They can miss slips when
another sound changes the mix. All four runs averaged 30.00 fps in the
45-second interval with zero missing Switch mixer frames.

| Run | Music | Water CPU-ms/frame | FFT CPU-ms/frame | Swap p90 / p99 / max ms | Repeats 15 / 45 / 78 s |
|---|---:|---:|---:|---:|---:|
| wnative | 1 | 6.100 | 2.306 | 40.1 / 45.4 / 49.0 | 14 / 115 / 195 |
| wscalar | 1 | 7.576 | 2.675 | 40.3 / 45.6 / 48.7 | 21 / 165 / 314 |
| wscalar2 | 0 | 7.561 | 2.670 | 39.8 / 44.5 / 48.1 | 6 / 22 / 115 |
| wnative2 | 4 | 6.111 | 2.317 | 40.5 / 45.4 / 48.9 | 31 / 180 / 418 |

The average saving is 1.46 CPU-ms per frame (19.3% of water), about
0.60 on the main thread and 0.87 on the texture worker. The two jobs
can overlap. The original scalar-only probe wbase independently measured
7.556 CPU-ms/frame and 73 repeats in 45 s. The player reached different
locations with the same scripted inputs and often hit walls by the end.
The runs support a CPU win but give no consistent pacing or audio win.
Swap intervals do not establish guest simulation speed.

For the four timed runs, 3,682 of 3,684 music windows matched at normalized
correlation above 0.50 had lag divisible by 1,024 samples relative to the
64 s anchor. All 2,877 adjacent qualifying pairs advanced by zero or 1,024
samples. These are selected windows, about 44% of the first 45 s. The lag
is consistent with discrete skipped production periods. It does not exclude
other pitch effects. See `out/race15/astra/quant2.py` and the local PCM
references. The strict 45-second PCM repeat measure is separate.

Ghidra and host samples isolated a missed optimization in the FMOD
six-channel recursive filter 823723C0. Its caller 823736D8 skips the
copy because the call tree exceeds 1,200 lines. The 82372634–82372900
loop runs with six channels and mask 0x3f. In wbase 1,833 of 1,860
routine samples landed in its hot host span, about 1.50 CPU-ms/frame.
The disassembly in `out/race15/ghidra-audit` shows 577 ARM instructions
for 180 guest instructions, including 61 conversions, 71 reversals and
70 stack accesses. The cost varies by run. For a guarded optimization
use lanes across channels, keep the four history values per channel
in registers and preserve the bias alternation, FMA order, final state,
in-place processing and write tracking. The scene traversal also has
a 64-byte matrix copy at 821D5D38 implemented as eight individual
tracked stores. No timing here isolates the savings from either change.

In the 10 ms before actual repeated submissions, the busiest guest audio
thread accrued 2.23–2.77 fewer sampled CPU-ms than at clean submissions
50–1,000 ms away matched to within 3 ms of the same swap phase. Scene
traversal and draw preparation increased. Water jobs overlapped less
with the preceding interval than at nearby clean submissions. These are
associations. Thread samples charge elapsed CPU ticks to the observed PC,
including cases where the thread had gone to sleep before the sample.

### Guest mixer timeline and active racing

The previous A/B totals include uncontrolled route differences and may
include crashes. They establish kernel cost only. Use visually checked
moving sections for symptoms, and exclude the recovery prompt, wall time,
and the capture calls themselves. The host screenshot calls take roughly
0.5–0.7 seconds and can cause large hitches. Use the paired logs under
`out/race15` to check the route. These are diagnostic runs with screenshots,
separate from the screenshot-free A/B. The player configuration is restored
after each run.

The extended diagnostic in `tools/hydro_water` measured FMOD playback in
blocks of 256 samples with four slots (1,024 samples at 48 kHz). The guest
cursor is sampled at 823A2C50. At 82360D50 the game compares modulo read
and write slots. A whole revolution between polls can disappear from that
comparison. In the first 45 s of wmix, playback advanced 8,436 blocks,
8,384 completed and 52 blocks disappeared, exactly 13 full revolutions.
The mixed PCM contained 13 exact repeats, 12 within 5.33 ms of a lost
poll. The two measured lock waits before lost polls combined took at most
2 microseconds. The median time from the previous poll through production
was 20.25 ms, with a further 1.02 ms until the next poll. The 1 ms polling
sleep can contribute near a deadline. Neither the sleep nor DSP arithmetic
alone accounts for all the elapsed time.

In wdrive, the 104 and 111 second screenshots show whitewater and the
approach to the bridge at race 0:35 and 0:42. In the intervening 38–41 s
there were 90 swaps at 29.97 fps, 43.3 ms p99, 11 full PCM repeats and 13
lost ring turns. In the 11–14 s comparison there were zero lost turns.
Across these intervals the two water jobs rose from 6.06 to 6.16 CPU-ms
per frame and render-thread sampled CPU rose from 6.28 to 16.72. In the
13 missed poll intervals, the median elapsed production time was 19.80 ms,
but the audio thread received about 6.87 sampled CPU-ms per interval.
Sampling is too coarse to distinguish preemption from blocking inside DSP.
Do not count the wreck at 0:49.

Independent reviews pointed to the same ring accounting. The elapsed
game-time clamp in 8212C770 and six 1/90 s physics steps in 8217FE30
both cover approximately 66.7 ms. The 45 ms swap tail does not itself
prove physics time loss. Measure input delta, pause/slow flags, requested
and executed substeps before drawing a conclusion about gameplay speed.

[HydroThunderPORT](https://github.com/monscriser/HydroThunderPORT) at
3558979 adds ht_wait_precise_sleep in its SDK patch to avoid Linux
millisecond truncation. Our SDK's threading_posix.cpp already computes
the short-wait remainder in microseconds. The PC project's
[spin hook](https://github.com/monscriser/HydroThunderPORT/blob/main/app/src/ht_spin_backoff.h)
targets a guest D3D wait. The Windows timer change in
[htrecomp](https://github.com/visibou/htrecomp/blob/main/src/main.cpp)
is platform-specific. None of those patches were transplanted.

**Lake Powell waterfall landing.** In `out/race15/drop` the start held
RT from 58 s as in helm2. The 98.jpg capture shows the boat airborne
at 0:30, 101.jpg shows it afloat with wake at 0:33, and 104.jpg shows
a crash at 0:36. Exclude the crash. The 31.5–33.0 s interval after Go
sits between the airborne and afloat checks, clear of the host screenshot
commands. The precise instant of hull contact was not recorded. No swap
over 53 ms was observed in the first minute. The capture overhead could
still affect adjacent intervals.

| Race interval | Swaps | FPS | p99 ms | Water CPU-ms/frame | Render CPU-ms/frame (sampled) | Lost laps | Full repeats |
|---|---:|---:|---:|---:|---:|---:|---:|
| Approach 25–26.5 s | 45 | 30.06 | 42.7 | 6.10 | 11.49 | 1 | 0 |
| Landing 31.5–33 s | 45 | 29.98 | 45.3 | 6.12 | 16.05 | 5 | 5 |

All five repeats occurred within one block of a lost turn. Median missed
poll spacing was 22.374 ms, of which 21.198 ms elapsed through the last
mix completion, with 1.019 ms median remaining to the next poll. The
thread received about 7.54 sampled CPU-ms over a median missed interval.
The two measured locks took at most 0.001 ms combined per preceding mix.
These timings support missed guest production deadlines. They do not
establish which other job delayed production or a specific splash trigger.
The initial scouting and drop run used the NEON probe at normal priorities
on three cores. The regular player configuration was verified after both.

Reproduce with `python3 tools/hydro_water/deadlines.py out/race15/drop/race.raw 67.385047 --offset 31.5 --seconds 1.5`.

## 2026-12-16 — Four localized members on the grey Lite

Experimental build. The four per-root limits in `localized_bulk.txt`
admit one additional member each. The global 1,200-line limit and the
`823A6560` exclusion remain intact. Post-codegen now inserts the water
specializations after the tiny-call rewrite. The five water loop bodies
match the saved baseline. Regeneration also changed some register masks,
stub stores and compilation unit assignments, so this compares builds.

### Timing

Lake Powell, three cores (mask 7), normal priorities, cap 30, handheld
dynamic resolution, 4x AF, RCAS, water mode 1. All six timing configs
were identical. Each run contributes 450 swaps from Go to Go+15 s, before
any screenshots. Percentiles use the pooled swaps. CPU is summed sampled
thread time per swap. Simultaneous work on different cores counts separately.

| Metric | Baseline A | Overrides B |
|---|---:|---:|
| FPS | 29.996 | 30.009 |
| p90 / p99 swap ms | 39.96 / 44.56 | 39.32 / 43.25 |
| Swaps over 38 ms | 17.19% | 16.81% |
| Exact non-silent 1,024-sample repeats by run | 1, 4, 12 | 1, 2, 6 |
| Lost FMOD ring laps by run | 1, 4, 12 | 1, 4, 6 |
| Total CPU-ms/frame | 74.28 | 72.47 |
| Mixer | 17.61 | 16.65 |
| Main | 16.28 | 16.24 |
| Render | 9.74 | 9.06 |
| XMA decoder | 7.92 | 7.88 |
| Four caller and member groups | 2.026 | 1.587 |
| 823736D8 → 823723C0, limit 1300 | 1.014 | 0.610 |
| 82370A98 → 8236FB40, limit 1420 | 0.492 | 0.365 |
| 823AF2A0 → 823B9C58, limit 1300 | 0.298 | 0.308 |
| 8212EEF0 → 8212F1C8, limit 1300 | 0.223 | 0.305 |

The two filter groups account for the observed savings. The converter
and worker showed no measurable benefit. Grouping by symbol includes
other callers of shared code. Render load alone varied by 0.69 CPU-ms/frame
between builds. Three runs per build and variable routes cannot establish
that the changes caused all of the CPU or repeat reduction.

During Go+29–35.5 s, fourA and fourB reached the waterfall with no
screenshots in the window. Exact repeats were 8 and 1, p99 was 44.51
and 43.55 ms, and render CPU was 16.24 and 18.33 ms/frame respectively.
In the shorter landing windows fourA2 (+30.9–32.25) and fourB3
(+31.9–33.25), 41 swaps each between captures, repeats were 3 and 0.
The preceding airborne windows (+27.9–29.25 and +28.9–30.25) went the
other way, 1 and 3. Exclude fourA3 and fourB2 from the waterfall comparison
because both wrecked before the drop. Swap intervals do not establish
the panel cadence or physics step rate.

### Guard coverage

The all-root guard missed the scripted Start press. The focused guard
reached the race in fourGuard2 and fourGuard3. The last report in
fourGuard3 recorded 5,279 equal attempts for 823723C0 plus 215 differing
attempts that matched on retry. The first eight logged examples differed
in f1, including one fast-copy comparison. fourGuard2 also recorded 101
transient differences. Neither guard reported a persistent difference.
The cause remains open. The guard stops comparing on the first differing
field, so the f1 messages cannot certify identical PCM.

8236FB40 and 823B9C58 recorded 4,682 and 2,282 equal attempts respectively
with no differences in fourGuard3. The converter also passed 4,110
call-site replays. The worker's caller exits the logged path before the
member. At the worker boundary, 4,004 store prefixes matched with zero
complete replays. This leaves the rest of the worker unverified. Keep
the four-way build experimental pending that coverage and the f1 review.

### Separate XMA trial

fourX ran the baseline NRO with idle-only kicks, 256 MB configured frame
cache and worker mode 1. No screenshots during capture. In the first 15 s
it produced 2 repeats, 2 laps and 7.83 decoder CPU-ms/frame, within the
baseline range. One ten-second report skipped 22,566 of 46,440 wakes
while the maximum kick still took 5.92 ms. Cache hit counts were unavailable.
The run did not show the predicted 2 ms decoder saving. The test did not
separate cache and wake effects or measure runnable versus blocked time.
No XMA defaults changed.

### Local reproduction

See `tools/hydro_water/README.md` for the focused guard. Timing ELFs and
NROs are paired in `out/four/{base,overrides}`. The Lite configuration
was read back and verified after testing. No player binary was installed.

```sh
python3 tools/hydro_water/compare_overrides.py out/four/base/probe.elf out/race15/fourA out/race15/fourA2 out/race15/fourA3 out/race15/fourX
python3 tools/hydro_water/compare_overrides.py out/four/overrides/probe.elf out/race15/fourB out/race15/fourB2 out/race15/fourB3
```

## 2026-12-16 — Lake Powell render CPU and vertex buffer reuse

The Switch defaults now permit overlapping whole vertex buffer copies below
8 MiB until the 128 MiB stream cache reaches 65% occupancy. The occupancy
test applies even before the first eviction. The old size threshold was
1 MiB. This changes which buffers are converted and retained. The renderer
still checks the guest data for changes. No graphics, priority, core or
audio settings changed.

The original full report omitted `kWhyStreamOverlap` when listing the
reasons for falling back to vertex ranges. In report 11 of `renderDiag`,
214,303 draws used ranges and only 16,007 were explained by the printed
reasons. One rejected whole copy can affect many draws because the renderer
remembers a refusal for 300 frames. The full report now prints this
counter. The diagnostic run is excluded from timing.

### Three-core Lite comparison

Each run contributes the first 15 seconds from its own Go cue, 450 swaps
before any screenshot. The reference is the experimental four-override
build from the preceding section. Its guard limitations still apply.
`renderPool` and `renderPool2` used that same binary with only the three
cache settings supplied in TOML. `renderCache` used the rebuilt probe
with the new defaults and the original timing TOML.

| Metric | fourB, fourB2, fourB3 | renderPool, renderPool2, renderCache |
|---|---:|---:|
| Render CPU-ms/frame by run | 8.87, 8.68, 9.63 | 7.59, 8.05, 8.23 |
| Mean render CPU-ms/frame | 9.06 | 7.96 |
| Total CPU-ms/frame | 72.47 | 71.03 |
| Mixer CPU-ms/frame | 16.65 | 17.29 |
| FPS | 30.009 | 30.002 |
| Pooled p90 / p99 swap ms | 39.32 / 43.25 | 39.14 / 43.37 |
| Swaps over 38 ms | 227/1350 | 214/1350 |
| Exact PCM repeats / missed laps | 9 / 11 | 6 / 6 |
| Stream pool during racing | 64 MiB | 96 MiB |

For the moving waterfall comparison, fourB and renderCache both reached
the falls and then the bridge. Go+29 to +35.5 s excludes the nearby
screenshots. Render CPU was 18.33 vs 10.10 ms/frame, p99 was 43.55 vs
42.40 ms and exact repeats were 1 vs 2. Sampled time in FastDrawLocked
fell from about 4.59 to 1.99 CPU-ms/frame and PrepareGeometry from 0.64
to 0.12. The routes and mixer loads differed. Treat these as individual
observations. The large improvement in render CPU did not consistently
reduce audio repeats or the tail of swap intervals. The first screenshot
of renderPool showed a wreck at 18 seconds and renderPool2 wrecked at 27,
so neither supplies a matched waterfall window.

A separate experiment kept ordinary 16-bit index data narrow through upload.
It passed randomized scalar and NEON tests, but renderNarrow still spent
0.19 CPU-ms/frame in PrepareGeometry at the start. The three combined runs
(renderFinal, renderFinal2, renderFinal3) averaged 8.17 render CPU-ms/frame.
The extra scratch path was removed. The retained optimization costs more
memory and has only been measured on Lake Powell. Check cache eviction and
memory pressure on other levels before generalizing the result.

The diagnostic NRO and ELF are in `out/render-test/cache/`. Timing traces
are under `out/race15/`. The original console config was restored and
verified. Reproduce the per-run measurements with the matching ELFs.

```sh
python3 tools/hydro_water/compare_overrides.py out/four/overrides/probe.elf out/race15/{fourB,fourB2,fourB3,renderPool,renderPool2}
python3 tools/hydro_water/compare_overrides.py out/render-test/cache/probe.elf out/race15/renderCache --window 0 15 --window 29 35.5
```

## 2026-12-16 — Larger stream cache on the Lite

The Switch defaults now allow 256 MiB of converted geometry, with the
overlap check starting at 85% occupancy or a 16 MiB copy. The texture
reserve remains 384 MiB. Low and critical memory still reduce the effective
cap to 96 and 48 MiB. The budget limits allocations as needed.

The Lake Powell comparison uses the same three cores, normal priorities,
water mode 1, AF 4x, RCAS and 30 fps cap. The three ramBig runs used
the renderCache probe with TOML overrides. The earlier reference includes
two TOML runs of the preceding binary and the rebuilt renderCache run.
Means are per-run for CPU and pooled over swaps for pacing, from Go to
Go+15 s before screenshots.

| Metric | 128 MiB / 65% / 8 MiB | 256 MiB / 85% / 16 MiB |
|---|---:|---:|
| Render CPU-ms/frame | 7.96 | 8.14 |
| Total CPU-ms/frame | 71.03 | 71.01 |
| FPS | 30.002 | 29.963 |
| p90 / p99 swap ms | 39.14 / 43.37 | 38.77 / 43.11 |
| Longest swap ms | 50.59 | 66.62 |
| Swaps over 38 ms | 214/1350 | 194/1349 |
| Exact repeats by run | 1, 2, 3 | 1, 5, 4 |
| Lost FMOD laps | 6 | 10 |
| Observed race pool | 96 MiB | 96 MiB |

No clear speedup. The highest stream usage seen in the three new timing
logs was 79 MiB. Different mixer loads and trajectories limit the comparison.
Only ramBig3 stayed moving through the full waterfall window. Against
renderCache at Go+31.9–33.25 s, render CPU rose from 9.24 to 11.37 ms/frame
and neither run repeated PCM. No other course was measured.

The non-profiling build in `out/console/20261216-stream256/` ran via nxlink
with diagnostics and no cache overrides. In reports 8 and 9 of
`out/race15/ramRelease/net.log`, 93.4% and 96.0% of draws used whole buffers,
with zero overlap refusals and no eviction passes. The range census saw
only two conversions matching an earlier frame across both reports, both
at different addresses. This measures fresh uncached conversions eligible
for the census. A separate cross-frame conversion cache would have little
to reuse here. The diagnostic run is excluded from pacing results.
The previous four-member guard caveats still apply to this build.

```sh
python3 tools/hydro_water/compare_overrides.py out/render-test/cache/probe.elf out/race15/{renderCache,ramBig,ramBig2,ramBig3}
```

## 2026-12-16 — Six-channel DSP on Lake Powell

The Lite log reports libnx audout, 48 kHz stereo. Guest FMOD already mixes
the submitted PCM on the CPU. The NEON experiment in `tools/hydro_dsp.py`
specializes two VMX loops inside the hot copy of 823A6B80. They expand mono
or accumulate six channels, using reversed gain lanes and byte swaps per
sample. The final iteration and scalar tail stay in generated code. Overlap,
unsupported spans or a changed copy fall back. The two biquads are unchanged.

`hydro_dsp_neon` is init-only. Mode 0 (default) retains the original loops,
1 enables the experiment, 2 compares predicted blocks against the original
stores. The latter checks all 96 output bytes per specialized block, not
the entire guest register state. The QEMU check covered 196,608 sample
results. On the Lite, dspGuard logged at least 15,895,536 mono blocks
and 66,060,288 six-channel blocks with zero differences. Counts are periodic.

Three-core Lite, normal priorities, 30 cap, RCAS, same 256 MiB stream
cache setting. Go through +15 s without screenshots, 1,349 swaps per
group. Historical baseline ramBig/2/3 and new dspB/2/3 used separate
LTO builds. Guard results are excluded.

| Metric | Baseline | NEON |
|---|---:|---:|
| FPS | 29.96 | 29.99 |
| p90 / p99 swap ms | 38.77 / 43.11 | 39.32 / 43.40 |
| Swaps over 38 ms | 194 | 218 |
| Registered CPU ms/frame | 71.01 | 72.28 |
| Mixer CPU ms/frame | 16.89 | 18.33 |
| Sampled 823A6B80 ms per 33.33 ms | 2.45 | 2.46 |
| Exact PCM repeats | 10 | 7 |
| Lost FMOD laps | 10 | 9 |

No clear net gain. Mixer CPU varied from 14.63 to 19.60 ms/frame in the
baseline alone. Only dspB stayed moving through the waterfall among the
three new timed runs. Its Go+31.9–33.25 s window had zero repeats or
lost laps, as did ramBig3. Exclude dspB2 and dspB3 at the waterfall
because both were wrecked. Keep mode 0 for players.

```sh
aarch64-none-elf-g++ -std=gnu++23 -ffp-contract=off -fno-math-errno -O3 -nostdlib -static -Iapp/src tools/hydro_water/check_dsp.cpp -o /tmp/check-dsp
qemu-aarch64 /tmp/check-dsp
python3 tools/hydro_water/compare_overrides.py out/render-test/cache/probe.elf out/race15/{ramBig,ramBig2,ramBig3}
python3 tools/hydro_water/compare_overrides.py out/dsp/probe.elf out/race15/{dspB,dspB2,dspB3}
```

### Handoff — paused 2026-12-16

The grey Switch Lite (10.0.0.119) is back on its original configuration.
Leave `hydro_dsp_neon = 0` for normal play. The two kernels passed the
byte comparison, but the timed runs showed no clear CPU or pacing gain.
The diagnostic build and matching symbols are in `out/dsp/probe.nro` and
`out/dsp/probe.elf`.

The open issue is repeated audio during active racing. FMOD mixes on the
CPU and submits 48 kHz stereo PCM through libnx `audout`. Repeats are
already present in that PCM. If investigating `audren`, first identify
which FMOD operations could move to the Switch audio DSP and how much CPU
that would save. Changing the output API alone would still play those
repeats. No `audren` prototype has been tested.

For the next comparison, keep three cores, normal priorities and the same
graphics settings. Record the opening 15 seconds and the waterfall separately.
Verify the boat is moving and keep screenshots outside timed windows.
