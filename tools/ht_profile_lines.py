#!/usr/bin/env python3
"""Source lines of render-thread samples: ELF address -> (function, offset) -> the -g object's section + offset.

usage: lines.py ELF OBJ ADDRS(hex count per line) [top]
Prints per function the hottest source lines (the innermost frame of addr2line -i) and the outermost draw.cpp line.
"""
import bisect
import collections
import subprocess
import sys

BIN = "/opt/devkitpro/devkitA64/bin/aarch64-none-elf-"
elf, obj, addrs_path = sys.argv[1:4]
top = int(sys.argv[4]) if len(sys.argv) > 4 else 25


def nm(path):
    out = subprocess.run([BIN + "nm", "-S", "--defined-only", path], capture_output=True, text=True).stdout
    for line in out.splitlines():
        p = line.split()
        if len(p) == 4 and p[2] in "tTwW":
            yield int(p[0], 16), int(p[1], 16), p[3]


funcs = sorted(nm(elf))
starts = [f[0] for f in funcs]
# The object's function sections: symbol -> section (objdump -t).
sect = {}
out = subprocess.run([BIN + "objdump", "-t", obj], capture_output=True, text=True).stdout
for line in out.splitlines():
    p = line.split()
    if len(p) >= 6 and p[-1] and p[3].startswith(".text") and "F" in p[2:3]:
        sect[p[-1]] = (p[3], int(p[0], 16))

samples = collections.Counter()
for line in open(addrs_path):
    a, c = line.split()
    samples[int(a, 16)] += int(c)

queries = collections.defaultdict(list)  # section -> [(offset, count, mangled)]
outside = collections.Counter()
for a, c in samples.items():
    i = bisect.bisect_right(starts, a) - 1
    if i < 0 or not (funcs[i][0] <= a < funcs[i][0] + funcs[i][1]):
        outside["?"] += c
        continue
    name = funcs[i][2]
    if name not in sect:
        outside[name] += c
        continue
    s, base = sect[name]
    queries[s].append((a - funcs[i][0] + base, c, name))

demangle = {}
fn_total = collections.Counter()
line_inner = collections.defaultdict(collections.Counter)
line_outer = collections.defaultdict(collections.Counter)
for s, items in queries.items():
    args = [BIN + "addr2line", "-e", obj, "-j", s, "-a", "-i", "-f", "-C"] + ["0x%x" % o for o, _, _ in items]
    res = subprocess.run(args, capture_output=True, text=True).stdout.splitlines()
    groups, cur = [], None
    for ln in res:
        if ln.startswith("0x") and all(ch in "0123456789abcdefx" for ch in ln):
            cur = []
            groups.append(cur)
        elif cur is not None:
            cur.append(ln)
    for (o, c, name), r in zip(items, groups):
        frames = [(r[k], r[k + 1].rsplit("/", 1)[-1]) for k in range(0, len(r) - 1, 2)]
        fn = frames[-1][0][:70] if frames else name[:70]
        fn_total[fn] += c
        if frames:
            line_inner[fn]["%s (%s)" % (frames[0][1], frames[0][0][:40])] += c
            line_outer[fn][frames[-1][1]] += c

tot = sum(samples.values())
print("samples %d, outside object functions %d" % (tot, sum(outside.values())))
for fn, c in fn_total.most_common(6):
    print("\n== %5.1f%%  %s" % (100.0 * c / tot, fn))
    print("   innermost lines:")
    for l, k in line_inner[fn].most_common(top):
        print("    %5.2f%%  %s" % (100.0 * k / tot, l))
    print("   lines in the function itself (outermost frame):")
    for l, k in line_outer[fn].most_common(12):
        print("    %5.2f%%  %s" % (100.0 * k / tot, l))
