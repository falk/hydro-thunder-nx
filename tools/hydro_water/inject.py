"""Specialize four inner loops only when their generated scalar bodies still match."""
import hashlib
from pathlib import Path
import re
import warnings

# Each prefix leaves at least one original iteration to restore guest scratch
# state. In shadow mode, the same native calculation predicts the output, then
# the unmodified scalar body performs all stores and advances the registers.
FFT = """
    while (r28.u32 && r28.u32 <= r23.u32 - ll_r8.u32) {
      auto lo = ll_r11.u32, hi = ll_r10.u32;
      auto stride = ll_r9.u64;
      auto out = Butterfly(REX_RAW_ADDR(lo), REX_RAW_ADDR(hi), ll_f11.f64, ll_f12.f64);
      if (guard.mode == 2) {
        @scalar@
        guard.Check(ll_r11.u32 == u32(lo + stride) && ll_r10.u32 == u32(hi + stride) &&
                    !memcmp(REX_RAW_ADDR(lo), &out.low, 8) &&
                    !memcmp(REX_RAW_ADDR(hi), &out.high, 8));
      } else {
        vst1_u8(REX_RAW_ADDR(hi), out.high);
        REX_CARD(hi);
        vst1_u8(REX_RAW_ADDR(lo), out.low);
        REX_CARD(lo);
        ll_r8.u64 += r28.u64;
        ll_r10.u64 += stride;
        ll_r11.u64 += stride;
      }
    }
"""

SCALE = """
    while (ctr.u32 > 4) {
      auto dst = ll_r8.u32 + 4, src = ll_r11.u32 + 4;
      auto out = Scale(REX_RAW_ADDR(src), REX_LOAD_D_F32(r31.u32, 48), ll_f0.f64);
      if (guard.mode == 2) {
        @scalar@
        guard.Check(ll_r8.u32 == dst + 12 && ll_r11.u32 == src + 12 &&
                    !memcmp(REX_RAW_ADDR(dst), &out, 16));
      } else {
        vst1q_u8(REX_RAW_ADDR(dst), out);
        REX_CARD(dst);
        REX_CARD(dst + 12);
        ll_r11.u32 += 16;
        ll_r8.u32 += 16;
        ctr.u64 -= 4;
      }
    }
"""

SLOPES = """
    while (ctr.u32 > 4) {
      auto src = REX_LOAD_D_U32(r31.u32, 84);
      auto index = ll_r11.u32;
      auto row = src + 4 * (ll_r10.u32 + index);
      auto next = src + 4 * (ll_r7.u32 + index);
      auto dst = ll_r8.u32 + 1;
      auto out = Slopes(REX_RAW_ADDR(row), REX_RAW_ADDR(next), ll_f0.f64);
      if (guard.mode == 2) {
        @scalar@
        guard.Check(ll_r8.u32 == dst + 7 && ll_r11.u32 == index + 4 &&
                    !memcmp(REX_RAW_ADDR(dst), &out, 8));
      } else {
        vst1_u8(REX_RAW_ADDR(dst), out);
        REX_CARD(dst);
        REX_CARD(dst + 7);
        ll_r11.u64 += 4;
        ll_r8.u32 += 8;
        ctr.u64 -= 4;
      }
    }
"""

GRID = """
    auto length = int32_t(REX_LOAD_D_U32(l_r4.u32, 0)) / 2;
    auto time = REX_LOAD_D_F64(l_r7.u32, 0);
    auto even = Load(REX_RAW_ADDR(r29.u32 & ~15u));
    auto odd = Load(REX_RAW_ADDR(r30.u32 & ~15u));
    auto positive = REX_LOAD_D_F32(l_r8.u32, 256);
    auto negative = REX_LOAD_D_F32(l_r8.u32, 260);
    while (length - l_r10.s32 > 4) {
      auto freq = l_r5.u32 + 4, src = l_r11.u32 + 4, dst = l_r9.u32 + 4;
      auto out = Waves(REX_RAW_ADDR(freq), REX_RAW_ADDR(src), time, even, odd,
                       l_f0.f64, l_f8.f64, l_f9.f64, positive, negative);
      if (guard.mode == 2) {
        @scalar@
        guard.Check(l_r5.u32 == freq + 12 && l_r11.u32 == src + 28 && l_r9.u32 == dst + 28 &&
                    !memcmp(REX_RAW_ADDR(dst), &out, 32));
      } else {
        vst1q_u8(REX_RAW_ADDR(dst), out.first);
        vst1q_u8(REX_RAW_ADDR(dst + 16), out.second);
        REX_CARD(dst);
        REX_CARD(dst + 28);
        l_r5.u32 += 16;
        l_r11.u32 += 32;
        l_r9.u32 += 32;
        l_r10.s64 += 4;
      }
    }
"""

LOOPS = {
    '821D3E34': ('821D3C30', 'fac3331aff28d407', FFT, 1),
    '8218A85C': ('8218A7B8', 'e594cde6eb973dfa', GRID, 4),
    '821D327C': ('821D31B0', '1d271df7b2d86762', SCALE, 4),
    '821D32D4': ('821D31B0', '279b9e5614fa9e9c', SLOPES, 4),
}

ENABLED = ('#if defined(__SWITCH__) && defined(__aarch64__) && defined(REX_FPCR_ONE_MODE) '
           '&& !defined(REX_SSASR_SINGLE_LOOSE) && !defined(REX_SINGLE_FLOATS_OFF)\n')


def specialize(header, root):
    for addr, (stage, digest, prefix, width) in LOOPS.items():
        if stage != '821D3C30' and (root == '8218A6C0') != (stage == '8218A7B8'):
            continue
        label = 'loc_' + addr
        match = re.search(rf'{label}:\n\ts.Hit\(\d+\);\n(.*?)goto {label};', header, re.S)
        if not match or hashlib.sha256(match[1].encode()).hexdigest()[:16] != digest:
            warnings.warn(f'Water NEON skipped for {root}/{addr}, scalar loop changed')
            continue
        scalar = match[1].rsplit('\n',1)[0]
        if width > 1:
            scalar = 'for (int lane = 0; lane < 4; ++lane) {\n' + scalar + '\n        }'
        prefix = prefix.replace('@scalar@', scalar)
        fn = re.search(rf'void f_sub_{stage}\([^\n]*\) {{\n', header)
        assert fn and fn.end() < match.start()
        declaration = (ENABLED + f'  ::hydro::water::Guard water{addr}{{0x{root},0x{addr},'
                       'std::is_same_v<S,::banjo::hot::Fast> ? ::hydro::water::Mode() : 0};\n#endif\n')
        branch = (ENABLED + '  if constexpr (std::is_same_v<S,::banjo::hot::Fast>) {\n'
                  f'    using namespace ::hydro::water;\n    auto& guard = water{addr};\n'
                  '    if (guard.mode) {' + prefix + '    }\n  }\n#endif\n')
        header = (header[:fn.end()] + declaration + header[fn.end():match.start()]
                  + branch + header[match.start():])
    return ENABLED + '#include "cpu/hot/hydro_water.h"\n#endif\n' + header


def specialize_copies(gen):
    for root in ('8218A6C0', '821D31B0'):
        path = Path(gen) / 'hot' / f'n_{root}.h'
        if not path.exists():
            continue
        header = path.read_text()
        if '::hydro::water::Guard' in header:
            continue
        path.write_text(specialize(header, root))
