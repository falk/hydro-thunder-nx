// Freestanding AArch64 Linux smoke test for qemu-aarch64 with the Switch
// compiler.
#include "cpu/hot/hydro_water.h"

namespace {
uint32_t seed = 5931;
float sample() {
  seed = 1664525u * seed + 1013904223u;
  return static_cast<int32_t>(seed) * 0x1p-30f;
}
float get(const uint8_t *src) {
  uint32_t bits;
  __builtin_memcpy(&bits, src, 4);
  return __builtin_bit_cast(float, __builtin_bswap32(bits));
}
void fill(uint8_t *dst, int n) {
  for (int i = 0; i < n; ++i) {
    auto bits = __builtin_bswap32(__builtin_bit_cast(uint32_t, sample()));
    __builtin_memcpy(dst + i * 4, &bits, 4);
  }
}
bool equal(float a, float b) {
  return __builtin_bit_cast(uint32_t, a) == __builtin_bit_cast(uint32_t, b);
}
int test() {
  using namespace hydro::water;
  for (int j = 0; j < 100000; ++j) {
    uint8_t a[32], b[32], p[32];
    fill(a, 8);
    fill(b, 8);
    fill(p, 8);
    float wr = sample(), wi = sample();
    auto pair = Butterfly(a, b, wr, wi);
    float r = __builtin_fmaf(wr, get(b), -(wi * get(b + 4)));
    float i = __builtin_fmaf(wr, get(b + 4), wi * get(b));
    auto lo = reinterpret_cast<const uint8_t *>(&pair.low);
    auto hi = reinterpret_cast<const uint8_t *>(&pair.high);
    if (!equal(get(lo), get(a) + r) || !equal(get(lo + 4), get(a + 4) + i) ||
        !equal(get(hi), get(a) - r) || !equal(get(hi + 4), get(a + 4) - i))
      return 1;
    auto slopes = Slopes(a, b, 127);
    auto scaled = Scale(a, wi, -1);
    constexpr float pi = 3.14159265f, tau = 2 * pi;
    double time = sample() * 315.012345;
    auto waves =
        Waves(a, b, time, Load(p), Load(p + 16), pi, tau, 1 / tau, 1, -1);
    for (int k = 0; k < 4; ++k) {
      auto x = get(a + 4 * k);
      if (slopes[2 * k] != uint8_t(int(__builtin_nearbyintf(
                               (get(a + 4 * k + 4) - x) * 127))) ||
          slopes[2 * k + 1] !=
              uint8_t(int(__builtin_nearbyintf((get(b + 4 * k) - x) * 127))))
        return 2;
      if (!equal(get(reinterpret_cast<const uint8_t *>(&scaled) + 4 * k),
                 wi * x * (k % 2 ? 1 : -1)))
        return 3;
      float phase = float(x * time) + pi;
      float mag = __builtin_fabsf(phase);
      float angle =
          -__builtin_fmaf(float(int(mag * (1 / tau))), tau, -mag) - pi;
      if (phase < 0)
        angle = -angle;
      float q = angle * angle, cube = q * angle;
      float v[] = {1, q, q * q, cube * cube};
      float dots[2];
      for (int c = 0; c < 2; ++c) {
        float z[4];
        for (int l = 0; l < 4; ++l)
          z[l] = (c ? v[l] * angle : v[l]) * get(p + 16 * c + 4 * l);
        dots[c] = (z[3] + z[2]) + (z[1] + z[0]);
      }
      auto src = get(b + 8 * k), imag = get(b + 8 * k + 4);
      auto dst = reinterpret_cast<const uint8_t *>(&waves) + 8 * k;
      if (!equal(get(dst), __builtin_fmaf(src, dots[0], -(imag * dots[1]))) ||
          !equal(get(dst + 4), __builtin_fmaf(src, dots[1], imag * dots[0])))
        return 4;
    }
  }
  return 0;
}
} // namespace

extern "C" void _start() {
  register long result asm("x0") = test();
  register long exit_nr asm("x8") = 93;
  asm volatile("svc 0" ::"r"(result), "r"(exit_nr) : "memory");
  __builtin_unreachable();
}
