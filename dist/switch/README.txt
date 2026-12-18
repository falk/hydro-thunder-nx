Hydro Thunder Hurricane for Nintendo Switch
==========================================

Build from your own Xbox 360 copy (title ID 5841096A) with docker/build.sh.
Copy the following files from out/ to sdmc:/switch/hydro-thunder-nx/

  hydro-thunder-nx.nro
  deko3d_shaders.bin
  deko3d_shaders.bin.idx

Place the extracted game, including default.xex and Base.apf, in
sdmc:/switch/hydro-thunder-nx/game_root/

The NRO embeds the GLSL package. If you have an external deko3d_glsl.bin,
update it from the same build. Keep your hydro-thunder.toml settings and
saves when upgrading. The katamari-nx subfolder contains upstream examples
and can be skipped.

Hold R while launching a game to open the Homebrew Menu, then select
Hydro Thunder Hurricane. See the repository README for graphics settings.

Credits
-------
reNut's renderer by masterspike52 (its author permits its reuse in these ports), banjo-nx, sa2-nx (input,
CPU items), NetherSX2_nx by NaGaa95 (the four-core layout, MIT), battd_nx (the GPU arena), bejeweled3-nx and the zuma
ports (the hot-function method). GPL-3.0 where the sources are.
