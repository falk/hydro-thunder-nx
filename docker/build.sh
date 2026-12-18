#!/usr/bin/env bash
# docker/build.sh: build hydro-thunder-nx.nro and the precompiled generic DKSH shader cache
# in Docker, so only Docker and git are needed on the host.
# Needs your own copy of Hydro Thunder Hurricane's default.xex and Base.apf in app/assets/.
#   LTO=0      build everyday Switch NRO (faster link, no LTO/PGO)
#   JOBS=<n>   number of parallel compile jobs (default: nproc)
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
if [ ! -f "$REPO/app/assets/default.xex" ]; then
    echo "no app/assets/default.xex: put your own copy of Hydro Thunder Hurricane's default.xex in app/assets/"
    exit 1
fi
if [ ! -f "$REPO/app/out/renut_switch/shader_cache_switch.cpp" ] && [ ! -f "$REPO/app/assets/Base.apf" ]; then
    echo "no app/assets/Base.apf: put your own copy of Hydro Thunder Hurricane's Base.apf in app/assets/"
    exit 1
fi

IMAGE="hydro-thunder-nx-builder:latest"
docker image inspect "$IMAGE" >/dev/null 2>&1 || docker build -t "$IMAGE" -f "$REPO/docker/Dockerfile" "$REPO"

docker run --rm -u "$(id -u):$(id -g)" -v "$REPO:/work" \
    -e LTO="${LTO:-1}" -e JOBS="${JOBS:-$(nproc)}" "$IMAGE" bash -c '
    set -euo pipefail

    # 0. Expose container SPIRV-Cross and uam where tools/deko3d_*.py expect them
    mkdir -p out/deko3d_tools/spirv-cross-build out/deko3d_tools/uam-build
    [ -x out/deko3d_tools/spirv-cross-build/spirv-cross ] || ln -sf /opt/ht-tools/spirv-cross out/deko3d_tools/spirv-cross-build/spirv-cross
    [ -x out/deko3d_tools/uam-build/uam ] || ln -sf /opt/ht-tools/uam out/deko3d_tools/uam-build/uam

    # 1. Host rexglue codegen (built once into sdk/out/linux-amd64)
    if [ ! -x sdk/out/linux-amd64/rexglue ]; then
        cmake -S sdk -B sdk/out/build/linux-host -G Ninja -DCMAKE_BUILD_TYPE=Release \
            -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++
        ninja -C sdk/out/build/linux-host -j"$JOBS" rexglue
        mkdir -p sdk/out/linux-amd64
        cp -a sdk/out/build/linux-host/out/* sdk/out/linux-amd64/ 2>/dev/null || \
        cp -a sdk/out/build/linux-host/rexglue sdk/out/linux-amd64/
    fi

    # 2. Recompile default.xex + post-codegen passes when needed
    if [ ! -f app/generated/renut_init.h ] || [ app/assets/default.xex -nt app/generated/renut_init.h ] || \
       [ app/renut_config.toml -nt app/generated/renut_init.h ]; then
        mkdir -p out
        REXGLUE_DUMP_IMAGE=out/renut_image.bin sdk/out/linux-amd64/rexglue codegen app/renut_manifest.toml --ignore-stamp
        python3 -c '\''
p = "app/generated/renut_pch.h"
t = open(p).read()
t = t.replace("  PPCContext ctx;\n};", "  PPCContext saved;\n};", 1)
t = t.replace("rex_jmp_entry_.ctx = ctx;", "rex_jmp_entry_.saved = ctx;", 1)
t = t.replace("ctx = rex_jmp_entry_.ctx;", "ctx = rex_jmp_entry_.saved;", 1)
open(p, "w").write(t)
'\''
        python3 tools/post_codegen.py
    fi

    # Regenerate old hardware-clip packages and keep the two shader stages together.
    clip_stamp=app/out/renut_switch/fragment-clip.stamp
    if [ ! -f app/out/renut_switch/shader_cache_switch.cpp ] || [ ! -f app/out/renut_switch/deko3d_glsl_switch.cpp ] ||
       [ ! -f app/out/renut_switch/deko3d_glsl.bin ] || [ ! -f "$clip_stamp" ] ||
       [ tools/ht_fragment_clip.py -nt "$clip_stamp" ] || [ tools/deko3d_glsl_opt.py -nt "$clip_stamp" ]; then
        if [ ! -x out/apfx ]; then
            cc -O2 -I sdk/thirdparty/libmspack/libmspack/mspack \
                tools/apfx.c sdk/thirdparty/libmspack/libmspack/mspack/lzxd.c -o out/apfx
        fi
        if [ ! -d out/apf_unpacked/base ]; then
            mkdir -p out/apf_unpacked/base
            out/apfx app/assets/Base.apf out/apf_unpacked/base
        fi
        mkdir -p out/renut_shader_dump
        python3 tools/renut_shader_dump.py --image out/renut_image.bin --out out/renut_shader_dump
        python3 -c '\''
import glob, os, struct, xxhash, tools.renut_shader_dump as rsd
out = "out/renut_shader_dump"
for p in glob.glob("out/apf_unpacked/base/**/*", recursive=True):
    if not os.path.isfile(p): continue
    d = open(p, "rb").read()
    for h in rsd.find_shader_headers(d, aligned=False):
        virt, phys = struct.unpack_from(">II", d, h + 4)
        blob = d[h:h + virt + phys]
        if len(blob) != virt + phys: continue
        kind = "vs" if struct.unpack_from(">I", d, h)[0] & 1 else "ps"
        dst = os.path.join(out, f"{kind}_{xxhash.xxh3_64_hexdigest(blob)}.bin")
        if not os.path.exists(dst):
            open(dst, "wb").write(blob)
'\''
        if [ ! -x out/xenos_recomp/XenosRecomp/XenosRecomp ]; then
            cmake -S app/thirdparty/reblue-XenosRecomp -B out/xenos_recomp -G Ninja \
                -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
                -DXENOS_RECOMP_RENUT=ON -DXENOS_RECOMP_DXIL=OFF \
                -DDXC_BIN_PATH=/opt/ht-tools/dxc/bin/dxc
        fi
        ninja -C out/xenos_recomp -j"$JOBS" XenosRecomp
        mkdir -p out/deko3d_shaders/early_alpha_hlsl out/deko3d_shaders/spirv out/pc-shaders/renut_gpu
        BANJO_HLSL_DUMP_ONLY=1 out/xenos_recomp/XenosRecomp/XenosRecomp \
            out/renut_shader_dump out/pc-shaders/renut_gpu/early_alpha_pass1.cpp \
            app/thirdparty/reblue-XenosRecomp/XenosRecomp/shader_common.h \
            out/deko3d_shaders/early_alpha_hlsl
        python3 tools/renut_early_alpha.py out/deko3d_shaders/early_alpha_hlsl
        BANJO_HLSL_OVERRIDE=out/deko3d_shaders/early_alpha_hlsl \
        BANJO_DEKO3D_SPIRV_DIR=out/deko3d_shaders/spirv \
            out/xenos_recomp/XenosRecomp/XenosRecomp \
            out/renut_shader_dump out/pc-shaders/renut_gpu/shader_cache.cpp \
            app/thirdparty/reblue-XenosRecomp/XenosRecomp/shader_common.h
        python3 tools/renut_switch_shader_cache.py --pc out/pc-shaders
        python3 tools/deko3d_shaders.py --spirv out/deko3d_shaders/spirv --out out/deko3d_shaders --jobs "$JOBS" --no-uam
        python3 tools/deko3d_glsl_opt.py --fragment-clip --in out/deko3d_shaders/glsl --out out/deko3d_shaders/glsl_opt --jobs "$JOBS"
        python3 tools/deko3d_shader_package.py --glsl out/deko3d_shaders/glsl_opt --out app/out/renut_switch
    fi

    # 4. Precompile all generic shader variants so unseen boats/effects/maps do not stall at runtime
    if [ ! -f "$clip_stamp" ] || [ ! -f out/deko3d_shaders.bin.idx ] || [ ! -f out/deko3d_shaders.bin ] || [ app/out/renut_switch/deko3d_glsl.bin -nt out/deko3d_shaders.bin ]; then
        python3 tools/deko3d_variant_cache.py \
            --glsl out/deko3d_shaders/glsl_opt \
            --generic --shipped-only --jobs "$JOBS" \
            --out out/deko3d_shaders.bin
        python3 tools/deko3d_cache_index.py out/deko3d_shaders.bin
        touch "$clip_stamp"
    fi

    # 5. Build Switch NRO (LTO + PGO by default, or everyday with LTO=0)
    if [ "$LTO" = "0" ]; then
        BUILD_DIR="app/out/switch"
        EXTRA_CMAKE=(-DBANJO_SWITCH_LTO=OFF -DBANJO_PGO=)
    else
        BUILD_DIR="app/out/switch-lto"
        PGO_MODE=""
        if ls pgo-inplace/*.gcda >/dev/null 2>&1; then
            PGO_MODE="use"
        fi
        EXTRA_CMAKE=(-DBANJO_SWITCH_LTO=ON "-DBANJO_PGO=$PGO_MODE")
    fi

    cmake -S app -B "$BUILD_DIR" -G Ninja \
        -DREXSDK_DIR="$PWD/sdk" -DCMAKE_TOOLCHAIN_FILE=/opt/devkitpro/cmake/Switch.cmake \
        -DCMAKE_BUILD_TYPE=Release \
        -DBANJO_DEKO3D_SPIRV_CROSS=/opt/ht-tools/spirv-cross \
        -DBANJO_DEKO3D_UAM=/opt/ht-tools/uam \
        -DRENUT_DXC=/opt/ht-tools/dxc/bin/dxc \
        "${EXTRA_CMAKE[@]}"
    cmake --build "$BUILD_DIR" -j"$JOBS"

    python3 tools/fixed_ctx_check.py --objdump /opt/devkitpro/devkitA64/bin/aarch64-none-elf-objdump "$BUILD_DIR/renut"
    mkdir -p out
    cp "$BUILD_DIR/renut.nro" out/hydro-thunder-nx.nro
    cp app/out/renut_switch/deko3d_glsl.bin out/deko3d_glsl.bin
    echo "Built out/hydro-thunder-nx.nro, out/deko3d_glsl.bin, out/deko3d_shaders.bin and out/deko3d_shaders.bin.idx"
'
