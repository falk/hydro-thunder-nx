"""Audit generated hot-copy refusals against the retained three-core Lite race traces."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import runpy
import struct
import sys
from types import SimpleNamespace

import numpy as np

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import localize_native as ln
import switch_hot_bulk as bulk

RACE = Path('out/race15')
# Use the actual binaries from each recording. The last three include mixer probes.
BUILDS = {
    RACE / 'waterbuild/probe.elf': ('wbase',),
    RACE / 'neon/probe.elf': ('wnative', 'wscalar', 'wscalar2', 'wnative2'),
    Path('out/water-probe/probe.elf'): ('wmix', 'wdrive', 'drop'),
}


def samples():
    bulk.NM = runpy.run_path(str(TOOLS / 'switch-cpu-profile.py'))['find_nm']()
    windows = {}
    counts = Counter()
    kinds = defaultdict(set)
    threads = defaultdict(Counter)
    for elf, runs in BUILDS.items():
        starts, names, addresses, inplace = bulk.symbols(elf)
        symbols = [bulk.demangled_kind(n, addresses, inplace) for n in names]
        for run in runs:
            folder = RACE / run
            raw = (folder / 'race.raw').read_bytes()
            go = float((folder / 'go.txt').read_text())
            mask, _, nf, nc = struct.unpack_from('<4I', raw)
            if mask != 7:
                raise ValueError(f'{run}: unexpected cores')
            slots = [raw[i:i+48].split(b'\0')[0].decode(errors='replace').split('#')[0]
                     for i in range(16, 4624, 48)]
            ft = np.frombuffer(raw, '<u4', nf*5, 4624)[::5] / 1e6 - go
            c = np.frombuffer(raw, '<u4', nc*4, 4624+nf*20).reshape(-1, 4)
            t = c[:, 0] / 1e6 - go
            indices = np.searchsorted(starts, c[:, 2], side='right') - 1
            spans = [(run, 0, 45)]
            if run == 'drop':
                spans += [('approach', 25, 26.5), ('landing', 31.5, 33)]
            for label, lo, hi in spans:
                if max(t) < hi or max(ft) < hi:
                    raise ValueError(f'{run}: incomplete trace')
                frames = int(((ft >= lo) & (ft < hi)).sum())
                cpu = Counter()
                totals = Counter()
                for j in np.flatnonzero((t >= lo) & (t < hi)):
                    k = indices[j]
                    kind, name = symbols[k] if k >= 0 else ('unknown', '')
                    us = int(c[j, 3])
                    totals[kind] += us
                    if kind not in ('gen', 'copy', 'hooked'):
                        continue
                    cpu[name] += us
                    kinds[name].add(kind)
                    if label == run:
                        counts[name] += 1
                        threads[name][slots[c[j, 1]]] += us
                windows[label] = frames, cpu
                print(label, frames, 'frames', {k: round(v/frames/1000, 3) for k,v in totals.items()})
    return windows, counts, kinds, threads


POLICIES = {'1300': (6000, 1300), '1420': (6000, 1420), '2400': (6000, 2400),
            '4800_total24000': (24000, 4800), 'unlimited': (10**9, 10**9)}


def replay(index, roots, hooks):
    edges = []
    changes = []
    for root, opts in roots.items():
        header = Path(ln.GEN) / 'hot' / ('n_' + root[4:] + '.h')
        with header.open() as f:
            recorded = {}
            for line in f:
                if line.startswith('// f_') or line.startswith('#pragma once'):
                    break
                m = re.match(r'^//   (\S+): (.+)', line)
                if m:
                    recorded[m[1]] = m[2]
        total, member = int(opts.get('closure', 6000)), int(opts.get('member', 1200))
        previous, left = ln.closure_of(index, hooks, root, total, member)
        if recorded != left:
            raise ValueError(f'{root}: index disagrees with generated header {recorded} vs {left}')
        if not left:
            continue
        results = []
        for label, (a, b) in POLICIES.items():
            members, remaining = ln.closure_of(index, hooks, root, a, b)
            results.append(remaining)
            added = set(members) - set(previous)
            removed = set(previous) - set(members)
            if added or removed:
                changes.append((root, label, len(added), len(removed),
                                sum(index.funcs[x]['lines'] for x in added),
                                ' '.join(sorted(x for x in added if roots.get(x, {}).get('off'))),
                                len(set(remaining) - set(left))))
        for callee, reason in left.items():
            edges.append((root, callee, reason, *[r.get(callee, '') for r in results]))
    return edges, changes


def write_csv(path, header, rows):
    with path.open('w', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(header)
        writer.writerows(rows)


def classify(name, f, ins, count, hooks, threaded):
    if not f:
        return 'external'
    if not f['callees'] and not f['unknown'] and ins <= 12:
        return 'tiny'
    if ins < 40 and count < 50:
        return 'small'
    if hooks.replaced(name):
        return 'source reference'
    if name in threaded:
        return 'threaded'
    return ', '.join(f['special']) or 'eligible'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=RACE/'rejected')
    parser.add_argument('--original-elf', type=Path,
                        default=RACE/'rejected/renut_767_nonatives.elf')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    # The post-codegen tree contains later instrumentation. Keep the original index intact.
    index = SimpleNamespace(funcs=json.loads(Path(ln.INDEX).read_text())['funcs'])
    roots = {r: opts for path in (ln.LIST, ln.BULK) for r, opts, _ in ln.list_entries(path)}
    missing = {r for r in roots if not (Path(ln.GEN)/'hot'/('n_'+r[4:]+'.h')).exists()}
    hooks = ln.Hooks([r for r, opt in roots.items() if 'replaced' not in opt])
    failed_edges = []
    for r in sorted(missing):
        opts = roots.pop(r)
        _, left = ln.closure_of(index, hooks, r, int(opts.get('closure', 6000)),
                                int(opts.get('member', 1200)))
        failed_edges.extend((r, c, reason) for c, reason in left.items())
    write_csv(args.out/'failed_edges.csv', ['root', 'call', 'reason'], failed_edges)
    edges, changes = replay(index, roots, hooks)
    write_csv(args.out/'changes.csv', ['root','policy','added','lost','added_lines',
                                       'disabled_added','new_refusals'], changes)
    log = Path('out/post_codegen8.log').read_text()
    failures = dict(re.findall(r'^    (sub_[0-9A-F]{8}) \((.*)\)$', log, re.M))
    if missing - failures.keys():
        raise ValueError('missing bulk failure diagnostics')
    write_csv(args.out/'failed.csv', ['function','reason'], [(r, failures[r]) for r in sorted(missing)])
    all_reasons = Counter('member' if 'its call tree is over' in r[2] else r[2]
                          for r in edges + failed_edges)
    for reason, label in [('member', 'its call tree is over N lines'), ('the closure is full', 'the closure is full')]:
        if f'{label} {all_reasons[reason]}' not in log:
            raise ValueError(f'closure count disagrees with generator for {label}')
    print(len(roots), 'roots', len(edges), 'rejections', len(failed_edges), 'under failed roots')
    write_csv(args.out/'edges.csv', ['root','call','reason',*POLICIES], edges)
    windows, counts, kinds, threads = samples()

    old = Counter()
    if args.original_elf.exists():
        old, _, _ = bulk.parse('out/lite/run2_race_old_base/run2_translated_profile.log',
                               args.original_elf, 0)
        if old['sub_8218C6D8'] != 5157 or old['sub_82354248'] != 4799:
            raise ValueError('wrong ELF for the translated profile')
    sizes = ln.addresses(ln.GEN)
    post = (TOOLS/'post_codegen.py').read_text()
    start = post.find("tool('switch_goto.py'), '--gen', gen, '--thread'")
    threaded = set(re.findall(r'sub_[0-9A-F]{8}', post[start:start+300]))
    by_target = defaultdict(list)
    for edge in edges:
        by_target[ln.base_name(edge[1])].append(edge)
    runs = [r for names in BUILDS.values() for r in names]
    frames = sum(windows[r][0] for r in runs)
    print('pooled', frames)
    rows = []
    for name in sorted(set(index.funcs) | set(counts) | set(by_target) | set(old)):
        f = index.funcs.get(name, {})
        ins = sizes.get(name, (0, 0))[1] // 4
        calls = by_target[name]
        if name in missing:
            status = 'generation failed'
        elif name in roots:
            status = 'off' if 'off' in roots[name] else 'listed'
        elif not f:
            status = 'external'
        elif not counts[name]:
            status = 'unsampled'
        elif kinds[name] != {'gen'}:
            status = 'hook/copy'
        else:
            status = classify(name, f, ins, counts[name], hooks, threaded)
        policy = next((p for i,p in enumerate(POLICIES, 3)
                       if any(not e[i] for e in calls)), 'blocked' if calls else 'none')
        ms = sum(windows[r][1][name] for r in runs)/frames/1000
        row = [name, status, '+'.join(sorted(kinds[name])), f.get('lines', ''), ins, len(calls),
               policy, counts[name], threads[name].most_common(1)[0][0] if counts[name] else '',
               round(ms, 7), *[round(cpu[name]/n/1000, 7) for n,cpu in windows.values()]]
        row.append(old[name] if old else '')
        if old and old[name]:
            if name in roots or name in missing:
                reason = status
            else:
                reason = classify(name, f, ins, old[name], hooks, threaded)
        else:
            reason = 'unseen' if old else ''
        row.append(reason)
        rows.append(row)
    write_csv(args.out/'functions.csv', ['function','root_status','symbol','lines','instructions',
              'refusals','first_policy','samples','top_thread','pooled', *windows, 'original_samples', 'original_status'],
              sorted(rows, key=lambda x:-x[9]))


if __name__ == '__main__':
    main()
