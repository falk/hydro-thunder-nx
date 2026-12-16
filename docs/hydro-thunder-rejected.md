# Lite audit of rejected function copies

Four targeted caller changes cover **2.453 CPU-ms/frame** in the original guest functions. Removing both line budgets reaches **2.675 CPU-ms/frame** on the same measure. These are execution costs. Only the fraction eliminated by better code, plus any avoided call overhead, can be saved. No new game binary was timed.

## Targets

The following settings are proposed for individual rows in [localized_bulk.txt](../app/src/cpu/hot/localized_bulk.txt). Keep the total budget at 6,000. The generator treats a root separately from functions it pulls into that root. In particular, adding a new hook alone may miss a direct `__imp__` call.

| Caller | Proposed option | Target | Indexed lines of target | CPU-ms/frame | Approach | Landing |
|---|---|---|---:|---:|---:|---:|
| 823736D8 | member=1300 | 823723C0 | 1,295 | 1.184 | 1.878 | 1.390 |
| 82370A98 | member=1420 | 8236FB40 | 1,419 | 0.721 | 1.118 | 1.198 |
| 823AF2A0 | member=1300 | 823B9C58 | 1,298 | 0.326 | 0.622 | 0.368 |
| 8212EEF0 | member=1300 | 8212F1C8 | 207 | 0.222 | 0.153 | 0.197 |

The first two are mixer leaf functions with separate channel-count branches and one indexed direct caller each. The [first filter](hydro-thunder-perf.md#guest-mixer-timeline-and-active-racing) uses 1,295 lines under the generator's counting rules. Counting physical file lines including comments overstates its size. The second contains many floating-point loads, stores and fused operations. The third converts integers to floats and has three indexed callers, including 8235F828. Its row is an upper estimate for the proposed caller. The fourth runs mainly on a worker and brings 11 members totaling 1,285 lines. All four calls use the original entry point. Indirect callers and individual caller contributions are unknown.

The pair costs **1.905** on average and **2.588** on landing. A 10%, 25% or 50% reduction in their measured cost would save 0.191, 0.476 or 0.953 CPU-ms/frame respectively. Across all four targets the corresponding figures are 0.245, 0.613 and 1.227. These scenarios assume complete coverage. Scalar localization alone might save little or regress. A 50% cost reduction requires twice the throughput. The earlier 0.7–1.2 ms prediction for 823723C0 alone was too optimistic for these data. Its entire average cost is 1.184 ms.

The two filters cost **2.996** on the approach with no repeats. This exceeds the landing cost despite five repeats there. They are opportunities for mixer headroom, with no evidence here of a filter workload spike causing the misses. CPU-ms summed across threads do not convert directly to frame time or FPS.

## Refusals and coverage

I matched 1,062 generated headers against the saved pre-instrumentation index and replayed [the closure selector](../tools/localize_native.py#L1845). Every recorded rejection matched. The 447 roots with refusals left 1,880 caller-to-callee entries covering 1,130 distinct targets. Of those entries 1,262 hit the member limit, 118 hit the total budget and 500 had other reasons. Another 17 roots failed generation due to the same unsupported switch-body call in 824F71B8. Their 135 refusals bring the full count to **2,015 entries and 1,188 distinct targets**. Combined member and total counts of 1,296 and 136 match the build log. None of the 17 failed roots received samples in the eight race windows.

Among emitted roots' rejected targets, 73 had samples in unlocalized generated code totaling 2.820 CPU-ms/frame. Another 143 already ran as copies totaling 15.826 CPU-ms/frame. Charging their whole runtime to the rejection would greatly inflate the estimate. The rest were hooked or unsampled. Original-code exposure below counts each target once per policy, even when multiple callers could include it. It excludes already localized code and hooks. It cannot measure costs attributed to the callers themselves.

| Member / total budget | Formerly rejected entries admitted | Distinct targets | Original-code CPU-ms/frame | Added indexed lines across roots | Disabled copy added to callers |
|---|---:|---:|---:|---:|---:|
| Four targeted overrides | 4 | 4 | 2.453 | 5,297 | 0 |
| 1,300 / 6,000 | 24 | 13 | 1.733 | 25,662 | 0 |
| 1,420 / 6,000 | 43 | 25 | 2.463 | 43,365 | 0 |
| 2,400 / 6,000 | 106 | 63 | 2.523 | 140,378 | 2 |
| 4,800 / 24,000 | 573 | 302 | 2.574 | 807,487 | 2 |
| Both size checks effectively removed | 1,141 | 648 | 2.675 | 2,548,927 | 2 |

Added lines count repeated member bodies across roots before compilation. At 2,400 one previously accepted call is displaced. More importantly, the wider policies admit **823A6560** into 823ABA30 and 823AB690. Its own hook is off after a repeatable Lite guard mismatch. That flag does not exclude it from another root's closure. Keep those changes out pending a separate correctness fix.

## Root selection

The original translated profile contained 1,557 generated functions. Of these 1,060 have enabled list entries, one is disabled, 17 failed generation, 426 fall under the small-function heuristic and 49 under the tiny-leaf heuristic. Four others pass the current checks but were absent from the list for an unresolved historical reason. Together those four cost under 0.001 CPU-ms/frame in the newer samples. The original translation retained only 89.5% of samples. Absence from that profile is not evidence that a function never ran.

Across eight newer captures 505 original generated functions accounted for **4.149 CPU-ms/frame**. Reapplying the [bulk selection thresholds](../tools/switch_hot_bulk.py) to pooled samples gives the following breakdown. Sampling rates and window lengths differ from the historical selection, so these are candidates for review.

| Classification | Functions | CPU-ms/frame |
|---|---:|---:|
| Eligible for consideration | 152 | 3.522 |
| Below 40 instructions and 50 samples | 244 | 0.284 |
| Tiny leaves | 86 | 0.150 |
| Source mentions requiring review | 23 | 0.193 |

Of the 152 candidates, 131 had zero translated samples and account for 3.269 CPU-ms/frame. The four targets above overlap with those candidates. Do not add the two tables. Outside the rejected calls, review mixer routine 8235F828 (0.248) and worker routine 821D65B0 (0.092, rising to 0.309 in the short landing window). Neither has an indexed direct caller. Check how they are dispatched before adding hooks.

## Reproduction and limits

Run `python3 tools/hydro_water/rejected.py` from the repository root with the archived local inputs. The [audit script](../tools/hydro_water/rejected.py) reads the original localization index, generated headers, post_codegen8 log and matching ELF for each trace. For historical selection it uses the archived translation ELF in the output directory or an explicit `--original-elf`. It checks two known profile counts. Without that ELF the historical columns are blank.

* [Function ranking](../out/race15/rejected/functions.csv) includes per-run CPU-ms/frame and the original selection counts.
* [Every emitted-root refusal](../out/race15/rejected/edges.csv) includes replay reasons. A blank policy cell means the call was accepted.
* [Membership changes](../out/race15/rejected/changes.csv) lists growth, displaced members and disabled entries.
* [Failed roots](../out/race15/rejected/failed.csv) and [their refusals](../out/race15/rejected/failed_edges.csv) are separate because those copies never shipped.

The first 45 seconds after Go in wbase, wnative, wscalar, wscalar2, wnative2, wmix, wdrive and drop cover 10,787 swaps on three cores. Each sample contributes its CPU delta to its observed function. Shared addresses use the bulk tool's alias and in-place copy rules. The two 45-frame drop windows cover 25–26.5 and 31.5–33 seconds and are not added again. The pooled sample mixes scalar and NEON probes, differing routes, possible wall time and capture overhead. It measures coverage. For an actual gain, guard the two filter callers first, then compare matched moving sections with unchanged priorities and graphics. Record mixer CPU, lost laps, repeats and frame percentiles.
