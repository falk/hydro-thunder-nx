# Hydro Thunder Hurricane documentation

- [Build with Docker](building.md) and [install on Switch](../README.md#installing).
- [Compare the native and Docker builds on a Switch Lite](building.md#5-switch-lite-results).
- [Find the game and renderer sources](../app/README.md).
- [Check the Lake Powell water kernels](../tools/hydro_water/README.md).
- [Third-party notices and credits](../THIRD_PARTY_NOTICES.md).

## Technical references

These guides come from [ReNuT Ultimate at `14672d47`](https://github.com/ChanseyIsTheBest/renut_nx_ultimate_base/tree/14672d476db11053325eb9e36fa16c37fe98e01c/docs/). Measurements, defaults and commands in examples refer to the named ports. Use the [Hydro Thunder build guide](building.md) for this checkout.

| Topic | References |
| --- | --- |
| Guest CPU | [Optimizing functions](optimising-functions.md), [native implementations](hand-and-machine-optimising-guide.md), [memory predictor](memory-predictor.md), [BOLT](bolt-switch.md) |
| Renderer | [Render thread settings](render-thread-turn-offs.md), [shader prediction and compression](shader-variant-predictor.md) |
| Runtime | [Optional features](off-by-default.md), [media compression](media-compression.md) |
| Xbox SDK | [XDK versions](xdk-versions.md), [hook and layout differences](xdk-notes.md) |

References in source comments to numbered ports and game-code ideas use the upstream [fixes and attribution table](https://github.com/ChanseyIsTheBest/renut_nx_ultimate_base/blob/14672d476db11053325eb9e36fa16c37fe98e01c/docs/ultimate-fixes.md) and [code generation reference](https://github.com/ChanseyIsTheBest/renut_nx_ultimate_base/blob/14672d476db11053325eb9e36fa16c37fe98e01c/docs/game-code-ideas.md). The [Katamari examples](https://github.com/ChanseyIsTheBest/renut_nx_ultimate_base/blob/14672d476db11053325eb9e36fa16c37fe98e01c/docs/katamari-notes.md) document the original renderer and hooks.
