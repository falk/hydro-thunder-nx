"""Cross-reference HydroThunderPORT's two indexed PGO files with a local guest map.

Run from the project root with the path to the port's pgo directory.
Outputs candidates only. Unique function spacing does not prove equivalence.
"""
import argparse
import collections
import csv
from pathlib import Path
import re
import struct
import sys


def profile(path):
    # Narrow reader for the two v14 frontend profiles. LLVM 22 rejects v14.
    data = path.read_bytes()
    if data[:8] != b"\xfflprofi\x81" or struct.unpack_from("<Q", data, 8)[0] != 14:
        raise ValueError(f"{path}: expected indexed frontend profile v14")
    table, = struct.unpack_from("<Q", data, 32)
    buckets, keys = struct.unpack_from("<QQ", data, table)
    summary = struct.unpack_from("<6Q", data, 88)
    records = counters = peak_entry = peak = total = 0
    guest = {}
    for offset, in struct.iter_unpack("<Q", data[table+16:table+16+8*buckets]):
        if not offset:
            continue
        size, = struct.unpack_from("<H", data, offset)
        offset += 2
        for _ in range(size):
            key_len, length = struct.unpack_from("<QQ", data, offset+8)
            offset += 24
            name = data[offset:offset+key_len]
            offset += key_len
            end = offset + length
            while offset < end:
                count, = struct.unpack_from("<Q", data, offset+8)
                offset += 16
                if not count or offset + 8*count + 8 > end:
                    raise ValueError("unexpected counter layout")
                values = struct.unpack_from(f"<{count}Q", data, offset)
                offset += count*8 + 16  # Two zero fields in these profiles.
                payload, = struct.unpack_from("<I", data, offset)
                if payload < 8 or offset + payload > end:
                    raise ValueError("unexpected value profile")
                offset += payload
                records += 1
                counters += count
                peak_entry = max(peak_entry, values[0])
                peak = max(peak, max(values))
                total += sum(values)
                match = re.fullmatch(rb"rex_original_sub_([0-9A-F]{8})", name)
                if match:
                    addr = int(match[1], 16)
                    if addr in guest:
                        raise ValueError("duplicate guest function")
                    guest[addr] = values[0], max(values)
    if keys != records or (records, counters, peak_entry, peak, total) != (
            summary[0], summary[1], summary[2], summary[3], summary[5]):
        raise ValueError(f"{path}: profile totals do not match {summary} vs "
                         f"{records, counters, peak_entry, peak, total}")
    return guest


def unique_windows(addresses):
    ordered = sorted(set(addresses))
    windows = collections.defaultdict(list)
    for i in range(6, len(ordered)-6):
        key = tuple(a-ordered[i] for a in ordered[i-6:i+7])
        windows[key].append(ordered[i])
    return {k: v[0] for k, v in windows.items() if len(v) == 1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pgo", type=Path)
    parser.add_argument("--map", type=Path, default=Path("app/generated/renut_init.cpp"))
    args = parser.parse_args()
    linux, windows = [profile(args.pgo / f"hydrothunder-{os}.profdata")
                      for os in ("linux", "windows")]
    if linux.keys() != windows.keys():
        raise ValueError("different guest maps")
    local = unique_windows(int(x, 16) for x in re.findall(
        r"\{ 0x([A-Fa-f0-9]{8}),", args.map.read_text()))
    remote = unique_windows(linux)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["switch_candidate", "pc", "linux_entries", "linux_peak_counter",
                     "windows_entries", "windows_peak_counter"])
    for key, addr in local.items():
        if key in remote:
            pc = remote[key]
            writer.writerow([f"{addr:08X}", f"{pc:08X}", *linux[pc], *windows[pc]])


if __name__ == "__main__":
    main()
