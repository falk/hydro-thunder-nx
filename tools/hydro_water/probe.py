"""Build a diagnostic NRO from a configured switch-lto tree without editing generated headers."""
from pathlib import Path
import re
from mixer import MARKERS, instrument
import subprocess

HERE = Path(__file__).resolve().parent
BUILD = Path('app/out/switch-lto').resolve()
OUT = Path('out/water-probe').resolve()
HOT = Path('app/generated/hot').resolve()


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Expected exactly one occurrence of {old!r}')
    return text.replace(old, new)


def audio(text):
    text = replace(text, '#include <switch.h>', '''#include <switch.h>
extern "C" void R15Audio(uint64_t,int,int,int,int,int,const void*,uint64_t);
extern "C" void WaterAudio(unsigned,const void*,unsigned);
static uint64_t played15=0;
static unsigned empty15=0;''')
    for line, addition in [
        ('frames_queued_.push(output_frame);', 'WaterAudio(1,output_frame,frames_queued_.size());'),
        ('frame = frames_queued_.front();', 'WaterAudio(2,frame,frames_queued_.size());'),
        ('last_played = played;', 'played15 = played;'),
    ]:
        text = replace(text, line, line + '\n  ' + addition)
    text = replace(text, 'uint32_t frames_mixed = 0;',
                   'auto astart=armGetSystemTick(); int depth=-1; uint32_t frames_mixed = 0;')
    text = replace(text, 'if (driver->MixFrameInto',
                   'if (!frame) depth=driver->QueuedFrames();\n        if (driver->MixFrameInto')
    text = replace(text, 'RexSwitchPerfAdd(24, frames_mixed);',
                   'R15Audio(astart,depth,frames_missing,saturated,rc,empty15,samples,played15);\n'
                   '  RexSwitchPerfAdd(24, frames_mixed);')
    return replace(text, 'if (released_in_wake >= kBufferCount) RexSwitchPerfAdd(58, 1);',
                   'if (released_in_wake >= kBufferCount) {++empty15; RexSwitchPerfAdd(58, 1);}')


def frames(text):
    text = '#include <stdint.h>\nextern "C" void R15Frame(uint64_t,float,float,float,float);\n' + text
    line = 's.pacing_ring[s.pacing_head] = fs;'
    return replace(text, line, 'R15Frame(now_tick,fs.frame_ms,fs.cpu_active_ms,fs.render_ms,fs.gpu_ms);\n      ' + line)


def cpu(text):
    text = text.replace("30'000'000'000ull", "148'000'000'000ull", 1)
    text = replace(text, 'extern "C" char _start;', f'extern "C" char _start;\n#include "{HERE}/trace.inc"')
    for line, addition in [
        ('uint64_t reportStart = armGetSystemTick();', 'origin.store(reportStart);'),
        ('thread.sampleTicks = ticks;', ''),
        ('AddSample(slot, context.pc.x);', '''
                        auto us=us15(armGetSystemTick());
                        if(us>=40000000 && us<146000000 && nc<410000){
                          if(!names15[slot][0])snprintf(names15[slot],48,"%s",thread.name);
                          cb[nc++]={us,slot,InModule(context.pc.x)?uint32_t(context.pc.x-g_moduleBase):0,
                                    uint32_t(delta15*1000000/armGetSystemTickFreq())};
                        }'''),
    ]:
        before = 'auto delta15=ticks-thread.sampleTicks; ' if 'sampleTicks' in line else ''
        text = replace(text, line, before + line + addition)
    return replace(text, '                std::string report;', '                save15();\n                std::string report;')


def water_header(root, stages):
    header = (HOT / f'n_{root}.h').read_text()
    if '::hydro::water::Guard' not in header or 'WaterScope' in header:
        raise ValueError('Regenerate localized headers before profiling')
    for stage in [root, *stages, '821D3EF8', '821D3C30']:
        header, n = re.subn(r'(void f_sub_'+stage+r'\(.*?\) \{\n)',
                            r'\1\tWaterScope waterScope{0x'+root+',0x'+stage+'};\n', header)
        if n != 1:
            raise ValueError(stage)
    namespace = 'namespace banjo::hot::n_'+root+' {'
    header = replace(header, namespace, '''extern "C" uint64_t WaterStamp(uint64_t*);
extern "C" void WaterRecord(unsigned,unsigned,uint64_t,uint64_t);
''' + namespace + '''
struct WaterScope {
  unsigned root,stage;
  uint64_t ticks=0, start=WaterStamp(&ticks);
  ~WaterScope(){WaterRecord(root,stage,start,ticks);}
};''')
    return header


def shard(text, inc, headers):
    contents = inc.read_text().replace('#include "n_', f'#include "{HOT}/n_')
    for root, header in headers.items():
        (OUT / f'n_{root}.h').write_text(header)
        contents = replace(contents, f'{HOT}/n_{root}.h', f'{OUT}/n_{root}.h')
    (OUT / inc.name).write_text(contents)
    return replace(text, f'"hot/{inc.name}"', f'"{OUT}/{inc.name}"')


def prepare():
    OUT.mkdir(parents=True,exist_ok=True)
    ninja = (BUILD/'build.ninja').read_text()
    sources = {
        Path('sdk/src/audio/switch/switch_audio_system.cpp'): audio,
        Path('app/src/renut_engine/perf/frame_stats.cpp'): frames,
        Path('app/src/profiler/cpu_profiler_switch.cpp'): cpu,
    }
    headers = {
        '8218A6C0': water_header('8218A6C0', ['8218A7B8','8218A960']),
        '821D31B0': water_header('821D31B0', ['821D36F0','821D3850']),
    }
    for root in MARKERS:
        headers[root] = instrument(root,(HOT/f'n_{root}.h').read_text())
    shards = {}
    for root, header in headers.items():
        inc, = [p for p in HOT.glob('banjo_hot_bulk_*.inc') if f'n_{root}.h' in p.read_text()]
        shards.setdefault(inc,{})[root] = header
    for inc, subset in shards.items():
        index = inc.stem.split('_')[-1]
        sources[Path(f'app/src/cpu/banjo_hot_shard_{index}.cpp')] = (
            lambda text, i=inc, h=subset: shard(text,i,h))
    for src, edit in sources.items():
        dest = OUT / ('water_' + src.name)
        dest.write_text(edit(src.read_text()))
        if str(src.resolve()) not in ninja:
            raise ValueError(src)
        ninja = ninja.replace(str(src.resolve()),str(dest)).replace('/'+src.name+'.obj','/'+dest.name+'.obj')
    ninja = ninja.replace('rexglue-sdk/out/librexruntime.a','rexglue-sdk/out/librexruntime_waterprobe.a')
    start = ninja.index('build renut: ')
    end = ninja.index('\n\n',start)
    link = ninja[start:end].replace('build renut:',f'build {OUT}/probe.elf:')
    link = link.replace('TARGET_FILE = renut',f'TARGET_FILE = {OUT}/probe.elf')
    link = link.replace('-flto=4 ', '-flto=12 ').replace(f'{BUILD}/renut.map',f'{OUT}/probe.map')
    post = (f'  POST_BUILD = /opt/devkitpro/devkitA64/bin/aarch64-none-elf-strip --strip-all '
            f'-o {OUT}/probe.stripped.elf {OUT}/probe.elf && /opt/devkitpro/tools/bin/elf2nro '
            f'{OUT}/probe.stripped.elf {OUT}/probe.nro --nacp={BUILD}/renut.nacp '
            f'--icon={Path("tools/switch/icon/katamari_icon.jpg").resolve()}')
    link = re.sub(r'  POST_BUILD = .*', post, link)
    (OUT/'probe.ninja').write_text(ninja[:start]+link+ninja[end:])


if __name__ == '__main__':
    prepare()
    subprocess.run(['ninja','-C',BUILD,'-f',OUT/'probe.ninja',OUT/'probe.elf','-j','8'],check=True)
