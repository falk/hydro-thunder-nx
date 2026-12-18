# The hydro-thunder-nx build environment: devkitA64 with libnx, deko3d and switch-ffmpeg,
# plus host build tools (clang, cmake, ninja, python3, DXC, SPIRV-Cross, uam).
# Holds no game code: the game's default.xex is mounted at run time by docker/build.sh.
FROM devkitpro/devkita64:latest

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      clang g++ cmake ninja-build git bison flex python3 python3-numpy \
      python3-xxhash python3-zstandard \
      ca-certificates curl zstd libzstd-dev pkg-config \
 && rm -rf /var/lib/apt/lists/*

RUN dkp-pacman -Syu --noconfirm --needed \
      deko3d switch-ffmpeg switch-libzstd switch-libexpat switch-libdrm_nouveau switch-cmake \
 && dkp-pacman -Scc --noconfirm

# Official Linux DirectXShaderCompiler (DXC) for host HLSL shaders
ARG DXC_URL=https://github.com/microsoft/DirectXShaderCompiler/releases/download/v1.8.2502/linux_dxc_2025_02_20.x86_64.tar.gz
RUN mkdir -p /opt/ht-tools/dxc \
 && curl -fsSL "$DXC_URL" | tar -xz -C /opt/ht-tools/dxc \
 && test -x /opt/ht-tools/dxc/bin/dxc

# SPIRV-Cross for deko3d host shaders and shader package
RUN git clone --depth 1 https://github.com/KhronosGroup/SPIRV-Cross.git /tmp/spirv-cross \
 && cmake -S /tmp/spirv-cross -B /tmp/spirv-cross-build -G Ninja -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
      -DSPIRV_CROSS_ENABLE_TESTS=OFF -DSPIRV_CROSS_SHARED=OFF -DSPIRV_CROSS_ENABLE_C_API=OFF \
 && ninja -C /tmp/spirv-cross-build spirv-cross \
 && cp /tmp/spirv-cross-build/spirv-cross /opt/ht-tools/spirv-cross \
 && rm -rf /tmp/spirv-cross /tmp/spirv-cross-build

# ReXGlue needs Clang >=18 and C++23, including std::expected.
RUN apt-get update \
 && apt-get install -y --no-install-recommends clang-19 libc++-19-dev libc++abi-19-dev \
 && rm -rf /var/lib/apt/lists/*

# Host uam must match the runtime compiler in this checkout.
COPY app/thirdparty/uam /tmp/uam
RUN cmake -S /tmp/uam -B /tmp/uam-build -G Ninja -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
 && ninja -C /tmp/uam-build -j8 uam_tool \
 && cp /tmp/uam-build/uam /opt/ht-tools/uam \
 && rm -rf /tmp/uam /tmp/uam-build

# Native ReXGlue configuration checks the Linux UI dependencies even for codegen.
RUN apt-get update \
 && apt-get install -y --no-install-recommends glslang-tools libx11-xcb-dev libwayland-dev libxtst-dev libxrandr-dev libxcursor-dev libxi-dev libxkbcommon-dev libxss-dev libxext-dev libxfixes-dev libxrender-dev libdecor-0-dev libegl-dev wayland-protocols \
 && rm -rf /var/lib/apt/lists/*

ENV HOME=/tmp
ENV DEVKITPRO=/opt/devkitpro
ENV PATH="/opt/devkitpro/devkitA64/bin:/opt/devkitpro/tools/bin:${PATH}"
ENV LD_LIBRARY_PATH=/opt/ht-tools/dxc/lib
WORKDIR /work
