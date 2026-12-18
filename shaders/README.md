# shaders (masseffect-nx's shader tools, not part of Renut's build)

This folder came with the structure the base grew from (banjo-nx, which took it from masseffect-nx's Mass Effect port):
its own XenosRecomp copy, the tools that made masseffect-nx's SPIR-V shader package (`masseffect_shaders.mesp`), and
their WebAssembly recipes. **Renut's renderer does not use it.** Nothing in the base's build compiles it; only
`tools/wrap_discovered.py` still calls one of its scripts (`tools/wrap_raw_shader.py`).

Hydro Thunder uses `app/thirdparty/reblue-XenosRecomp` and the shader tools in `tools/`. See the [Docker build guide](../docs/building.md#3-shaders-and-installation).

[Upstream XenosRecomp README](README.upstream.md) · [License](LICENSE.md)
