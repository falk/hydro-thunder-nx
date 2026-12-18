"""Check the Switch point transform against the generated guest statements under qemu-aarch64.

Run after post_codegen.py. No console, game assets or Linux cross sysroot needed.
The shims model ordinary guest RAM and unconditional successful stores, not guard bookkeeping.
"""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PRELUDE = r"""
#include <arm_neon.h>
using u32 = uint32_t;
union PPCRegister { uint32_t u32; int64_t s64; };
union alignas(16) PPCVRegister { uint8_t u8[16]; uint32_t u32[4]; float f32[4]; };
struct PPCContext {
    PPCRegister r3,r4,r5,r7,r8,r9,r10,r11;
    PPCVRegister v0,v7,v8,v9,v10,v11,v12,v13,v59,v60,v61,v62,v63;
    struct { void enableFlushMode() {} } fpscr;
};
namespace banjo::hot {
    struct Logged {
        bool Note(u32, u32) { return true; }
        bool Stopped() { return false; }
        void Hand(int,int) {}
    };
    uint8_t *Raw(uint8_t *base, u32 a) { return base+a; }
    u32 PhysOff(u32) { return 0; }
    void Card(uint8_t*,u32,u32) {}
}
namespace detail { bool Straight(u32 a, u32 n) { return a+n<=256; } }
constexpr int kVecSet=15;
bool On(int) { return true; }
#define REX_CTX_NAME ctx
#define REX_CARD_RUN_DECL
#define REX_FUNC_PROLOGUE()
#define REX_RAW_ADDR(a) (base+(a))
using simde__m128i = uint8x16_t;
#define simde__m128i_to_neon_u8(v) (v)
#define simde__m128i_from_neon_u8(v) (v)
#define REX_VMX_HELPERS_NEON 1
#define simde_mm_load_si128(p) vld1q_u8((uint8_t*)(p))
#define simde_mm_store_si128(p,x) vst1q_u8((uint8_t*)(p),x)
#define simde_mm_load_ps vld1q_f32
#define simde_mm_store_ps vst1q_f32
#define REX_VMADDFP(a,b,c) vfmaq_f32(c,a,b)
#define simde_mm_shuffle_epi32(x,m) vreinterpretq_u8_u32(vdupq_laneq_u32(vreinterpretq_u32_u8(x), (m)&3))
uint8x16_t REX_BSWAP128(uint8x16_t x) {
    uint8x16_t r;
    for(int i=0;i<16;++i) r[i]=x[15-i];
    return r;
}
namespace rex::ppc {
    uint8x16_t simde_mm_perm_epi8_(uint8x16_t a,uint8x16_t b,uint8x16_t mask) {
        uint8x16_t r;
        for(int i=0;i<16;++i) r[i]=(mask[i]&16 ? b : a)[15-(mask[i]&15)];
        return r;
    }
}
#define REX_STVLX_C(a,v) for(u32 j=0;j<16-((a)&15);++j) base[(a)+j]=(v).u8[15-j]
#define REX_STVRX_C(a,v) for(u32 j=0;j<((a)&15);++j) base[((a)&~15u)+j]=(v).u8[((a)&15)-1-j]
"""
MAIN = r"""
extern "C" void* memset(void* ptr,int c,__SIZE_TYPE__ n) {
    auto p=(uint8_t*)ptr;
    while(n--) *p++=c;
    return ptr;
}
int test() {
    banjo::hot::Logged s;
    u32 seed=20261214;
    for(int mode=0;mode<2;++mode) {
        asm volatile("msr fpcr,%0" :: "r"(uint64_t(mode)<<24) : "memory");
        for(int t=0;t<4096*4;++t) {
            alignas(16) uint8_t a[256],b[256];
            for(int j=0;j<256;++j) {
                seed=1664525*seed+1013904223;
                a[j]=b[j]=seed>>24;
            }
            PPCContext x{},y{};
            x.r4.u32=32+(t&15);
            x.r5.u32=96+((t>>4)&15);
            x.r3.u32=(t<4096 ? 208 : t<8192 ? 32 : t<12288 ? 96 : 144)+((t>>8)&15);
            y=x;
            o_sub_823FBD18(x,a,s);
            if(!n_823FBD18::Native(y,b,s)) return 1;
            for(int j=0;j<256;++j) if(a[j]!=b[j]) return 2;
            for(unsigned j=0;j<__builtin_offsetof(PPCContext,fpscr);++j)
                if(((uint8_t*)&x)[j]!=((uint8_t*)&y)[j]) return 16+(t&15);
        }
    }
    return 0;
}
extern "C" void _start() {
    int result=test();
    asm volatile("mov w0,%w0; mov x8,93; svc 0" :: "r"(result) : "x0","x8");
}
"""


def main():
    native = (ROOT / 'app/src/cpu/hot/banjo_hand_natives.h').read_text()
    guest = (ROOT / 'app/generated/hot/n_823FBD18.h').read_text()
    sdk = (ROOT / 'sdk/include/rex/ppc/intrinsics.h').read_text()
    table = sdk[sdk.index('inline uint8_t VectorShiftTableL[]'):].split('};', 1)[0] + '};'
    reference = guest[guest.rindex('static void o_sub_823FBD18('):].split('\n}', 1)[0] + '\n}'
    # Exercise batch 8's real NEON helpers when the generated reference uses them.
    pch = (ROOT / 'app/generated/renut_pch.h').read_text()
    helpers = []
    for macro, tag in [('REX_VPERM_LT32', '354:'), ('REX_BSWAP128_TWO', '356/357:')]:
        if macro in reference:
            start = pch.index('// batch 8 idea ' + tag)
            helpers.append(pch[start:pch.index('// end of batch 8 idea ' + tag, start)])
    native = native[native.index('namespace n_823FBD18 {'):].split('}  // namespace n_823FBD18', 1)[0] + '}'
    cc = Path(os.environ.get('DEVKITA64', '/opt/devkitpro/devkitA64')) / 'bin/aarch64-none-elf-g++'
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d) / 'transform'
        subprocess.run([cc, '-O3', '-std=c++20', '-ffreestanding', '-nostdlib', '-static',
                        '-fno-stack-protector', '-mcpu=cortex-a57', '-x', 'c++', '-', '-lc', '-o', exe],
                       input='\n'.join([PRELUDE, table, *helpers, reference, native, MAIN]), text=True, check=True)
        subprocess.run(['qemu-aarch64', exe], check=True)
    print('Point transform passed 32,768 cases across all alignments, overlaps and both flush modes.')


if __name__ == '__main__':
    main()
