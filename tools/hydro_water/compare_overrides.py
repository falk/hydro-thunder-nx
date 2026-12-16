"""Measure the four localized caller/member pairs in recorded Lake Powell probes."""
import argparse
from pathlib import Path
import runpy
import struct

import numpy as np
from report import read_trace, repeats, submissions

PAIRS = (('823736D8', '823723C0'), ('82370A98', '8236FB40'),
         ('823AF2A0', '823B9C58'), ('8212EEF0', '8212F1C8'))


def lap_times(events):
    def stage(n):
        return events[(events[:, 0] == 0) & (events[:, 1] == n)].astype(np.int64)

    cursor, config, polls = (stage(i) for i in (3, 4, 5))
    if (len(cursor) != len(polls) or not len(polls) or not len(config)
            or not np.all(config[:, 3:] == [256, 4])
            or not np.all(cursor[:, 4] == 1024)
            or not np.array_equal(cursor[:, 3] // 256 % 4, polls[:, 3])):
        raise ValueError('Expected paired cursor and poll events for a 4 x 256 ring')
    pending = (polls[:, 3] - polls[:, 4]) % 4
    completed = np.searchsorted(stage(7)[:, 2], polls[:, 2])
    lost = np.diff(cursor[:, 3] // 256) - np.diff(completed) - np.diff(pending)
    if np.any((lost < 0) | (lost % 4 != 0)):
        raise ValueError('Inconsistent mix and cursor records')
    return np.repeat(polls[1:, 2], lost // 4) / 1e6


def measure(folder, starts, groups, windows):
    path = folder / 'race.raw'
    go = float((folder / 'go.txt').read_text())
    frames, audio, events = read_trace(path)
    with path.open('rb') as stream:
        _, _, nf, nc = struct.unpack('<4I', stream.read(16))
        names = [stream.read(48).split(b'\0')[0].decode(errors='replace') for _ in range(96)]
        stream.seek(nf * 20, 1)
        cpu = np.fromfile(stream, '<u4', nc * 4).reshape(-1, 4)
    ct = cpu[:, 0] / 1e6 - go
    ft = frames['f0'] / 1e6 - go
    submitted = submissions(audio, events) - go
    counts = repeats(audio)
    laps = lap_times(events) - go
    # Charge the enclosing caller as well so inlining cannot make work disappear.
    group = groups[np.searchsorted(starts, cpu[:, 2], side='right') - 1]
    totals = np.bincount(cpu[:, 1], weights=cpu[:, 3], minlength=len(names))
    slots = [max((i for i, n in enumerate(names) if n.startswith(prefix)), key=totals.__getitem__)
             for prefix in ('XT@823535B8', 'main', 'renut render', 'XMA Decoder')]
    for lo, hi in windows:
        if not (0 <= lo < hi <= min(ct.max(), ft.max(), submitted.max())):
            raise ValueError(f'Window outside capture {lo}..{hi}')
        swaps = frames['f1'][(ft >= lo) & (ft < hi)]
        selected = (ct >= lo) & (ct < hi)
        weights = cpu[selected, 3] / (1000 * len(swaps))
        threads = np.bincount(cpu[selected, 1], weights=weights, minlength=len(names))
        pairs = np.bincount(group[selected], weights=weights, minlength=5)[1:]
        exact = counts[(submitted >= lo) & (submitted < hi)].sum()
        lost = np.count_nonzero((laps >= lo) & (laps < hi))
        print(folder.name, lo, hi, len(swaps), round(1000 / swaps.mean(), 3),
              *np.percentile(swaps, [90, 99, 100]).round(2), exact, lost,
              *np.r_[threads.sum(), threads[slots], pairs.sum(), pairs].round(3))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf', type=Path)
    parser.add_argument('folders', type=Path, nargs='+')
    parser.add_argument('--window', nargs=2, action='append', type=float, metavar=('START', 'END'))
    args = parser.parse_args()
    loader = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'switch-cpu-profile.py'))
    starts, symbols = loader['load_symbols'](args.elf)
    # Index -1 denotes a PC below the first text symbol.
    groups = np.array([next((i for i, pair in enumerate(PAIRS, 1) if any(x in s for x in pair)), 0)
                       for s in symbols] + [0])
    print('run start end swaps fps p90 p99 max repeats laps cpu mixer main render xma pairs',
          *(pair[1] for pair in PAIRS))
    for folder in args.folders:
        measure(folder, starts, groups, args.window or [(0, 15)])
