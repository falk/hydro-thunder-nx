#!/usr/bin/env python3
"""Split one machine copy's samples by the guest functions inlined into it (hydro-thunder-nx, 2026-12-14).

usage: ht_copy_split.py LOG ELF DEBUG_OBJ FUNC THREAD

LOG: a console log with banjo_cpu_profiler's "[cpu profile]" blocks; ELF: the NRO's unstripped ELF; DEBUG_OBJ: the copy's
shard compiled with -g from the same generated tree (the function's size must match the ELF's); FUNC: e.g. sub_8218A6C0.
Each sample inside FUNC goes through addr2line to its source line in the generated copy; the nearest guest label above
that line ("loc_XXXXXXXX:" or the member's "// ===" header) and the members' address ranges name the guest function.
"""
import bisect
import collections
import re
import subprocess
import sys

BIN = "/opt/devkitpro/devkitA64/bin/aarch64-none-elf-"
log, elf, obj, func, thread = sys.argv[1:6]


def sym(path, name):
    out = subprocess.run([BIN + "nm", "-S", path], capture_output=True, text=True).stdout
    for line in out.splitlines():
        p = line.split()
        if len(p) == 4 and p[3] == name:
            return int(p[0], 16), int(p[1], 16)
    raise SystemExit("%s not in %s" % (name, path))


start, size = sym(elf, func)
_, osize = sym(obj, func)
if osize != size:
    raise SystemExit("sizes differ: ELF %#x, object %#x (not the same code)" % (size, osize))

samples = collections.Counter()
total_thread = 0
on = False
for line in open(log, errors="replace"):
    if line.startswith("  thread "):
        on = line.startswith("  thread %s:" % thread)
        continue
    if on:
        m = re.match(r"\s+[0-9.]+%\s+\+0x([0-9a-f]+) x(\d+)", line)
        if m:
            off, n = int(m.group(1), 16), int(m.group(2))
            total_thread += n
            if start <= off < start + size:
                samples[off - start] += n
        elif not line.startswith(" "):
            on = False

section = ".text.hot." + func
offs = sorted(samples)
res = subprocess.run([BIN + "addr2line", "-e", obj, "-j", section, "-a", "-i"] + ["0x%x" % o for o in offs],
                     capture_output=True, text=True).stdout.splitlines()
where = {}
cur = None
for ln in res:
    if ln.startswith("0x") and all(c in "0123456789abcdefx" for c in ln):
        cur = int(ln, 16)
        where[cur] = []
    elif cur is not None:
        where[cur].append(ln)
# Of the inlined frames, the first one in a generated copy file (hot/n_*.h) is the guest statement.
for o, frames in list(where.items()):
    pick = next((f for f in frames if "/hot/n_" in f), frames[0] if frames else "?:0")
    where[o] = pick

# For each source file, the guest label above each line.
labels_cache = {}


def guest_at(path, lineno):
    if path not in labels_cache:
        try:
            text = open(path, errors="replace").read().splitlines()
        except OSError:
            labels_cache[path] = None
            return None
        labs = []
        for i, t in enumerate(text, 1):
            m = re.search(r"\bloc_([0-9A-F]{8})\s*:", t) or re.search(r"//\s*(?:member|copy of|===).*?sub_([0-9A-F]{8})", t)
            if m:
                labs.append((i, int(m.group(1), 16)))
        labels_cache[path] = labs
    labs = labels_cache[path]
    if not labs:
        return None
    k = bisect.bisect_right([l[0] for l in labs], lineno) - 1
    return labs[k][1] if k >= 0 else None


# Member functions: their start addresses from the generated declarations (sub_XXXXXXXX), sorted.
starts = sorted(set(int(a, 16) for a in re.findall(r"sub_([0-9A-F]{8})", open(
    "app/generated/renut_funcs.h", errors="replace").read())))


def owner(addr):
    k = bisect.bisect_right(starts, addr) - 1
    return "sub_%08X" % starts[k] if k >= 0 else "?"


by_member = collections.Counter()
by_label = collections.Counter()
unknown = 0
for o, n in samples.items():
    w = where.get(o, "?:0")
    path, _, rest = w.rpartition(":")
    try:
        lineno = int(rest.split()[0])
    except ValueError:
        unknown += n
        continue
    g = guest_at(path, lineno)
    if g is None:
        unknown += n
        continue
    by_member[owner(g)] += n
    by_label["loc_%08X (%s)" % (g, owner(g))] += n

inside = sum(samples.values())
print("%s: %d samples of %s, %d inside %s (%.1f %%), %d not placed" % (
    thread, total_thread, thread, inside, func, 100.0 * inside / max(1, total_thread), unknown))
print("by guest function (share of the thread):")
for m, n in by_member.most_common():
    print("  %5.1f %%  %s" % (100.0 * n / total_thread, m))
print("hottest guest blocks:")
for m, n in by_label.most_common(12):
    print("  %5.1f %%  %s" % (100.0 * n / total_thread, m))
