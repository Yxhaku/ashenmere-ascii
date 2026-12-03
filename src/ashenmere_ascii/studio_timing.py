"""Rational source and output timing for video and animated images."""
from array import array
from bisect import bisect_left, bisect_right
from collections import OrderedDict
from dataclasses import dataclass
from fractions import Fraction
import math
import subprocess
from tempfile import TemporaryFile
from threading import Lock
import time

import imageio_ffmpeg
from .studio_encoding import stop_process
from .studio_vfr import VideoClock


def rational(value):
    return value if isinstance(value, Fraction) else Fraction(str(value))


def ffmpeg_time(seconds):
    return f'{round(seconds * 1_000_000)}us'


_cfr_cache = OrderedDict()
_cfr_lock = Lock()


def cfr_metadata(path, count, nominal, cancel=lambda:False):
    try:
        stat = path.stat()
        key = (path.resolve(), stat.st_size, stat.st_mtime_ns, count, nominal)
    except OSError:
        return None
    with _cfr_lock:
        if key in _cfr_cache:
            _cfr_cache.move_to_end(key)
            return _cfr_cache[key]
    metadata = _cfr_metadata(key[0], count, nominal, cancel)
    with _cfr_lock:
        _cfr_cache[key] = metadata
        if len(_cfr_cache)>8:
            _cfr_cache.popitem(last=False)
    return metadata


def _cfr_metadata(path, count, nominal, cancel):
    # Stream copy reads timestamps without decoding or changing the source.
    args = [imageio_ffmpeg.get_ffmpeg_exe(), '-nostdin', '-v', 'error', '-copyts', '-i', str(path),
            '-map', '0:V:0', '-c', 'copy', '-copytb', '1', '-frames:v', str(count + 1),
            '-f', 'framecrc', '-']
    try:
        time_base = None
        packets = []
        with TemporaryFile() as output, TemporaryFile() as errors:
            # shortcut: bounded packet scan, use indexed metadata if long sources need exact import.
            deadline = time.monotonic()+15
            proc = subprocess.Popen(args, stdout=output, stderr=errors,
                                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            try:
                while proc.poll() is None:
                    if cancel(): raise InterruptedError('Video scan cancelled.')
                    if time.monotonic()>=deadline: return None
                    time.sleep(.025)
            finally:
                stop_process(proc)
            errors.seek(0)
            if proc.returncode or errors.read(1):
                return None
            output.seek(0)
            for line in output:
                if cancel(): raise InterruptedError('Video scan cancelled.')
                if line.startswith(b'#tb 0:'):
                    time_base = Fraction(line.partition(b':')[2].strip().decode('ascii'))
                elif not line.startswith(b'#'):
                    _, _, pts, duration, *_ = line.split(b',')
                    packets.append((int(pts), int(duration)))
    except InterruptedError:
        raise
    except (OSError, subprocess.TimeoutExpired, ValueError, ZeroDivisionError):
        return None
    if not time_base or len(packets) != count or not packets:
        return None
    packets.sort()
    origin, step = packets[0]
    if step > 0 and all(pts == origin + step*i and duration == step
                        for i, (pts, duration) in enumerate(packets)):
        return 1 / (step * time_base), origin * time_base
    # Coarse container clocks can quantize a declared CFR period to adjacent ticks.
    rate = Fraction(nominal).limit_denominator(1_000_000)
    period = 1 / (rate * time_base)
    durations=(math.floor(period),math.ceil(period))
    if (period.denominator != 1 and period > 1
            and all(2*abs((pts-origin)*period.denominator-i*period.numerator)<=period.denominator
                    and duration in durations
                    for i, (pts, duration) in enumerate(packets))):
        return rate, origin * time_base
    return None


def playback_length(count, loop):
    return 2*count-2 if loop == 'Ping-pong' and count > 2 else count


def frame_index(position, count, fps, loop):
    length = playback_length(count, loop)
    # Compare against the same floating-point frame boundaries exposed to Tk.
    index = max(0, bisect_right(range(length), position, key=lambda i: float(i/fps))-1)
    return index if index < count else 2*count-2-index


@dataclass(frozen=True)
class Timing:
    fps: Fraction
    start: Fraction
    count: int
    loop: str
    clock: VideoClock | None = None
    first: int = 0
    end: Fraction | None = None

    @classmethod
    def variable(cls, clock, fps, start, duration, loop):
        first = clock.index_at(start)
        end = start + duration
        count = bisect_left(clock.pts, clock.tick_at(end)) - first
        return cls(fps, start, count, loop, clock, first, end)

    @property
    def length(self):
        return playback_length(self.count, self.loop)

    @property
    def duration(self):
        if self.end is None:
            return self.length / self.fps
        reverse = self.source_time(self.count-1) - self.source_time(1) if self.length > self.count else 0
        return self.end - self.start + reverse

    def index(self, position):
        if self.end is None:
            return frame_index(position, self.count, self.fps, self.loop)
        j = max(0, bisect_right(range(self.length), position, key=lambda i: float(self.offset(i))) - 1)
        return j if j < self.count else 2*self.count-2-j

    def offset(self, index):
        if self.end is None:
            return index / self.fps
        if index < self.count:
            return self.source_time(index) - self.start
        after = 2*self.count-1-index
        return self.end-self.start + self.source_time(self.count-1)-self.source_time(after)

    def source_time(self, index):
        if self.clock is not None and index:
            return self.clock.time_at(self.first + index)
        return self.start + index / self.fps

    def order(self):
        yield from range(self.count)
        if self.length > self.count:
            yield from range(self.count-2, 0, -1)


class AnimationTiming:
    """Encode delays from the cumulative timeline and use those edges in preview."""

    def __init__(self, source, fmt):
        self.source = source
        self.fps, self.clock, self.loop = source.fps, source.clock, source.loop
        self.indices = array('I')
        self.gif = fmt == 'gif'
        self.edges = array('q', [0]) if self.gif else array('d', [0.])
        self.delays = array('H')
        elapsed = Fraction(0)
        for j, i in enumerate(source.order()):
            edge = source.offset(j+1) if j+1 < source.length else source.duration
            if self.gif:
                target = max(1, math.floor(edge*100 + Fraction(1, 2))) if j+1 == source.length else math.floor(edge*100 + Fraction(1, 2))
                while self.edges[-1] < target:
                    tick = min(target, self.edges[-1]+65535)
                    self.delays.append(tick-self.edges[-1])
                    self.edges.append(tick)
                    self.indices.append(i)
            else:
                wanted = edge-elapsed
                max_den = min(65535, int(65535/wanted)) if wanted > 1 else 65535
                delay = max(Fraction(1,65535), wanted.limit_denominator(max_den))
                self.delays.extend((delay.numerator,delay.denominator))
                # Do not grow the denominator across arbitrarily many source delays.
                elapsed = Fraction(round((elapsed+delay)*10**12),10**12)
                self.edges.append(float(elapsed))
                self.indices.append(i)
        self.count = source.count
        self.length = len(self.indices)
        self.duration = Fraction(self.edges[-1],100) if self.gif else elapsed

    def order(self):
        return iter(self.indices)

    def delay(self, index):
        if self.gif:
            return Fraction(self.delays[index],100)
        return Fraction(self.delays[2*index],self.delays[2*index+1])

    def offset(self, index):
        return Fraction(self.edges[index],100) if self.gif else self.edges[index]

    def index(self, position):
        j = max(0, bisect_right(range(self.length),position,key=lambda i:float(self.offset(i)))-1)
        return self.indices[j]

    def source_time(self, index):
        return self.source.source_time(index)
