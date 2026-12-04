"""Measure the CPU compositor against the pixel reference used in raster tests.
Usage: python -m tools.benchmark input.mp4 [--frames 20]
The reported render time includes cell selection and final image scaling, not I/O.
"""
import argparse, statistics, time
from dataclasses import replace
import numpy as np
from ashenmere_ascii.studio_engine import Renderer, Settings, Source
from tests.test_raster import reference


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source'); parser.add_argument('--frames',type=int,default=20)
    args=parser.parse_args()
    if not 1<=args.frames<=100: parser.error('--frames must be 1–100')
    src=Source(path=args.source)
    try:
        frames=[src.frame((src.duration or 0)*i/args.frames).copy() for i in range(args.frames)]
    finally: src.close()
    for width,height in [(720,720),(1920,1080),(3840,2160)]:
        renderer=Renderer(replace(Settings(),width=width,height=height))
        old=[]; new=[]
        reference(renderer,frames[0]); renderer.render(frames[0])
        for i,rgb in enumerate(frames):
            funcs=[(reference,old),(lambda r,a:r.render(a),new)]
            if i%2: funcs.reverse()
            outputs=[]
            for fn,series in funcs:
                t=time.perf_counter(); outputs.append(fn(renderer,rgb)); series.append(time.perf_counter()-t)
            np.testing.assert_array_equal(np.asarray(outputs[0]),np.asarray(outputs[1]))
        a,b=statistics.median(old)*1000,statistics.median(new)*1000
        print(f'{width}x{height}: {a:.2f} -> {b:.2f} ms, {a/b:.2f}x; {len(frames)} exact matches',flush=True)

if __name__=='__main__': main()
