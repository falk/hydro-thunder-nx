# hydro-thunder-nx

An unofficial Nintendo Switch port of **Hydro Thunder Hurricane** (Xbox 360, 2010), made by static recompilation with native ARM64/NEON hot paths and a native deko3d renderer.

It is built on [ReXGlue](https://github.com/rexglue/rexglue-sdk) and [renut_nx_ultimate_base](https://github.com/ChanseyIsTheBest/renut_nx_ultimate_base): the game's PowerPC code is translated to C++ ahead of time, the Xbox 360 kernel, XDK and Direct3D 9 are provided by the runtime, and Xenos shaders and draw state run natively on the Switch GPU through deko3d and `uam`.

> [!NOTE]
> This project does not include any game files or recompiled game code. I will never distribute a compiled `.nro`, as it contains copyrighted game code. You must build it yourself from your own legally acquired Xbox 360 copy of **Hydro Thunder Hurricane** (Title ID `5841096A`, `default.xex`).

> [!WARNING]
> Work in progress. Menus and races play on real hardware, but expect bugs. See [Status](#status).

## Installing

1. Build `hydro-thunder-nx.nro` and the precompiled shader cache from your own copy of the game (see [Building](#building)). No builds are distributed.
2. On the SD card, make this layout:
   ```
   sdmc:/switch/hydro-thunder-nx/hydro-thunder-nx.nro
   sdmc:/switch/hydro-thunder-nx/deko3d_shaders.bin       precompiled DKSH shader cache (from build)
   sdmc:/switch/hydro-thunder-nx/deko3d_shaders.bin.idx   index for fast startup (from build)
   sdmc:/switch/hydro-thunder-nx/game_root/               the game's extracted files (default.xex and data folders)
   ```
3. Start it from the Homebrew Menu opened through a game (hold **R** while launching a game), or through a Sphaira forwarder pointing at `sdmc:/switch/hydro-thunder-nx/hydro-thunder-nx.nro`. Applet mode (the Album) does not have enough memory.

`docker/build.sh` precompiles generic shader variants and the specialized variants recorded on the Lite into `deko3d_shaders.bin` so unseen boats, effects and tracks draw immediately while specialized variants compile asynchronously in the background (`banjo_deko3d_async_variants = true`). Without `deko3d_shaders.bin`, the first visit to a track or effect will stutter while missing generic shaders compile on the Switch CPU.

Water reflections use pixel shader clipping by default. When upgrading, replace the NRO and both cache files together. If the SD folder has an external `deko3d_glsl.bin`, replace it with the matching file from `out/` so it cannot override the new shaders with an older set. Set `msaa_level = 1` in existing settings and keep `rr6_user_clip_plane = true`. The two graphics presets use single-sample rendering.

## Graphics modes

Press **A+B+X+Y+L+R** together in game, choose **Graphics Mode**, then close the menu to apply and save your selection. You can change modes during a race without restarting. The default menu shortcut is configurable.

| Mode | Frame rate | Texture filtering | Best for |
| --- | --- | --- | --- |
| **Quality (30 fps)** · default | Targets 30 FPS, or 33.3 ms per frame | 4× anisotropic | Even frame pacing and sharper textures viewed at an angle |
| **Performance (Unlocked)** | No fixed target or cap | 2× anisotropic | Smoother motion when the hardware can render more than 30 FPS |

**Quality** aims to show each frame for two refreshes on a 60 Hz display. **Performance** lets the frame rate vary with the scene. The Docker build averaged **53.62 FPS** in the [Lake Powell opening on Switch Lite](docs/building.md#5-switch-lite-results). Expect variation between tracks and effects. Neither mode guarantees 60 FPS.

Both presets use the same default render resolution of **720p handheld** and **1080p docked**, with dynamic resolution off. Both disable MSAA and enable AMD RCAS sharpening at 50%. Switching to Performance keeps the same resolution and reduces texture filtering.

### Other options

Settings are saved to `sdmc:/switch/hydro-thunder-nx/hydro-thunder.toml`. See the [preset values](docs/building.md#graphics-settings) if you edit the file by hand.

| Option | Effect |
| --- | --- |
| **Brightness** | Live display gamma/brightness adjustment (`-5` to `+3`). |
| **Rumble** | Toggle controller vibration. |
| **Controls & Menu** | Xbox/Switch face-button layout, sideways Joy-Con, right-stick throttle, menu combo, color, font and opacity. |

When launched from a Sphaira forwarder (`05B9B7E2B0ED7000`), `four_core_mode = true` (enabled by default in the built-in config) writes Atmosphere's ExeFS NPDM so subsequent launches use all four CPU cores.

## Status

- Boots, runs menus, boat select and Lake Powell races on a Switch Lite (3 cores, 720p handheld, 460.8 MHz GPU) with the 3D scene, planar water reflections, shadows, SSAO, screen-water effects, HUD and AMD RCAS sharpening.
- **Switch Lite performance** (18 December 2026). The uncapped Lake Powell opening averaged **53.62 FPS** with Docker and **53.82 FPS** with the native build. Each result covers two ten-second samples at 720p. All four samples ran without blocking shader compilation. See the [benchmark conditions and 1% lows](docs/building.md#5-switch-lite-results).
- **Audio**: Built-in XMA frame cache (`banjo_xma_frame_cache = true`, 128 MB, ~92–95% hit rate) cuts XMA decoder CPU ~5x (24% → ~4.5% of a core). Placing the guest FMOD mixer (`XT@823535B8`) off the renderer core (`0x5`) at priority `0x38` eliminates ~99.6% of full-buffer audio repeats during racing.
- **Native ARM64/NEON hot paths**:
  - `app/src/cpu/hot/hydro_water.h`: bit-exact NEON kernels for the ocean wave spectrum, FFT butterfly, scale and slope passes (`sub_8218A6C0`, `sub_821D31B0`; verified against 100,000 randomized cases under `qemu-aarch64`).
  - `app/src/cpu/hot/banjo_hand_natives.h`: native `memcpy`/`memset`/`memmove`, shader constant writers, sine, half-float lerp (`sub_823A5140`) and point transform (`sub_823FBD18`).
- Synced with [renut_nx_ultimate_base at `14672d47`](https://github.com/ChanseyIsTheBest/renut_nx_ultimate_base/commit/14672d476db11053325eb9e36fa16c37fe98e01c). Ports 796–948 include code generation batch 8, tiled resolves, LSFG changes, MAKO and UAM patch 19.

## Building

For the full shader set, add your own optional `Pack01.apf` and shader captures [before building](docs/building.md#1-game-files).

The game's code is translated from your own `default.xex` at build time. This repository and the build tools contain no game code, so every build needs your copy of the game.

Builds use Docker. Only [Docker](https://docs.docker.com/get-docker/) and git are needed, on Linux, macOS or Windows (WSL2).

```sh
git clone https://github.com/falk/hydro-thunder-nx
cd hydro-thunder-nx
mkdir -p app/assets
cp /path/to/your/game/default.xex /path/to/your/game/Base.apf app/assets/    # from your own copy (Title ID 5841096A)
docker/build.sh                                                              # -> out/hydro-thunder-nx.nro + out/deko3d_shaders.bin{,.idx}
```

The default build uses LTO and the bundled Docker PGO profile. The container reads the game files from a mounted directory on the host.

See the [build guide](docs/building.md) for outputs, faster development builds, shader coverage and profile training.

### Run

Copy `out/hydro-thunder-nx.nro`, `out/deko3d_shaders.bin`, `out/deko3d_shaders.bin.idx` and `game_root/` to the SD card as described in [Installing](#installing). For quick testing over the network, open the Homebrew Menu, press **Y** for the netloader, and run:

```sh
$DEVKITPRO/tools/bin/nxlink -s -a <switch-ip> -p hydro-thunder-nx/hydro-thunder-nx.nro out/hydro-thunder-nx.nro
```

## Layout

| Path | Contents |
| --- | --- |
| `app/renut_config.toml` | Recompiler configuration: functions, hooks, overrides, `longjmp` |
| `app/katamari_switch*.toml` | Built-in Switch defaults and player template (`hydro-thunder.toml`) |
| `app/src/cpu/hot/` | Hand-written ARM64/NEON natives (`hydro_water.h`, `hydro_dsp.h`, `banjo_hand_natives.h`) and localized copy lists |
| `app/src/renut_engine/gpu/` | Native Direct3D 9 → deko3d renderer, XDK 2.0.11164 hooks and host shaders (including RCAS in `present_ps.hlsl`) |
| `app/src/game_menu.cpp` | In-game Switch options menu |
| `sdk/` | ReXGlue SDK with Switch/Horizon runtime and codegen passes |
| `tools/` | Post-codegen passes, shader package/cache builders, Switch Lite runners and tests |
| `docker/` | The Docker build environment and `docker/build.sh` |
| `pgo-inplace/` | Native build PGO counts from the Switch Lite |
| `docker/profile/` | Switch Lite PGO counts for the Docker build at `/work` |
| [`docs/`](docs/README.md) | Build guide, benchmark results and technical references |

## Credits

- [htrecomp](https://github.com/visibou/htrecomp) and [HydroThunderPORT](https://github.com/monscriser/HydroThunderPORT), for inspiration.
- [ReXGlue](https://github.com/rexglue/rexglue-sdk) and [XenonRecomp](https://github.com/hedge-dev/XenonRecomp), the static recompiler and runtime.
- [renut_nx_ultimate_base](https://github.com/ChanseyIsTheBest/renut_nx_ultimate_base) and [reNut](https://github.com/masterspike52/reNut), the Direct3D-to-deko3d renderer, shader pipeline and Switch optimization framework.
- [deko3d](https://github.com/devkitPro/deko3d), [UAM](https://github.com/devkitPro/uam) and [libnx](https://github.com/switchbrew/libnx) from devkitPro / switchbrew.
- Hydro Thunder Hurricane is © Vector Unit / Microsoft. This project is not affiliated with or endorsed by them.
