namespace {
std::atomic<uint64_t> origin{0};
uint32_t us15(uint64_t t) {
  auto o = origin.load(std::memory_order_relaxed);
  if (!o || t < o)
    return 0;
  return (t - o) * 1000000 / armGetSystemTickFreq();
}
struct A15 {
  uint32_t us, duration, depth, miss, clip, rc, empty, played;
  char pcm[4096];
};
struct F15 {
  uint32_t us;
  float ms, cpu, render, gpu;
};
struct C15 {
  uint32_t us, slot, pc, cpu;
};
A15 ab[5200];
F15 fb[6900];
C15 cb[410000];
std::atomic<unsigned> na{0}, nf{0};
unsigned nc = 0;
char names15[96][48] = {};
} // namespace
extern "C" void R15Audio(uint64_t t, int q, int m, int c, int rc, int empty,
                         const void *samples, uint64_t played) {
  auto us = us15(t);
  auto i = na.load(std::memory_order_relaxed);
  if (us < 40000000 || us >= 146000000 || i >= 5200)
    return;
  auto &a = ab[i];
  a.us = us;
  a.duration = us15(armGetSystemTick()) - us;
  a.depth = q;
  a.miss = m;
  a.clip = c;
  a.rc = rc;
  a.empty = empty;
  a.played = played;
  memcpy(a.pcm, samples, 4096);
  na.store(i + 1);
}
extern "C" void R15Frame(uint64_t t, float ms, float cpu, float render,
                         float gpu) {
  auto us = us15(t);
  auto i = nf.load(std::memory_order_relaxed);
  if (us < 40000000 || us >= 146000000 || i >= 6900)
    return;
  fb[i] = {us, ms, cpu, render, gpu};
  nf.store(i + 1);
}

struct WaterEvent {
  uint32_t root, stage, start, end, cpu;
};
static WaterEvent waterEvents[524288];
static std::atomic<unsigned> waterCount{0};
extern "C" uint64_t WaterStamp(uint64_t *ticks) {
  u64 t = 0;
  svcGetInfo(&t, InfoType_ThreadTickCount, threadGetCurHandle(), UINT64_MAX);
  *ticks = t;
  return armGetSystemTick();
}
extern "C" void WaterRecord(unsigned root, unsigned stage, uint64_t start,
                            uint64_t ticks) {
  auto end = armGetSystemTick();
  auto us = us15(start);
  if (us < 40000000 || us15(end) >= 146000000)
    return;
  uint64_t stop;
  WaterStamp(&stop);
  auto i = waterCount.fetch_add(1, std::memory_order_relaxed);
  if (i < 524288)
    waterEvents[i] = {
        root, stage, us, us15(end),
        uint32_t((stop - ticks) * 1000000 / armGetSystemTickFreq())};
}

extern "C" void WaterAudio(unsigned stage, const void *ptr, unsigned depth) {
  auto now = us15(armGetSystemTick());
  if (now < 40000000 || now >= 146000000)
    return;
  auto i = waterCount.fetch_add(1, std::memory_order_relaxed);
  if (i < 524288)
    waterEvents[i] = {0, stage, now, uint32_t(uintptr_t(ptr)), depth};
}
static void save15() {
  u64 mask = 0;
  svcGetInfo(&mask, InfoType_CoreMask, CUR_PROCESS_HANDLE, 0);
  unsigned header[] = {unsigned(mask), na.load(), nf.load(), nc};
  auto f = fopen("sdmc:/switch/hydro-thunder-nx/cache/race15_1215.raw", "wb");
  if (!f)
    return;
  fwrite(header, sizeof(header), 1, f);
  fwrite(names15, sizeof(names15), 1, f);
  fwrite(fb, sizeof(F15), header[2], f);
  fwrite(cb, sizeof(C15), nc, f);
  fwrite(ab, sizeof(A15), header[1], f);
  fwrite(waterEvents, sizeof(WaterEvent), std::min(waterCount.load(), 524288u),
         f);
  fclose(f);
}

// FMOD cursor, block, mix and lock observations share the audio event clock.
extern "C" void WaterMixer(unsigned stage, unsigned first, unsigned second) {
  auto now = us15(armGetSystemTick());
  if (now < 40000000 || now >= 146000000)
    return;
  auto i = waterCount.fetch_add(1, std::memory_order_relaxed);
  if (i < 524288)
    waterEvents[i] = {0, stage, now, first, second};
}
