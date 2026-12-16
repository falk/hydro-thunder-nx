"""Specialize the two inlined six-channel mixer loops in the final hot copy."""
import hashlib
from pathlib import Path
import warnings

ENABLE = '#if defined(__SWITCH__) && defined(__aarch64__) && defined(REX_VMX_FUSED_MADD)\n'
INCLUDE = '#include "cpu/hot/hydro_dsp.h"\n'


def specialize_dsp(gen):
    path = Path(gen) / 'hot/n_823A6B80.h'
    if not path.exists():
        return
    text = path.read_text()
    if INCLUDE in text:
        return
    # Cover the register setup and live-out code too, including the VMX gains.
    # Ignore profiling sample counts and source paths in the banner.
    fingerprint = hashlib.sha256(text[text.find('#pragma once'):].encode()).hexdigest()
    if fingerprint != '08160d91155dc7fe2441400fbceb5f5d8460d12f9291b575132778f13a10223b':
        warnings.warn('823A6B80 changed, leaving original DSP loops intact')
        return
    for loop, mono, gains, step in [('823D2EBC', 'true', (9, 8, 7), 16),
                                    ('823D3084', 'false', (0, 13, 12), 96)]:
        start = text.index(f'loc_{loop}:\n')
        end = text.index(f'\tif (ctr.u32 != 0) goto loc_{loop};', start)
        original = text[text.index('\n', start)+1:end]
        update = '' if step == 16 else 'r31.u64 = r29.u64 + l_r11.u64;'
        # The last original iteration reconstructs all live guest temporaries.
        # In compare mode only the original stores reach guest memory.
        prefix = ENABLE + f"""
  if constexpr (std::is_same_v<S,::banjo::hot::Fast>) {{
    using namespace ::hydro::dsp;
    if (Separate(l_r10.u32, l_r11.u32, ctr.u32, {mono})) {{
      const int mode = ::hydro::dsp::Mode();
      if (mode) {{
        ctx.fpscr.enableFlushMode();
        const auto a = Gain(l_v{gains[0]}.f32);
        const auto b = Gain(l_v{gains[1]}.f32);
        const auto c = Gain(l_v{gains[2]}.f32);
        const unsigned blocks = ctr.u32 - 1;
        unsigned errors = 0;
        while (ctr.u32 > 1) {{
          const auto dst = l_r11.u32;
          auto out = Mix<{mono}>(REX_RAW_ADDR(l_r10.u32), REX_RAW_ADDR(dst), a, b, c);
          if (mode == 2) {{
{original}
            errors += __builtin_memcmp(REX_RAW_ADDR(dst), out.pcm, 96) != 0;
          }} else {{
#pragma GCC unroll 6
            for (unsigned i = 0; i < 6; ++i) {{
              const auto addr = dst + i * 16;
              REX_CARD(addr);
              vst1q_u8(REX_RAW_ADDR(addr), out.pcm[i]);
            }}
            l_r10.u64 += {step};
            l_r11.u64 += 96;
            {update}
            --ctr.u64;
          }}
        }}
        if (mode == 2) ::hydro::dsp::Record(0x{loop}, blocks, errors);
      }}
    }}
  }}
#endif
"""
        text = text[:start] + prefix + text[start:]
    path.write_text(ENABLE + INCLUDE + '#endif\n' + text)
