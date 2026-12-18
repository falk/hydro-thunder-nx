#!/usr/bin/env bash
# docker/build.sh: build hydro-thunder-nx.nro and the precompiled DKSH shader cache
# in Docker, so only Docker and git are needed on the host.
# Needs your own copy of Hydro Thunder Hurricane's default.xex and Base.apf in app/assets/.
#   PGO=generate  build an instrumented training NRO (see README)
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
# Let Docker validate its layer cache against both the Dockerfile and the current UAM sources.
docker build -t "$IMAGE" -f "$REPO/docker/Dockerfile" "$REPO"
docker run --rm -u "$(id -u):$(id -g)" -v "$REPO:/work" \
    -e LTO="${LTO:-1}" -e JOBS="${JOBS:-$(nproc)}" -e PGO="${PGO:-use}" "$IMAGE" bash -c '
    set -euo pipefail

    # 0. Expose container SPIRV-Cross and uam where tools/deko3d_*.py expect them
    mkdir -p out/deko3d_tools/spirv-cross-build out/deko3d_tools/uam-build
    [ -x out/deko3d_tools/spirv-cross-build/spirv-cross ] || ln -sf /opt/ht-tools/spirv-cross out/deko3d_tools/spirv-cross-build/spirv-cross
    [ -x out/deko3d_tools/uam-build/uam ] || ln -sf /opt/ht-tools/uam out/deko3d_tools/uam-build/uam

    # 1. Host rexglue codegen (built once into sdk/out/linux-amd64)
    cmake -S sdk -B sdk/out/build/docker-codegen -G Ninja -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_C_COMPILER=clang-19 -DCMAKE_CXX_COMPILER=clang++-19 \
        -DCMAKE_CXX_FLAGS="-march=x86-64-v2"
    ninja -C sdk/out/build/docker-codegen -j"$JOBS" rexglue

    # 2. Recompile default.xex + post-codegen passes when needed
    if [ ! -f app/generated/.docker-post-complete ] || [ ! -f out/renut_image.bin ] || [ ! -f app/generated/renut_init.h ] || [ app/assets/default.xex -nt app/generated/renut_init.h ] || \
       [ app/renut_config.toml -nt app/generated/renut_init.h ]; then
        mkdir -p out
        rm -f app/generated/.docker-post-complete
        REXGLUE_DUMP_IMAGE=out/renut_image.bin sdk/out/linux-amd64/rexglue codegen app/renut_manifest.toml --ignore-stamp
        python3 -c '\''
p = "app/generated/renut_pch.h"
t = open(p).read()
t = t.replace("  PPCContext ctx;\n};", "  PPCContext saved;\n};", 1)
t = t.replace("rex_jmp_entry_.ctx = ctx;", "rex_jmp_entry_.saved = ctx;", 1)
t = t.replace("ctx = rex_jmp_entry_.ctx;", "ctx = rex_jmp_entry_.saved;", 1)
open(p, "w").write(t)
'\''
        RENUT_POST_FRESH=1 python3 tools/post_codegen.py
        touch app/generated/.docker-post-complete
    fi

    # Regenerate old hardware-clip packages and keep the two shader stages together.
    clip_stamp=app/out/renut_switch/fragment-clip.stamp
    if [ ! -f app/out/renut_switch/shader_cache_switch.cpp ] || [ ! -f app/out/renut_switch/deko3d_glsl_switch.cpp ] ||
       [ ! -f app/out/renut_switch/deko3d_glsl.bin ] || [ ! -f "$clip_stamp" ] ||
       [ app/assets/Pack01.apf -nt "$clip_stamp" ] || [ out/shader_capture -nt "$clip_stamp" ] ||
       [ tools/ht_fragment_clip.py -nt "$clip_stamp" ] || [ tools/deko3d_glsl_opt.py -nt "$clip_stamp" ]; then
        if [ ! -x out/apfx ]; then
            cc -O2 -I sdk/thirdparty/libmspack/libmspack/mspack \
                tools/apfx.c sdk/thirdparty/libmspack/libmspack/mspack/lzxd.c -o out/apfx
        fi
        if [ ! -d out/apf_unpacked/base ]; then
            mkdir -p out/apf_unpacked/base
            out/apfx app/assets/Base.apf out/apf_unpacked/base
        fi
        archives=(out/apf_unpacked/base)
        if [ -f app/assets/Pack01.apf ]; then
            mkdir -p out/apf_unpacked/pack01
            out/apfx app/assets/Pack01.apf out/apf_unpacked/pack01
            archives+=(out/apf_unpacked/pack01)
        fi
        python3 tools/renut_shader_dump.py --image out/renut_image.bin --out out/renut_shader_dump --dumps out/shader_capture
        python3 -c '\''
from pathlib import Path
import sys
from tools.renut_shader_dump import extract_containers
found = {"vs": 0, "ps": 0}
for folder in sys.argv[1:]:
    for p in Path(folder).rglob("*"):
        if p.is_file():
            extract_containers(p.read_bytes(), "out/renut_shader_dump", False, found)
'\'' "${archives[@]}"
        if [ ! -x out/xenos_recomp/XenosRecomp/XenosRecomp ]; then
            cmake -S app/thirdparty/reblue-XenosRecomp -B out/xenos_recomp -G Ninja \
                -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang-19 -DCMAKE_CXX_COMPILER=clang++-19 \
                -DXENOS_RECOMP_RENUT=ON -DXENOS_RECOMP_DXIL=OFF \
                -DXENOS_DXCOMPILER_LIB=/opt/ht-tools/dxc/lib/libdxcompiler.so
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

    # 4. Precompile generic stages and the specialized stages seen on the Lite.
    if [ docker/ht-variants.txt -nt "$clip_stamp" ] || [ tools/deko3d_variant_cache.py -nt "$clip_stamp" ] || [ ! -f "$clip_stamp" ] || [ ! -f out/deko3d_shaders.bin.idx ] || [ ! -f out/deko3d_shaders.bin ] || [ app/out/renut_switch/deko3d_glsl.bin -nt out/deko3d_shaders.bin ]; then
        python3 tools/deko3d_variant_cache.py \
            --glsl out/deko3d_shaders/glsl_opt \
            --generic --shipped-only --import-variants docker/ht-variants.txt --jobs "$JOBS" \
            --out out/deko3d_shaders.bin
        python3 tools/deko3d_cache_index.py out/deko3d_shaders.bin
        touch "$clip_stamp"
    fi

    # 5. Build Switch NRO (LTO + PGO by default, or everyday with LTO=0)
    NRO=out/hydro-thunder-nx.nro
    if [ "$PGO" = generate ]; then
        BUILD_DIR=app/out/docker-train
        NRO=out/hydro-thunder-train.nro
        EXTRA_CMAKE=(-DBANJO_SWITCH_LTO=ON -DBANJO_PGO=generate -DBANJO_PGO_DIR_IN_PLACE=/work/out/training-profile)
    elif [ "$LTO" = "0" ]; then
        BUILD_DIR=app/out/docker-switch
        EXTRA_CMAKE=(-DBANJO_SWITCH_LTO=OFF -DBANJO_PGO=)
    elif [ "$PGO" = use ]; then
        BUILD_DIR=app/out/docker-lto
        EXTRA_CMAKE=(-DBANJO_SWITCH_LTO=ON -DBANJO_PGO=use -DBANJO_PGO_DIR_IN_PLACE=/work/docker/profile)
    else
        echo "PGO must be generate or use" >&2
        exit 1
    fi

    cmake -S app -B "$BUILD_DIR" -G Ninja \
        -DREXSDK_DIR="$PWD/sdk" -DCMAKE_TOOLCHAIN_FILE=/work/tools/switch/cmake/switch-devkitA64.cmake -DREXGLUE_SWITCH_NVK=OFF \
        -DCMAKE_BUILD_TYPE=Release \
        -DBANJO_GLSLANG_VALIDATOR=/usr/bin/glslangValidator -DBANJO_DEKO3D_SPIRV_CROSS=/opt/ht-tools/spirv-cross \
        -DBANJO_DEKO3D_UAM=/opt/ht-tools/uam \
        -DRENUT_DXC=/opt/ht-tools/dxc/bin/dxc \
        "${EXTRA_CMAKE[@]}"
    cmake --build "$BUILD_DIR" -j"$JOBS"

    if [ "$BUILD_DIR" = app/out/docker-lto ]; then
        python3 tools/pgo_profile_check.py "$BUILD_DIR"
    fi
    python3 tools/fixed_ctx_check.py --objdump /opt/devkitpro/devkitA64/bin/aarch64-none-elf-objdump "$BUILD_DIR/renut"
    mkdir -p out
    cp "$BUILD_DIR/renut.nro" "$NRO"
    cp app/out/renut_switch/deko3d_glsl.bin out/deko3d_glsl.bin
    echo "Built $NRO, out/deko3d_glsl.bin, out/deko3d_shaders.bin and out/deko3d_shaders.bin.idx"
'
