# Building Hydro Thunder Hurricane for Switch

Follow the [Docker quick start](../README.md#building) for a normal release build. Run commands from the repository root.

## 1. Game files

Copy `default.xex` and `Base.apf` from your own Xbox 360 game (title ID `5841096A`) into `app/assets/`. The Switch also needs the full extracted game under [`game_root/`](../README.md#installing).

For the same shader coverage as the Lite test, supply the optional inputs before the first build.

| Input | Additional shaders in the test |
| --- | ---: |
| `app/assets/default.xex` and `app/assets/Base.apf` | 480 |
| `app/assets/Pack01.apf` | 41 |
| Captured Xenos containers in `out/shader_capture/` | 40 |

Use lowercase names such as `vs_<16 hex digits>.bin` and `ps_<16 hex digits>.bin` for captures. The cache builder skips variants whose shaders are absent and reports the count. Use a fresh checkout when changing the input set to avoid reusing generated shaders.

## 2. Docker builds

| Command | Result |
| --- | --- |
| `docker/build.sh` | Release with link-time optimization (LTO) and profile-guided optimization (PGO) |
| `LTO=0 docker/build.sh` | Faster development link without LTO or PGO |
| `PGO=generate docker/build.sh` | Instrumented `out/hydro-thunder-train.nro` for collecting a new profile |

Set `JOBS` to limit parallel compilation. Docker checks the builder image against the Dockerfile and UAM sources each time. The host SDK uses Clang 19. The Switch build uses devkitA64. For a full rebuild, start in a fresh checkout and supply the game files again.

## 3. Shaders and installation

The build extracts the available shaders, applies pixel shader clipping for water reflections, and compiles generic and specialized variants. `docker/ht-variants.txt` stores shader hashes and specialization constants.

Copy `out/hydro-thunder-nx.nro`, `out/deko3d_shaders.bin` and `out/deko3d_shaders.bin.idx` together to `sdmc:/switch/hydro-thunder-nx/`. The NRO embeds the GLSL package. If you already use an external `deko3d_glsl.bin`, update it from the same build because it takes precedence. See [Installing](../README.md#installing) for launch instructions.

## 4. Profile-guided optimization

The Docker profile in `docker/profile/` comes from Lake Powell on a Switch Lite. Both training and release containers mount the checkout at `/work`. GCC uses source paths and control flow to match profile records. The release script checks three renderer files before copying the NRO. If the check fails, verify the source revision, compiler and paths. Native builds use their own counts in `pgo-inplace/`.

To refresh the Docker profile, build with `PGO=generate docker/build.sh`, run `out/hydro-thunder-train.nro` on the console, and copy just the new `banjo_pgo_*.stream` to `out/streams/`. Start with an empty `out/training-profile/` and merge inside the builder.

```sh
docker run --rm -u "$(id -u):$(id -g)" -v "$PWD:/work" hydro-thunder-nx-builder:latest \
  python3 tools/pgo_merge.py out/streams out/training-profile --gen-build app/out/docker-train/renut.nro
```

Replace `docker/profile/` with the merged counts and `source_root.sha256`, then build with a fresh `app/out/docker-lto/` directory. The shader list in `docker/ht-variants.txt` contains stage hashes and specialization values. The builder compiles these against the shaders extracted from your game.

## Graphics settings

The [Graphics Mode menu](../README.md#graphics-modes) writes the following values to `sdmc:/switch/hydro-thunder-nx/hydro-thunder.toml` when you change presets and close the menu. To edit them manually, close the game first and update the existing keys.

| TOML key | Quality (default) | Performance |
| --- | --- | --- |
| `frame_cap` | `"30"` | `"Off"` |
| `renut_anisotropic_filtering` | `"4x"` | `"2x"` |
| `msaa_level` | `1` | `1` |
| `renut_rcas` | `true` | `true` |
| `renut_rcas_stops` | `1.0` | `1.0` |

The cap is a quoted string. Setting only `frame_cap = "Off"` leaves the other graphics settings unchanged. A value of `1` for `msaa_level` means one sample per pixel, which keeps pixel shader clipping active for water reflections.

## 5. Switch Lite results

On 18 December 2026 we tested the Lake Powell race opening twice per build on a Switch Lite. We used the same scripted inputs, uncapped 720p handheld rendering, 1× MSAA, 2× anisotropic filtering, a 460.8 MHz GPU and 1331.2 MHz memory. Each sample covers the seventh ten-second frame pacing report. These results describe Performance mode on the Lite. Quality mode targets 30 FPS, and docked performance was outside this test.

| Build | FPS by run | Mean FPS | Mean 1% low | Mean GPU time | Mean render thread time |
| --- | --- | ---: | ---: | ---: | ---: |
| Native | 53.76, 53.87 | 53.82 | 31.83 FPS | 18.27 ms | 6.44 ms |
| Docker | 53.67, 53.57 | 53.62 | 31.40 FPS | 18.36 ms | 6.44 ms |

Both builds loaded 561 shaders and 1,912 variants. All four runs had zero blocking shader compiles and zero logged errors. Docker averaged 0.36% below native in this short comparison. Other tracks and longer races may differ.
