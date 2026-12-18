#!/usr/bin/env python3
"""Hydro Thunder clip plane for single-sample deko3d shaders.

For a standalone audit, run on the optimized hardware-clip GLSL before packaging. Rebuild both
deko3d_glsl.bin and the variant cache from the output. Keep rr6_user_clip_plane
and sasrt_gpu_clip_spec enabled, and leave renut_early_depth_shaders empty.
The pipeline check covers the supplied captures only. Recheck new tracks.
"""
import argparse
from pathlib import Path
import re
import tempfile

from deko3d_glsl_opt import CLIPSPEC_DECL
from deko3d_variant_cache import FLAG_GS, FLAG_TESS, read_list

# Like dk_kill_v, indent the private varying so it stays out of the guest
# attribute masks parsed by plume and deko3d_variant_cache.
OUT = ' layout(location = 27) out float ht_clip;'
IN = ' layout(location = 27) in float ht_clip;'
WRITE = re.compile(r'if \(g_sasrtUserClip != 0u\) \{ gl_ClipDistance\[0u\] = (dot\([^;]+\)); \}')
MAIN = re.compile(r'void main\(\)\s*\{')


def transform(text, vertex):
    if re.search(r'\blocation\s*=\s*27\b|\bht_clip\b', text):
        raise ValueError('varying location 27 or ht_clip already in use')
    if vertex:
        decl = 'out float gl_ClipDistance[1];'
        if (text.count('gl_ClipDistance') != 2 or decl not in text or
                CLIPSPEC_DECL not in text or len(WRITE.findall(text)) != 1):
            raise ValueError('expected optimized clipspec declaration and one plane write')
        # Preserve the guest clip-space dot product. A generic fragment
        # variant can be bound while a no-plane variant is loading.
        return WRITE.sub(r'ht_clip = (g_sasrtUserClip != 0u) ? \1 : 0.0;', text.replace(decl, OUT))
    if 'SPIRV_CROSS_CONSTANT_ID_929' in text or len(MAIN.findall(text)) != 1:
        raise ValueError('expected a pixel shader with one main and no clip specialization')
    # Perspective interpolation preserves the sign of the distance at the
    # sample. Constant 929 removes the discard for draws without a plane.
    return MAIN.sub(CLIPSPEC_DECL + IN + '\nvoid main()\n{\n'
                    '    if (g_sasrtUserClip != 0u && ht_clip < 0.0) discard;', text)


def validate(pipelines, names):
    count = 0
    for (vs, ps), spec in pipelines:
        if spec.get(929, 1) == 0:
            continue
        if spec.get(FLAG_GS) or spec.get(FLAG_TESS) or not int(ps, 16) or not int(vs, 16):
            raise ValueError(f'{vs}/{ps} needs hardware clipping')
        if not {f'vs_{vs}.glsl', f'ps_{ps}.glsl'} <= names:
            raise ValueError(f'{vs}/{ps} missing a shader in the input package')
        count += 1
    if not count:
        raise ValueError('no clipped pipelines in the capture')
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--glsl', type=Path, required=True)
    parser.add_argument('--list', type=Path, required=True, action='append')
    parser.add_argument('--out', type=Path, required=True, help='new GLSL directory')
    args = parser.parse_args()
    if args.out.exists():
        parser.error('choose a new output directory')
    files = sorted(args.glsl.glob('*.glsl'))
    pipelines = (p for path in args.list for p in read_list(path, False, primary_only=True))
    count = validate(pipelines, {p.name for p in files})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
        output = Path(tmp) / 'glsl'
        output.mkdir()
        for path in files:
            try:
                if not path.name.startswith(('vs_', 'ps_')):
                    raise ValueError('unknown stage')
                result = transform(path.read_text(encoding='utf-8'), path.name.startswith('vs_'))
            except ValueError as exc:
                parser.error(f'{path.name}: {exc}')
            (output / path.name).write_text(result, encoding='utf-8', newline='\n')
        output.rename(args.out)
    print(f'{count} clipped pipeline records checked, {len(files)} shaders written to {args.out}')


if __name__ == '__main__':
    main()
