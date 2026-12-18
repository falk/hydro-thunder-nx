"""Round-trip exported stage settings without a game dump or a shader compiler."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]


class StageVariants(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.glsl = self.root / 'out/deko3d_shaders'
        self.glsl.mkdir(parents=True)
        self.name = 'vs_0123456789ABCDEF'
        (self.glsl / (self.name + '.glsl')).write_text(
            '#version 460\n#define SPIRV_CROSS_CONSTANT_ID_929 1u\n'
            '#define SPIRV_CROSS_CONSTANT_ID_1430 0u\nvoid main() {}\n')

    def run_cache(self, records):
        src = self.root / 'in.txt'
        src.write_text(records)
        # Keep the tool's key memo and optional native hash library in this test's temp directory.
        return subprocess.run([sys.executable, '-c',
            'import deko3d_variant_cache as cache; cache.ROOT = "."; cache.main()',
            '--glsl', str(self.glsl), '--import-variants', str(src),
            '--export-variants', 'out.txt', '--dry-run'], cwd=self.root, text=True,
            env={**os.environ, 'PYTHONPATH': str(TOOLS)}, capture_output=True)

    def test_round_trip(self):
        row = self.name + ' 929=0,1430=2147483651\n'
        r = self.run_cache(row + row)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.root / 'out.txt').read_text(), row)

    def test_optional_shader_absent(self):
        row = self.name + ' 929=0\n'
        r = self.run_cache('ps_0123456789ABCDEF 929=0\n' + row)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('1 shaders absent', r.stdout)
        self.assertEqual((self.root / 'out.txt').read_text(), row)

    def test_invalid_metadata(self):
        for suffix in ('929=1,929=0', '929=4294967296', '123=0', '929=-1'):
            with self.subTest(suffix=suffix):
                r = self.run_cache(self.name + ' ' + suffix)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn('in.txt:1:', r.stderr)


if __name__ == '__main__':
    unittest.main()
