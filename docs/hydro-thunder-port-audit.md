# HydroThunderPORT findings for the Switch Lite

The strongest lead for Lake Powell is the extra CPU work around draw preparation during active racing. The PC port offers a way to test how much of that work is redundant. Its headline audio fix is already present in the Switch wait implementation. Neither the PC code nor the Lite trace establishes that boost, wakes or a landing causes the slowdown.

## Evidence and scope

I reviewed [HydroThunderPORT at 3558979][tree], including the release notes, app hooks and configuration, diagnostic tools, both PGO profiles and the expanded [SDK patch][patch]. The 11,040,632-byte patch matched its Git LFS SHA-256 `9aede89bf4116908803f94c0df2ea30c82923f7ba1c835733d229ee45b5ee075`. Patch line numbers below refer to that expanded file. [Provenance][prov] identifies game 0.0.2.1, visibou/htrecomp at ecae518 and ReXGlue at c94f5eb. Its 8.9.3 timing windows and 9.1.0 package hashes belong to older revisions. The 9.1.0 SDK patch hash differs from the current one.

The [final notes][final] report a 55 to at least 70 FPS minimum on Area 51 and successful verification on PC. The [README][readme] describes separate training runs, handheld tests and estimates across versions. I found no matching raw per-frame Lake Powell session in the tree to reproduce the gain or isolate one optimization. I did not run the PC binaries or collect new Lite data.

## Why audio can break at 30 FPS

The [existing Lite run](hydro-thunder-perf.md#guest-mixer-timeline-and-active-racing) used three cores, normal priorities and the NEON probe. Values below come from `out/race15/drop/stats`. Each interval covers 45 swaps in motion. CPU numbers are milliseconds per frame, with sampled functions included in their respective threads.

| Seconds after Go | FPS | Max frame | Water | Render | FastDrawLocked | Scene 821D5CE0 | Mixer | Filter 823723C0 | Repeats |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25–26.5 | 30.06 | 42.8 | 6.10 | 11.49 | 2.65 | 1.34 | 20.12 | 1.88 | 0 |
| 31.5–33 | 29.98 | 46.2 | 6.12 | 16.05 | 3.93 | 2.12 | 18.81 | 1.39 | 5 |

The guest ring wraps in 4 × 256 / 48,000 seconds, or 21.33 ms. All five repeats fell within one audio block of a missed lap. Median poll spacing on misses was 22.374 ms. By the last mix completion 21.198 ms had elapsed, leaving about 0.14 ms before wrap. The median subsequent delay was 1.019 ms. The two measured locks together took at most 0.001 ms per preceding mix. A missed interval had about 7.54 sampled CPU-ms on the producer. Scheduling delay and blocking elsewhere inside the mix both remain possible. A missed lap alone does not guarantee a repeat, as the approach had one missed lap. These measurements do not explain the separate startup beep or measure simulation speed.

The sampled render increase was **4.56 CPU-ms/frame**, including **1.28** in FastDrawLocked. Water changed by **0.02**. The mixer and filter received less sampled CPU time during the worse window. Optimizing the filter could buy slack but these observations do not show increased filter cost. The earlier water optimization saved 1.46 CPU-ms/frame on average without consistent audio improvement. This is one route comparison with capture overhead and different scenery. Elapsed work on different threads cannot simply be added to predict frame time.

### Two desktop wait fixes

* The [Linux fix][readme] reportedly dropped one audio thread from 77% of a core to about 1%. Patch lines 1658–1699 keep the remaining timeout in microseconds so a fractional millisecond does not become a zero sleep. Both [Switch wait implementations](../sdk/src/core/threading_posix.cpp#L909) already use this treatment, including the [Horizon version](../sdk/src/core/threading_posix_horizon_waits.cpp#L1058). The host Audio Worker and the guest mixer at 823535B8 are separate. I found no corresponding change to the guest FMOD ring, pitch, DSP or water simulation in the port.
* The [D3D spin hook][spin] pauses for 64 calls on x86, yields through 128, then sleeps 200 µs per step by default. A gap over 2 ms resets it. It still runs the original timeout check. Our likely equivalent 822C5318 already emits `rex_spin_hint` for `cctpl`, calling [MaybeYield](../sdk/src/core/threading_posix_horizon_waits.cpp#L419) with configurable backoff. The likely caller 822D5C28 already has a [native fence wait](../app/src/renut_engine/gpu/d3d/hooks/device.cpp#L791) that checks progress and services callbacks. Other callers exist. Sample those before adding sleep to any shared helper.

## What the two profiles reveal

The [build rules][cmake] instrument generated guest objects with Clang and retain strict floating point. The README reports 3.5% and 9% gains in separate uncapped Windows tests. Our generated functions, compiler and target differ. Use [the profiles][pgo] to prioritize inspection, then use Lite samples to price the work.

I compared the relative addresses of six preceding and six following functions around each start. A candidate requires the same pattern exactly once on each side. This yields 13,806 candidates from 19,757 local starts and 19,310 named guest functions common to both PC profiles. Spacing alone cannot prove identity. The changing offsets below rule out a single address adjustment. The filter at 823723C0 did not pass this test.

| Switch candidate | PC | Linux entries | Windows entries | Local role |
|---|---|---:|---:|---|
| 8218A6C0 | 8218A880 | 95,258 | 1,675,897 | Water step |
| 8218A7B8 | 8218A978 | 95,272 | 1,675,938 | First grid |
| 8218A960 | 8218AB20 | 95,272 | 1,675,919 | Later grid |
| 8218B190 | 8218B350 | 175,508,480 | 2,414,263,373 | Frequently called localized leaf |
| 821D5CE0 | 821D6290 | 8,710,987 | 124,670,173 | Scene traversal |
| 822C5318 | 822C7C60 | 28,844,126 | 249,014 | D3D wait step |
| 822D5C28 | 822D8570 | 205,531 | 2,207,088 | Fence caller |
| 823FBD18 | 823FE658 | 248,332,006 | 2,827,955,668 | Point transform, already hand optimized |
| 823FBF60 | 823FE8A0 | 57,344,661 | 715,889,628 | Matrix multiply |

The wait step is much more frequent in the Linux recording despite fewer entries into the listed caller. Multiple callers, different workloads and unknown recording settings prevent treating the ratio as spins per fence. The first grid and subsequent grid have nearly identical entry counts. Their costs per call can differ substantially. There are no timestamps, track labels or CPU durations in these totals.

Reproduce from the Switch repository with the generated map present and a separate checkout of the pinned PC revision.

```sh
python3 tools/hydro_water/port_profile.py /path/to/HydroThunderPORT/pgo > /tmp/port-candidates.csv
python3 tools/hydro_water/deadlines.py out/race15/drop/race.raw 67.385047 --offset 31.5 --seconds 1.5
```

[The reader](../tools/hydro_water/port_profile.py) is limited to the two indexed v14 profiles because local LLVM 22 rejected that version. It checks record and counter counts, maxima and sums against each embedded summary. The peak column includes the entry counter and can be dominated by a loop.

## Renderer changes ranked for this port

**1. Measure repeated texture combinations first.** The [desktop measurements][readme] put the original step at 3.17 ms on other demanding tracks. The reported 96% reduction concerns Vulkan descriptor writes. It gives no direct estimate for deko3d. In patch lines 115856–116000 the vertex and pixel stages independently look up a frame-local set after resolving its inputs. They hash layout, counts, image views, layouts and samplers, compare every field on a hit and reject a null set. Verification still writes through the original path and compares a cached copy. A switch deliberately corrupts that copy to test detection. This saves allocation and writes after lookup. It cannot remove work already spent finding textures.

Switch already has per-slot reuse and a fast draw path. [ReuseRing](../app/src/renut_engine/gpu/render/draw.cpp#L7661) records recent 32-entry and adjacent matches for texture inputs. The existing Lite log showing 128,783 slots kept across 110,477 fills counts different units. It gives no set hit rate. Measure recent minus adjacent matches with `renut_reuse_census` and time fills with `renut_steady_census`. The ten-second aggregate is too coarse for a landing, so snapshot counters at the race markers. Separate resolution time from descriptor writes and binding. A hash of guest inputs alone cannot justify replay.

If material time remains, compare resolved handles, sampler state, resource generations, surface aliases, resolve state and descriptor lifetime on A → B → A transitions. Preserve barriers and sampled-resource tracking. Run the normal path in parallel for verification and inject one mismatch. Only benchmark with verification off. The maximum saving is the measured avoidable work on matching draws less lookup and validation overhead.

**2. Inspect draw setup and memory checks.** Patch lines 1834–1910 batch consecutive type-0 writes and avoid debug register lookups. The float-constant path groups consecutive rows. Lines 113640–113730 check valid page masks with acquire loads before the slow path. The verifier takes a lock, so it cannot establish race freedom in production. The README's 2.7% applies to command-thread CPU per draw. Check actual Switch time in constant packing and invalidation first. A lock-free shortcut requires evidence that every writer publishes invalidation before consumption.

**3. Audit redundant transfers with image checks.** Lines 113952 and 116746 onward cover remapping eligible MSAA clears to the owning surface, excluding overwritten regions, direct resolves and populating the texture that would be reloaded. Their direct-resolve verifier compares written words. Our resolve hook already skips eligible copies. Count remaining copies followed by reloads and compare output including partial rectangles, depth/stencil, aliasing and later CPU reads. Keep AF, MSAA, SSAO and RCAS unchanged.

**4. Defer another submit worker.** Lines 115414 onward offload eligible mid-frame work but keep swap synchronous. The code also batches occlusion operations and distinguishes full report addresses. On three cores, moving more work onto another runnable thread could delay the mixer. Check actual submission stalls and query costs first.

## Diagnostics worth adopting

The [diagnostic build][diag] observes track sound-bank opens, records swaps in a ring and captures selected detailed frames. Its [operator guide][guide] and [manual comparison instructions][ab] are useful for repeatable routes. The 50 ms hitch trigger would have missed **every frame** in the landing window. A sound-bank open identifies the course but cannot timestamp Go or a landing. The [shader seed][seed] merges compatible records after header checks. Its 1,444 pipelines and 586 shaders describe PC coverage. Our 1,018 variants use different keys. Check for first-use compiles per course locally.

For the next Lite run keep normal priorities and three cores. Trigger a short in-memory trace on a lost lap or repeated block. Record mix start/end, per-thread CPU deltas, poll and sleep times, render work and actual boost/contact state if available. Compare clean and late intervals at the same section and swap phase. Repeat the jump with and without boost, then compare wake crossings without a jump. Exclude recovery, walls and screenshot calls. If the mixer finishes just before wrap, test one immediate poll before the existing sleep with a strict limit. Count extra CPU and unsuccessful polls as well as repeats. A sustained busy loop could worsen contention.

[tree]: https://github.com/monscriser/HydroThunderPORT/tree/355897908d24aeeb91d06479725a9e3d48839d65
[patch]: https://github.com/monscriser/HydroThunderPORT/blob/355897908d24aeeb91d06479725a9e3d48839d65/rexglue-modifications.patch
[prov]: https://github.com/monscriser/HydroThunderPORT/blob/355897908d24aeeb91d06479725a9e3d48839d65/provenance.json
[final]: https://github.com/monscriser/HydroThunderPORT/blob/355897908d24aeeb91d06479725a9e3d48839d65/NOTAS-FINAL-BUILD.md
[readme]: https://github.com/monscriser/HydroThunderPORT/blob/355897908d24aeeb91d06479725a9e3d48839d65/README.md#release-highlights
[spin]: https://github.com/monscriser/HydroThunderPORT/blob/355897908d24aeeb91d06479725a9e3d48839d65/app/src/ht_spin_backoff.h
[cmake]: https://github.com/monscriser/HydroThunderPORT/blob/355897908d24aeeb91d06479725a9e3d48839d65/app/CMakeLists.txt#L127-L151
[pgo]: https://github.com/monscriser/HydroThunderPORT/tree/355897908d24aeeb91d06479725a9e3d48839d65/pgo
[diag]: https://github.com/monscriser/HydroThunderPORT/blob/355897908d24aeeb91d06479725a9e3d48839d65/app/src/ht_diag.h
[guide]: https://github.com/monscriser/HydroThunderPORT/blob/355897908d24aeeb91d06479725a9e3d48839d65/tools/diag/LEIA-ME-DIAGNOSTICO.md
[ab]: https://github.com/monscriser/HydroThunderPORT/blob/355897908d24aeeb91d06479725a9e3d48839d65/tools/test/manual_ab_893_LEIA-ME.md
[seed]: https://github.com/monscriser/HydroThunderPORT/blob/355897908d24aeeb91d06479725a9e3d48839d65/app/src/ht_shader_seed.h
