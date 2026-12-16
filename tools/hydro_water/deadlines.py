"""Cross-check FMOD's cursor and mix completions against submitted PCM."""
import argparse
from pathlib import Path
import numpy as np
from report import read_trace, repeats, submissions


def stats(label, values):
    if len(values):
        print(label, 'n', len(values), 'ms p50 p90 p99 max',
              np.round(np.percentile(values, [50, 90, 99, 100]) / 1000, 3))


def deadlines(path, go, seconds):
    _, audio, events = read_trace(path)
    submitted = submissions(audio, events)
    counts = repeats(audio)
    start, stop = int(go*1e6), int((go+seconds)*1e6)
    marker = events[(events[:,0]==0) & (events[:,1]>=3)].astype(np.int64)
    groups = {k: marker[marker[:,1]==k] for k in range(3,11)}
    print('All marker counts', {k:len(g) for k,g in groups.items()})
    if any(len(groups[k])==0 for k in (3,4,5,6,7)):
        raise ValueError('Missing FMOD markers')
    # Only use complete polls. A frame's producer can run multiple times
    # after a single poll if the cursor advanced more than one slot.
    polls = groups[5]
    polls = polls[(polls[:,2]>=start)&(polls[:,2]<stop)]
    cursor = groups[3][np.searchsorted(groups[3][:,2], polls[:,2], side='right')-1]
    config = groups[4][np.searchsorted(groups[4][:,2], polls[:,2], side='right')-1]
    settings = np.unique(np.column_stack((config[:,3:],cursor[:,4])),axis=0)
    print('Block size, slots, ring length', settings)
    if len(settings) != 1:
        raise ValueError('Multiple output configurations')
    block, slots, ring = settings[0]
    if ring != block*slots or not np.array_equal(cursor[:,3]//block % slots,polls[:,3]):
        raise ValueError('Inconsistent cursor and slot records')
    stats('Poll spacing', np.diff(polls[:,2]))
    stats('Read cursor to slot comparison', polls[:,2]-cursor[:,2])
    # Sum absolute cursor motion and compare to the number of blocks
    # produced since the last poll. A multiple of the ring is invisible to
    # the modulo comparison and must be included in the outstanding work.
    if len(polls) < 2 or polls[0,2] > start+100000 or polls[-1,2] < stop-100000:
        raise ValueError('Missing cursor data for requested window')
    position = cursor[:,3]//block
    pending = (polls[:,3]-polls[:,4]) % slots
    completed = np.searchsorted(groups[7][:,2],polls[:,2])
    gap = np.diff(position)-np.diff(completed)-np.diff(pending)
    lost = np.flatnonzero(gap>0)+1
    print('Cursor blocks', position[-1]-position[0], 'completed', completed[-1]-completed[0],
          'gap histogram',np.unique(gap,return_counts=True))
    print('Modulo laps', gap.sum()/slots, 'lost poll count',len(lost))
    # Identify whether each missed lap followed a long mix or the wait
    # between finishing the previous mix and taking the next cursor sample.
    begins, ends = groups[6][:,2],groups[7][:,2]
    selected = begins[(begins>=start)&(begins<stop)]
    finished = ends[np.searchsorted(ends,selected)]
    stats('Production', finished-selected)
    stats('Completion spacing',np.diff(finished))
    stats('Completion to next production',selected[1:]-finished[:-1])
    if len(lost):
        prior = polls[lost-1,2]
        current = polls[lost,2]
        last = ends[np.searchsorted(ends,current)-1]
        stats('Poll spacing at lost polls',current-prior)
        stats('Poll to last completion at lost polls',np.maximum(last-prior,0))
        stats('Last completion or prior poll to lost poll',current-np.maximum(last,prior))
    if all(len(groups[k]) for k in (8,9,10)):
        locks = [groups[k][:,2][np.searchsorted(groups[k][:,2],selected)] for k in (8,9,10)]
        good = (locks[0]<=locks[1]) & (locks[1]<=locks[2]) & (locks[2]<=finished)
        stats('Lock 1',(locks[1]-locks[0])[good])
        stats('Lock 2',(locks[2]-locks[1])[good])
        stats('Locks acquired to finish',(finished-locks[2])[good])
        if len(lost):
            p = np.searchsorted(polls[:,2],selected)
            before_loss = good & np.isin(p,lost)
            stats('Combined locks before lost polls',(locks[2]-locks[0])[before_loss])
            stats('Post-lock production before lost polls',(finished-locks[2])[before_loss])
    repeated = submitted[(counts>0)&(submitted>=go)&(submitted<go+seconds)]*1e6
    print('Submitted repeat onsets',len(repeated))
    if len(lost) and len(repeated):
        lag = polls[lost,2,None]-repeated
        nearest = np.argmin(abs(lag),axis=0)
        diff = lag[nearest,np.arange(len(repeated))]
        print('Nearest lost poll minus submission (ms) p10 p50 p90',
              np.round(np.percentile(diff,[10,50,90])/1000,3))
        print('Onsets within one block of a lost poll',np.count_nonzero(abs(diff)<=block*1e6/48000))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace',type=Path)
    parser.add_argument('go',type=float)
    parser.add_argument('--offset', type=float, default=0, help='Start in seconds after Go')
    parser.add_argument('--seconds',type=float,default=45)
    args = parser.parse_args()
    deadlines(args.trace,args.go+args.offset,args.seconds)
