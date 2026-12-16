"""Read the Lake Powell probe's little-endian trace. Times are seconds from profiler start."""
import argparse
from pathlib import Path
import struct
import numpy as np


def read_trace(path):
    raw = path.read_bytes()
    mask, na, nf, nc = struct.unpack_from('<4I', raw)
    offset = 16 + 96 * 48
    frames = np.frombuffer(raw, '<u4,f4,f4,f4,f4', nf, offset)
    offset += nf * 20 + nc * 16
    audio = np.frombuffer(raw, [('tick','<u4'), ('duration','<u4'), ('depth','<i4'),
                                ('miss','<u4'), ('clip','<u4'), ('rc','<u4'),
                                ('empty','<u4'), ('played','<u4'), ('pcm','<i2',(4,512))], na, offset)
    events = np.frombuffer(raw, '<u4', offset=offset + na * audio.itemsize).reshape(-1,5)
    print(f'Core mask {mask:#x}, {na} refills, {nf} swaps, {len(events)} probe events')
    if mask != 7:
        raise ValueError('Unexpected core mask')
    return frames, audio, events


def repeats(audio):
    # Compare stereo PCM exactly, excluding silence. Count complete 1024-sample
    # periods within each contiguous run, including runs across refills.
    pcm = audio['pcm'].reshape(-1,512)
    same = (pcm[4:] == pcm[:-4]).all(axis=1) & pcm[4:].any(axis=1)
    edges = np.diff(np.r_[0, same, 0])
    counts = np.zeros(len(pcm), dtype=int)
    for i, j in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)):
        counts[i+4] = (j-i)//4
    return counts


def submissions(audio, events):
    # Buffer addresses are recycled. Match FIFO order with the initial queue
    # depth, then check every pointer before assigning a submission time.
    submit = events[(events[:,0]==0) & (events[:,1]==1)]
    pop = events[(events[:,0]==0) & (events[:,1]==2)]
    if not len(pop):
        return None
    # Events for this queue are serialized by its mutex. Use event order
    # instead of timestamp ties when deriving initial occupancy.
    audio_events = events[(events[:,0]==0) & np.isin(events[:,1], (1,2))]
    depth = int(pop[0,4]) - np.flatnonzero(audio_events[:,1]==2)[0]
    if depth < 0 or len(pop) > 4*len(audio) or np.any(audio['miss'][:(len(pop)+3)//4]):
        raise ValueError('Incomplete mixer timeline')
    if not np.array_equal(pop[depth:,3],submit[:len(pop)-depth,3]):
        raise ValueError('FIFO pointer mismatch')
    return np.r_[np.full(depth, -np.inf), submit[:len(pop)-depth,2]/1e6,
                 np.full(4*len(audio)-len(pop),np.inf)]


def report(path, go):
    frames, audio, events = read_trace(path)
    count = repeats(audio)
    times = (audio['tick']/1e6).repeat(4) + np.tile(np.arange(4),len(audio))/187.5
    ft = frames['f0']/1e6
    print('From Go    fps   p90   p99   max  >50ms  repeats  missing')
    for start, end in [(0,15),(9,15),(20,30),(0,45),(0,78)]:
        use = (ft>=go+start) & (ft<go+end)
        ms = frames['f1'][use]
        k = (times>=go+start) & (times<go+end)
        if not len(ms) or not k.any():
            continue
        p90,p99 = np.percentile(ms,[90,99])
        print(f'{start:2}-{end:2}s   {1000/ms.mean():5.2f} {p90:5.1f} {p99:5.1f} {ms.max():5.1f}'
              f' {sum(ms>50):6} {count[k].sum():8} {audio["miss"][k[::4]].sum():8}')
    submitted = submissions(audio,events)
    if submitted is not None:
        mask = (submitted >= go) & (submitted < go+45)
        intervals = np.diff(submitted[mask])*1000
        print('Submission intervals p50/p90/p99/max (ms)',
              np.round(np.percentile(intervals,[50,90,99,100]),3))
    if len(events):
        end = events[:,2].max()/1e6-go
        print(f'Detailed event coverage through Go + {end:.2f} s')
        if end < 45:
            raise ValueError('Less than 45 seconds of stage data')
    for root, stage in np.unique(events[:,:2],axis=0):
        if not root:
            continue
        rows = events[(events[:,0]==root)&(events[:,1]==stage)]
        start, stop, cpu = rows[:,2:].astype(float).T / 1e6
        use = (start>=go)&(start<go+45)
        if not use.any():
            continue
        print(f'{root:X}/{stage:X}  n={use.sum()}  CPU ms/call p50 p99',
              np.round(np.percentile(cpu[use]*1000,[50,99]),3),
              'wall',np.round(np.percentile((stop-start)[use]*1000,[50,99]),3),
              'CPU ms/frame at 9–15, 20–30, 0–45 s',
              [round(float(cpu[(start>=go+l)&(start<go+h)].sum()*1000 /
                           max(1,((ft>=go+l)&(ft<go+h)).sum())),3)
               for l,h in [(9,15),(20,30),(0,45)]])
        if submitted is not None and root == stage:
            # Compare overlap with preceding 10 ms at repeat vs nearby nonrepeat
            # submissions. This measures wall residency, including preemption.
            t = submitted - go
            overlap = np.zeros(len(t))
            for a,b in zip(start-go,stop-go):
                lo,hi = np.searchsorted(t,[a,b+.010])
                s = t[lo:hi]
                overlap[lo:hi] += np.maximum(0,np.minimum(b,s)-np.maximum(a,s-.010))
            pairs = []
            for i in np.flatnonzero((count>0)&(t>=0)&(t<45)):
                dt = abs(t-t[i])
                controls = (dt>.05)&(dt<=1)&(count==0)&(t>=0)&(t<45)
                if controls.any():
                    pairs.append((overlap[i],overlap[controls].mean()))
            if pairs:
                print('  preceding 10 ms overlap at repeats vs controls (ms)',
                      np.round(np.mean(pairs,axis=0)*1000,3), 'pairs',len(pairs))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace',type=Path)
    parser.add_argument('go',type=float)
    args = parser.parse_args()
    report(args.trace,args.go)
