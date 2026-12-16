"""Insert FMOD timing markers in temporary probe copies of the three guest functions."""
import re

MARKERS = {
    # stage 3 samples played, ring length. Stage 4 block length, slots.
    # Stage 5 play slot, write slot. Stages 6/7 bracket production.
    '823A2C50': [('l_r8.u64 = rex::ppc::divdu(l_r11.u64, l_r9.u64);',
                  3, 'l_r11.u32, l_r9.u32', False)],
    '82360CA0': [
        ('l_r7.u64 = rex::ppc::divwu(l_r11.u32, l_r9.u32);',4,'l_r9.u32, l_r10.u32',False),
        ('if (cr6.eq) goto loc_823611A4;',5,'l_r11.u32, l_r8.u32',False),
        ('sub_82359800(ctx, base);',6,'l_r4.u32, l_r5.u32',False),
        ('sub_82359800(ctx, base);',7,'l_r3.u32, 0',True),
    ],
    # Stages 8/9/10 bracket the two lock acquisitions.
    '82359800': [
        ('l_r3.u64 = r21.u64;',8,'0, 0',False),
        ('l_r3.u64 = r22.u64;',9,'0, 0',False),
        ('l_r11.u64 = REX_LOAD_D_U32(r31.u32, 88);',10,'0, 0',False),
    ],
}


def instrument(root, header):
    for text, stage, args, after in MARKERS[root]:
        start = header.index('loc_8235997C:') if root == '82359800' else 0
        pos = header.index(text,start)
        pos = header.index('\n',pos)+1 if after else header.rindex('\n',0,pos)+1
        line = f'\tif constexpr (std::is_same_v<S,::banjo::hot::Fast>) WaterMixer({stage}, {args});\n'
        header = header[:pos] + line + header[pos:]
    return 'extern "C" void WaterMixer(unsigned,unsigned,unsigned);\n' + header
