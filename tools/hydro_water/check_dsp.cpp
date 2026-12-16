// Freestanding ARM64 differential check for the six-channel mixer.
#include "cpu/hot/hydro_dsp.h"

namespace {
unsigned seed = 7193;
float sample() {
  seed = 1664525u * seed + 1013904223u;
  return static_cast<int>(seed) * 0x1p-30f;
}
unsigned be(float f) { return __builtin_bswap32(__builtin_bit_cast(unsigned, f)); }

template<bool Mono>
bool check() {
  using namespace hydro::dsp;
  float src[24], dst[24], gain[12];
  unsigned in[24], old[24];
  for (int pass = 0; pass < 4096; ++pass) {
    for (int i = 0; i < 24; ++i) {
      in[i] = be(src[i] = sample());
      old[i] = be(dst[i] = sample());
    }
    for (auto& g : gain) g = sample();
    auto out = Mix<Mono>(reinterpret_cast<unsigned char*>(in), reinterpret_cast<unsigned char*>(old),
                         Gain(gain), Gain(gain + 4), Gain(gain + 8));
    for (int i = 0; i < 24; ++i) {
      float expected = __builtin_fmaf(src[Mono ? i / 6 : i], gain[(i % 12) ^ 3], dst[i]);
      unsigned actual;
      __builtin_memcpy(&actual, reinterpret_cast<unsigned char*>(&out) + 4 * i, 4);
      if (actual != be(expected)) return false;
    }
  }
  return true;
}

int test() {
  using hydro::dsp::Separate;
  if (!Separate(0x1000, 0x2000, 64, true) || Separate(0x1000, 0x2000, 64, false) ||
      Separate(0x1000, 0xa0001000, 2, true) || Separate(0xffffffc0, 0x1000, 2, false) ||
      Separate(0x1004, 0x2000, 2, true) || Separate(0x1000, 0x2000, 1, true)) return 1;
  if (!check<true>()) return 2;
  if (!check<false>()) return 3;
  return 0;
}
}  // namespace

extern "C" void _start() {
  register long result asm("x0") = test();
  register long exit_nr asm("x8") = 93;
  asm volatile("svc 0" :: "r"(result), "r"(exit_nr) : "memory");
  __builtin_unreachable();
}
