"""Hydro's optional single-sample clip plane package."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ht_fragment_clip as clip
from deko3d_variant_cache import LOC_IN_RE, LOC_OUT_RE

VS = ('out float gl_ClipDistance[1];\n' + clip.CLIPSPEC_DECL +
      'void main() {\n    if (g_sasrtUserClip != 0u) { gl_ClipDistance[0u] = dot(pos, plane); }\n}')
PS = 'layout(location = 0) in vec4 color;\nvoid main()\n{\n    shade();\n}'


class ClipTest(unittest.TestCase):
    def test_pair(self):
        vs, ps = clip.transform(VS, True), clip.transform(PS, False)
        self.assertNotIn('gl_ClipDistance', vs)
        self.assertIn('? dot(pos, plane) : 0.0;', vs)
        self.assertIn(clip.CLIPSPEC_DECL, ps)
        self.assertIn('g_sasrtUserClip != 0u && ht_clip < 0.0', ps)
        self.assertLess(ps.index('discard;'), ps.index('shade();'))
        self.assertEqual(LOC_OUT_RE.findall(vs), LOC_OUT_RE.findall(VS))
        self.assertEqual(LOC_IN_RE.findall(ps), LOC_IN_RE.findall(PS))

    def test_reject_incompatible_glsl(self):
        for text, vertex in [(VS.replace('dot(', 'other('), True),
                             ('layout(location=27) in float x;\n' + PS, False),
                             (clip.transform(PS, False), False)]:
            with self.assertRaises(ValueError):
                clip.transform(text, vertex)

    def test_pipeline_guards(self):
        names = {'vs_01.glsl', 'ps_02.glsl'}
        good = (('01', '02'), {})
        self.assertEqual(clip.validate([good, (('01', '00'), {929: 0})], names), 1)
        for bad in [(('01', '00'), {}), (('01', '03'), {}),
                    (('01', '02'), {clip.FLAG_GS: 1}), (('01', '02'), {clip.FLAG_TESS: 1})]:
            with self.assertRaises(ValueError):
                clip.validate([good, bad], names)


if __name__ == '__main__':
    unittest.main()
