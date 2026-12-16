"""Build a separate Lite guard with per-member coverage for the four Lake Powell copies.

Requires a configured guard build. All instrumentation stays in out/member-guard.
"""
from pathlib import Path
import re
import subprocess

import probe

BUILD = Path('app/out/switch-guard').resolve()
OUT = Path('out/member-guard').resolve()
TARGETS = {'823736D8':'823723C0', '82370A98':'8236FB40',
           '823AF2A0':'823B9C58', '8212EEF0':'8212F1C8'}

# The worker always calls outside its closure before the member. Compare
# the two logged forms at that boundary, rolling back both before continuing.
# On a further external call only the stores preceding it can be checked.
SHADOW = r'''
using MemberForm = void (*)(PPCContext&, uint8_t*, Logged&);
static std::atomic<unsigned> ht_shadow_counts[4][4]{};
void HtShadow(unsigned id, PPCContext& in, uint8_t* base, MemberForm copy, MemberForm original,
              const RegSkip& skip) {
  ScratchFrame frame(Thread());
  auto& log = frame.scratch.log;
  const auto hw = in.fpscr.getcsr();
  const auto seen = ht_member_seen;
  PPCContext a = in, b = in;
  static thread_local Written left, right;
  bool overflow = false;
  auto run = [&](MemberForm form, PPCContext& state, Written& out) {
    log.Reset(base);
    Logged s{log};
    form(state, base, s);
    const bool stop = log.stopped;
    overflow |= log.overflow;
    if (!overflow) CaptureWritten(log, base, out);
    log.RollBack();
    in.fpscr.setcsr(hw);
    return stop;
  };
  const bool x = run(copy, a, left);
  const bool y = run(original, b, right);
  ht_member_seen = seen;
  std::string diff;
  unsigned result;
  if (overflow) result = 3;
  else if (x != y || !PrefixEqual(base, left, right, diff)) result = 2;
  else if (x) result = 1;
  else {
    diff = CompareRegisters(a, b, skip);
    result = diff.empty() ? 0 : 2;
  }
  unsigned n = ht_shadow_counts[id][result].fetch_add(1, std::memory_order_relaxed);
  if (result == 2 && n < 3) REXLOG_WARN("[member] shadow {} mismatch {}", id, diff);
  TrimWritten(left);
  TrimWritten(right);
}
'''


def shadow(header, member, number):
    decl = '''namespace banjo::hot {
using MemberForm = void (*)(PPCContext&, uint8_t*, Logged&);
void HtShadow(unsigned, PPCContext&, uint8_t*, MemberForm, MemberForm, const RegSkip&);
}
'''
    call, = re.findall(r'\{ f_sub_'+member+r'\(ctx, base, s, (.*?)\); if \(s.Stopped', header)
    regs = re.findall(r'\bl_([rf]\d+)\b', call)
    inputs = ' '.join(f'input.{r} = l_{r};' for r in regs)
    temps = ' '.join(f'auto l_{r} = state.{r};' for r in regs)
    outputs = ' '.join(f'state.{r} = l_{r};' for r in regs)
    mask, = re.findall(r'RegSkip kSkip = (.*?);', header)
    needle = '{ f_sub_'+member+'(ctx, base, s, '
    check = f'''if constexpr (std::is_same_v<S, ::banjo::hot::Fast>) {{
      static thread_local unsigned trials = 0;
      if (trials++ < 4000 || !(trials & 63)) {{
        PPCContext input = ctx;
        {inputs}
        constexpr ::banjo::hot::RegSkip skip = {mask};
        ::banjo::hot::HtShadow({number}, input, base,
          [](PPCContext& state, uint8_t* base, ::banjo::hot::Logged& logged) {{
            REX_CARD_RUN_DECL
            {temps}
            f_sub_{member}(state, base, logged, {call});
            {outputs}
          }}, o_sub_{member}, skip);
      }}
    }}
    '''
    return decl + probe.replace(header, needle, check + needle)


def coverage(root, member, number):
    header = (probe.HOT / f'n_{root}.h').read_text()
    namespace = 'namespace banjo::hot::n_' + root + ' {'
    header = probe.replace(header, namespace, 'extern thread_local unsigned ht_member_seen;\n' + namespace)
    header, count = re.subn(r'(void f_sub_'+member+r'\(.*?\) \{\n)',
                            r'\1\tif constexpr (std::is_same_v<S, ::banjo::hot::Logged>) '
                            + f'::ht_member_seen |= {1 << number}u;\n', header)
    if count != 1:
        raise ValueError(f'{root} did not localize {member} exactly once')
    return shadow(header, member, number) if number >= 2 else header


def checker(text):
    # Checking every unrelated root delays boot beyond the scripted Start press.
    needle = '  const bool direct = !forms || !guard_asked;'
    roots = ' || '.join(f'std::string(h.name) == "sub_{root}"' for root in TARGETS)
    text = probe.replace(text, needle, f'  const bool direct = !forms || !guard_asked || !({roots});')
    text = probe.replace(text, '#include "banjo_hot_guest.h"', '#include "cpu/banjo_hot_guest.h"')
    text = probe.replace(text, '#include <atomic>', '''#include <atomic>
thread_local unsigned ht_member_seen = 0;
static std::atomic<unsigned> ht_member_counts[4][5]{};
''')
    text = probe.replace(text, '    const Outcome outcome = Attempt(h, ctx, base, t, diff);', '''
    const unsigned outer = ht_member_seen;
    ht_member_seen = 0;
    const Outcome outcome = Attempt(h, ctx, base, t, diff);
    if (ht_member_seen && outcome == Outcome::kDifferent) {
      static std::atomic<unsigned> samples{};
      if (samples.fetch_add(1, std::memory_order_relaxed) < 8)
        REXLOG_WARN("[member] {} attempt {} differs before retries: {}", h.name, attempt, diff);
    }
    if (ht_member_seen) {
      for (unsigned i = 0; i < 4; ++i)
        if (ht_member_seen & (1u << i))
          ht_member_counts[i][static_cast<unsigned>(outcome)].fetch_add(1, std::memory_order_relaxed);
    }
    ht_member_seen = outer;''')
    text = probe.replace(text, 'Hook::Hook(const char* name_', SHADOW + '\nHook::Hook(const char* name_')
    needle = '  if (now - last < 10000 || !g_last_report_ms.compare_exchange_strong(last, now, std::memory_order_relaxed)) return;'
    lines = [needle]
    for i, (root, member) in enumerate(TARGETS.items()):
        counters = ', '.join(f'ht_member_counts[{i}][{j}].load()' for j in range(5))
        lines.append('  REXLOG_INFO("[member] '+root+' -> '+member+
                     ' equal={} different={} incomplete={} path={} prefix={}", '+counters+');')
        if i >= 2:
            counters = ', '.join(f'ht_shadow_counts[{i}][{j}].load()' for j in range(4))
            lines.append('  REXLOG_INFO("[member] shadow '+member+
                         ' equal={} prefix_only={} different={} overflow={}", '+counters+');')
    return probe.replace(text, needle, '\n'.join(lines))


def prepare():
    OUT.mkdir(parents=True, exist_ok=True)
    probe.OUT = OUT
    ninja = (BUILD/'build.ninja').read_text()
    sources = {'banjo_hot_guest.cpp': checker}
    shards = {}
    for i, (root, member) in enumerate(TARGETS.items()):
        inc, = [p for p in probe.HOT.glob('banjo_hot_bulk_*.inc') if f'n_{root}.h' in p.read_text()]
        shards.setdefault(inc, {})[root] = coverage(root, member, i)
    for inc, subset in shards.items():
        name = 'banjo_hot_shard_' + inc.stem.split('_')[-1] + '.cpp'
        sources[name] = lambda text, i=inc, h=subset: probe.shard(text, i, h)
    for name, edit in sources.items():
        src = Path('app/src/cpu', name).resolve()
        dest = OUT / ('verify_' + name)
        dest.write_text(edit(src.read_text()))
        if str(src) not in ninja:
            raise ValueError(src)
        ninja = ninja.replace(str(src), str(dest)).replace('/'+name+'.obj', '/'+dest.name+'.obj')
    start = ninja.index('build renut: ')
    end = ninja.index('\n\n', start)
    link = ninja[start:end].replace('build renut:', f'build {OUT}/guard.elf:')
    link = link.replace('TARGET_FILE = renut', f'TARGET_FILE = {OUT}/guard.elf')
    link = link.replace(f'{BUILD}/renut.map', f'{OUT}/guard.map')
    post = (f'  POST_BUILD = /opt/devkitpro/devkitA64/bin/aarch64-none-elf-strip --strip-all '
            f'-o {OUT}/guard.stripped.elf {OUT}/guard.elf && /opt/devkitpro/tools/bin/elf2nro '
            f'{OUT}/guard.stripped.elf {OUT}/guard.nro --nacp={BUILD}/renut.nacp '
            f'--icon={Path("tools/switch/icon/katamari_icon.jpg").resolve()}')
    link = re.sub(r'  POST_BUILD = .*', post, link)
    (OUT/'guard.ninja').write_text(ninja[:start]+link+ninja[end:])


if __name__ == '__main__':
    prepare()
    subprocess.run(['ninja','-C',BUILD,'-f',OUT/'guard.ninja',OUT/'guard.elf','-j','5'],check=True)
