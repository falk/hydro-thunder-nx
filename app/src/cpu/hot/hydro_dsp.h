#pragma once
#include <arm_neon.h>

namespace hydro::dsp {
int Mode();
void Record(unsigned loop, unsigned blocks, unsigned errors);

// Work in sample order. Guest VMX registers have reversed lanes, whereas
// guest PCM only needs a byte swap within each 32-bit sample.
inline float32x4_t Gain(const float* p) {
  auto x = vrev64q_f32(vld1q_f32(p));
  return vextq_f32(x, x, 2);
}

inline float32x4_t Load(const unsigned char* p) {
  return vreinterpretq_f32_u8(vrev32q_u8(vld1q_u8(p)));
}

struct Block {
  uint8x16_t pcm[6];
};

template<bool Mono>
inline Block Mix(const unsigned char* src, const unsigned char* dst,
                 float32x4_t a, float32x4_t b, float32x4_t c) {
  float32x4_t samples[6];
  if constexpr (Mono) {
    auto x = Load(src);
    samples[0] = vdupq_laneq_f32(x, 0);
    samples[1] = vzip1q_f32(x, x);
    samples[2] = vdupq_laneq_f32(x, 1);
    samples[3] = vdupq_laneq_f32(x, 2);
    samples[4] = vzip2q_f32(x, x);
    samples[5] = vdupq_laneq_f32(x, 3);
  } else {
#pragma GCC unroll 6
    for (int i = 0; i < 6; ++i) samples[i] = Load(src + 16 * i);
  }
  Block out;
  const float32x4_t gains[] = {a, b, c};
#pragma GCC unroll 6
  for (int i = 0; i < 6; ++i) {
    auto sum = vfmaq_f32(Load(dst + 16 * i), samples[i], gains[i % 3]);
    out.pcm[i] = vrev32q_u8(vreinterpretq_u8_f32(sum));
  }
  return out;
}

// Keep the guest path for overlapping buffers (including physical aliases)
// and for spans that could cross an address mapping boundary.
inline bool Separate(unsigned src, unsigned dst, unsigned count, bool mono) {
  if (count < 2 || count > 4096 || ((src | dst) & 15)) return false;
  src &= 0x1fffffff;
  dst &= 0x1fffffff;
  unsigned se = src + count * (mono ? 16 : 96);
  unsigned de = dst + count * 96;
  return se <= 0x20000000 && de <= 0x20000000 && (se <= dst || de <= src);
}
}  // namespace hydro::dsp
