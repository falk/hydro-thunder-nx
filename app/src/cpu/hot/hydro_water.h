#pragma once

// Included by the two localized water jobs. Guest floats are big endian.
// The caller retains the final scalar iteration for all scratch registers,
// condition flags, stack spills and the wrapped right neighbour.
#include <arm_neon.h>
#include <cstdint>
#include <cstring>

namespace hydro::water {
int Mode();
void Record(unsigned root, unsigned stage, unsigned checked, unsigned failed);

struct Guard {
  unsigned root, stage;
  int mode;
  unsigned checked = 0, failed = 0;
  ~Guard() {
    if (checked)
      Record(root, stage, checked, failed);
  }
  void Check(bool ok) {
    ++checked;
    failed += !ok;
  }
};

inline float32x4_t Load(const uint8_t *src) {
  return vreinterpretq_f32_u8(vrev32q_u8(vld1q_u8(src)));
}

inline uint8x16_t Bytes(float32x4_t x) {
  return vrev32q_u8(vreinterpretq_u8_f32(x));
}

inline float32x2_t Complex(const uint8_t *p) {
  return vreinterpret_f32_u8(vrev32_u8(vld1_u8(p)));
}

struct Pair {
  uint8x8_t low, high;
};

inline Pair Butterfly(const uint8_t *lo, const uint8_t *hi, float wr,
                      float wi) {
  auto a = Complex(lo);
  auto b = Complex(hi);
  auto product = vmul_n_f32(vrev64_f32(b), wi);
  product = vreinterpret_f32_u32(
      veor_u32(vreinterpret_u32_f32(product), uint32x2_t{0x80000000u, 0}));
  auto t = vfma_n_f32(product, b, wr);
  return {vrev32_u8(vreinterpret_u8_f32(vadd_f32(a, t))),
          vrev32_u8(vreinterpret_u8_f32(vsub_f32(a, t)))};
}

inline uint8x16_t Scale(const uint8_t *src, float scale, float sign) {
  auto h = vmulq_n_f32(Load(src), scale);
  return Bytes(vmulq_f32(h, float32x4_t{sign, -sign, sign, -sign}));
}

inline uint8x8_t Slopes(const uint8_t *row, const uint8_t *next, float scale) {
  auto h = Load(row);
  auto delta = [&](const uint8_t *neighbour) {
    auto x = vmulq_n_f32(vsubq_f32(Load(neighbour), h), scale);
    // fctiw rounds in the current FPCR mode then saturates to signed i32.
    return vmovn_s32(vcvtq_s32_f32(vrndiq_f32(x)));
  };
  auto x = delta(row + 4), y = delta(next);
  auto xy = vzip_s16(x, y);
  return vreinterpret_u8_s8(vmovn_s16(vcombine_s16(xy.val[0], xy.val[1])));
}

// Four independent VMX dots. Preserve the guest vector's reversed lane order
// and pairwise reduction, with a rounding point at every product.
inline float32x4_t Dot(float32x4_t c, float32x4_t a, float32x4_t b,
                       float32x4_t d, float32x4_t e) {
  auto hi = vaddq_f32(vmulq_laneq_f32(e, c, 3), vmulq_laneq_f32(d, c, 2));
  auto lo = vaddq_f32(vmulq_laneq_f32(b, c, 1), vmulq_laneq_f32(a, c, 0));
  return vaddq_f32(hi, lo);
}

struct Spectrum {
  uint8x16_t first, second;
};

inline Spectrum Waves(const uint8_t *freq, const uint8_t *src, double time,
                      float32x4_t even, float32x4_t odd, float pi, float tau,
                      float invTau, float positive, float negative) {
  auto w = Load(freq);
  // REX_FMULS_L uses the double time before rounding the phase to float.
  auto phase = vcombine_f32(
      vcvt_f32_f64(vmulq_n_f64(vcvt_f64_f32(vget_low_f32(w)), time)),
      vcvt_f32_f64(vmulq_n_f64(vcvt_high_f64_f32(w), time)));
  phase = vaddq_f32(phase, vdupq_n_f32(pi));
  auto mag = vabsq_f32(phase);
  auto turns = vrndq_f32(vmulq_n_f32(mag, invTau));
  auto angle = vsubq_f32(vnegq_f32(vfmaq_n_f32(vnegq_f32(mag), turns, tau)),
                         vdupq_n_f32(pi));
  auto sign = vbslq_f32(vcgeq_f32(phase, vdupq_n_f32(0)), vdupq_n_f32(positive),
                        vdupq_n_f32(negative));
  auto x = vbslq_f32(vcgeq_f32(sign, vdupq_n_f32(0)), angle, vnegq_f32(angle));
  auto x2 = vmulq_f32(x, x), x3 = vmulq_f32(x2, x);
  auto x4 = vmulq_f32(x2, x2), x6 = vmulq_f32(x3, x3);
  auto re = Dot(even, vdupq_n_f32(1), x2, x4, x6);
  auto im = Dot(odd, x, vmulq_f32(x2, x), vmulq_f32(x4, x), vmulq_f32(x6, x));
  auto a = Load(src), b = Load(src + 16);
  auto r = vuzp1q_f32(a, b), i = vuzp2q_f32(a, b);
  auto u = vfmaq_f32(vnegq_f32(vmulq_f32(i, im)), r, re);
  auto v = vfmaq_f32(vmulq_f32(i, re), r, im);
  return {Bytes(vzip1q_f32(u, v)), Bytes(vzip2q_f32(u, v))};
}
} // namespace hydro::water
