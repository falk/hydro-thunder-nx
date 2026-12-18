# Hydro Thunder Hurricane upstream sync

On 2026-12-18 the port moved from `f4ee8fea` to [`14672d47`](https://github.com/ChanseyIsTheBest/renut_nx_ultimate_base/commit/14672d476db11053325eb9e36fa16c37fe98e01c). The merge includes all nine commits covering ports 796–948 and the sync tooling.

## Port decisions

- Keep Hydro Thunder’s README, native and localization lists, and prefetch rules. The Katamari SDK hooks and hot-root compiler list target different guest addresses and default to off here.
- Keep the Quality and Performance presets alongside the new upscaler and LSFG controls. Preserve the presentation ordinal when passing the LSFG frame images to the render thread.
- Keep repeat muting alongside the output limiter. Output gain stays at unity.
- Use the bounded IPC fallback for a self handle when a loader has supplied none. Keep the loader handle on hardware.
- Keep Katamari’s composite and UI shader hashes out of the game defaults. No new graphics or prefetch experiments are enabled.

## Rebuilding and testing

Regenerate from a fresh XEX translation with the updated host SDK and run the complete post-codegen pipeline once. Rebuild XenosRecomp, UAM, the GLSL package, and the DKSH cache and index together. An external `deko3d_glsl.bin` on the SD card takes precedence over the embedded package. Verify the shader count in the startup log before timing a run.

The Linux checks use devkitA64 on PATH. The port tests check Hydro Thunder’s native hooks, graphics settings and menu order. The held-clear check compares the actual queue submissions. The prefetch test counts calls at the generated prefetch expression.
