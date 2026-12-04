"""Compare the current Natural Calibrated CPU path with persistent WebGPU."""
import argparse
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from statistics import median
import tempfile
from time import perf_counter, sleep
from unittest.mock import patch

import av
import numpy as np

from ashenmere_ascii import studio_engine as engine
from ashenmere_ascii.workspace import sharp_size
from ashenmere_ascii.studio_engine import Renderer, Settings, Source, export
from ashenmere_ascii.studio_gpu import Compositor

BACKGROUNDS = [('#000000', False, 'black'), ('#a23c7f', False, 'color'),
               ('#000000', True, 'alpha')]


def ms(start):
    return (perf_counter() - start) * 1000


def metrics(values):
    return '/'.join(f'{v:.2f}' for v in (median(values), min(values), max(values)))


def report(label, values, unit='ms'):
    cpu, gpu = values
    gain = (1 - median(gpu) / median(cpu)) * 100
    print(f'{label}: CPU {metrics(cpu)} GPU {metrics(gpu)} {unit} '
          f'({gain:+.1f}% less time, median/min/max, n={len(cpu)})', flush=True)


def compare_pixels(gpu, photo, video, count):
    inputs = [(label, path) for label, path in [('photo', photo), ('video', video)] if path]
    for label, path in inputs or [('synthetic', None)]:
        source = Source(path=path) if path else None
        rng = np.random.default_rng(12)
        try:
            frame = (source.frame(0) if source else
                     rng.integers(0, 256, (360, 640, 3), dtype=np.uint8))
            dims = (source.original_size or frame.shape[1::-1]) if source else (1920, 1080)
            sizes = [('720p', (1280, 720)), ('FHD', (1920, 1080)),
                     ('Auto', sharp_size(*dims, Settings().columns)), ('4K', (3840, 2160))]
            for name, (w, h) in sizes:
                for bg, alpha, mode in BACKGROUNDS:
                    renderer = Renderer(Settings(width=w, height=h, background=bg, transparent=alpha))
                    values = [], []
                    stages = []
                    for compositor in (None, gpu):
                        # Warm pipeline, atlas and CPU caches outside samples.
                        if source:
                            frame = source.frame(0)
                        renderer.compositor = compositor
                        renderer.render(frame)
                    for i in range(count):
                        position = (source.duration * (i + 1) / (count + 1)
                                    if source and source.duration else 0)
                        if source:
                            frame = source.frame(position)
                        else:
                            frame = rng.integers(0, 256, (360, 640, 3), dtype=np.uint8)
                        images = [None, None]
                        for hardware in (i % 2, 1 - i % 2):
                            renderer.compositor = gpu if hardware else None
                            start = perf_counter()
                            images[hardware] = renderer.render(frame)
                            values[hardware].append(ms(start))
                            if hardware:
                                stages.append(gpu.stages)
                        a, b = images
                        if (a.mode, a.size, a.tobytes()) != (b.mode, b.size, b.tobytes()):
                            raise AssertionError(f'{label} {name} {mode}: pixel mismatch')
                    report(f'render {label} {name} {w}x{h} {mode}', values)
                    print(f'  {count} exact matches. GPU upload, dispatch/readback, copy, resize (ms):',
                          '/'.join(f'{median(v):.2f}' for v in zip(*stages)), flush=True)
        finally:
            if source:
                source.close()


def compare_preview(gpu, photo, video, count):
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    from ashenmere_ascii import qt_studio

    app = QGuiApplication.instance() or QGuiApplication([])
    app.setQuitOnLastWindowClosed(False)
    qml, bridge = qt_studio.load_window()
    session = bridge.session
    instrument = {}
    original = session.renderer.render_preview
    qt_image = qt_studio.qt_image
    cpu_paint = Renderer.paint

    def worker(*args):
        start = perf_counter()
        result = original(*args)
        instrument['worker'] = ms(start)
        return result

    def measured_image(image):
        start = perf_counter()
        result = qt_image(image)
        instrument['QImage'] = ms(start)
        return result

    def until(predicate):
        deadline = perf_counter() + 10
        while perf_counter() < deadline:
            app.processEvents()
            if predicate():
                return
            sleep(.001)
        raise RuntimeError(f'Qt preview timed out: {session.status}; {session.warning}')

    def draw(action):
        old = session.image
        start = perf_counter()
        action()
        until(lambda: session.image is not None and session.image is not old and session.preview_job is None)
        return ms(start), instrument['worker'], instrument['QImage']

    try:
        roots = qml.rootObjects()
        if not roots:
            raise RuntimeError('Could not load the Qt Quick workspace')
        roots[0].resize(1280, 800)
        until(roots[0].isExposed)
        with (patch.object(qt_studio, 'qt_image', measured_image),
              patch.object(session.renderer, 'render_preview', worker)):
            for label, path in [('photo', photo), ('video', video)]:
                if not path:
                    continue
                bridge.select('canvas', 'Auto (sharp)')
                draw(lambda: bridge.openMedia(QUrl.fromLocalFile(str(path.resolve()))))
                auto = session.get_settings()
                width, height = session.viewport
                print(f'Qt Quick {label}: viewport {width}x{height}, '
                      f'Fit, Auto {auto.width}x{auto.height}', flush=True)
                for name, w, h in [('720p', 1280, 720), ('FHD', 1920, 1080),
                                   ('Auto', auto.width, auto.height), ('4K', 3840, 2160)]:
                    for bg, alpha, mode in BACKGROUNDS:
                        settings = replace(auto, width=w, height=h, background=bg, transparent=alpha)
                        bridge.select('canvas', 'Custom')
                        session.apply(settings)
                        values = [[], []]
                        for round_index in range(2):
                            for hardware in (round_index, 1 - round_index):
                                with patch.object(Renderer, 'paint',
                                                  (lambda _, *args: gpu(*args)) if hardware else cpu_paint):
                                    draw(session.refresh)
                                    for i in range(count):
                                        if label == 'video':
                                            position = (i + 1) * float(session.source.duration) / (count + 1)
                                            values[hardware].append(draw(lambda: bridge.seek(position)))
                                        else:
                                            values[hardware].append(draw(session.refresh))
                        report(f'Qt preview {label} {name} {mode}', [[sample[0] for sample in series]
                                                                   for series in values])
                        print('  CPU/GPU worker, QImage conversion (median ms):',
                              ' | '.join('/'.join(f'{median(v):.2f}' for v in list(zip(*series))[1:])
                                         for series in values), flush=True)
    finally:
        bridge.shutdown()
        until(lambda: not bridge.timer.isActive())
        qml.deleteLater()
        app.processEvents()


def decoded_signature(path):
    digest = sha256()
    with av.open(str(path)) as container:
        audio = [(s.codec_context.name, s.duration, s.time_base) for s in container.streams.audio]
        if not audio:
            raise AssertionError('test video must export with audio')
        count = 0
        container.streams.video[0].codec_context.thread_count = 2
        for frame in container.decode(video=0):
            digest.update(str((frame.pts, frame.time_base)).encode())
            digest.update(frame.to_ndarray(format='rgb24'))
            count += 1
        if not count:
            raise AssertionError('empty video stream')
    sound = sha256()
    with av.open(str(path)) as container:
        for packet in container.demux(audio=0):
            if packet.size:
                sound.update(str((packet.pts, packet.duration, packet.time_base)).encode())
                sound.update(packet)
    return count, digest.digest(), audio, sound.digest()


def compare_export(gpu, video, repeats, seconds, case_names, encoders, adaptive):
    cpu_paint = Renderer.paint
    source = Source(path=video)
    try:
        auto = sharp_size(*source.frame(0).shape[1::-1], Settings().columns)
    finally:
        source.close()
    cases = [('720p black', (1280, 720), BACKGROUNDS[0]),
             ('FHD black', (1920, 1080), BACKGROUNDS[0]),
             ('FHD color', (1920, 1080), BACKGROUNDS[1]),
             ('Auto alpha', auto, BACKGROUNDS[2]),
             ('4K color', (3840, 2160), BACKGROUNDS[1])]
    if case_names:
        cases = [case for case in cases if case[0] in case_names]
        if len(cases) != len(set(case_names)):
            raise ValueError(f'Unknown export case in {case_names}')
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for name, (w, h), (bg, alpha, _) in cases:
            for nvenc in encoders:
                expected = 'NVIDIA NVENC' if nvenc else 'CPU / libx264'
                settings = Settings(width=w, height=h, background=bg, transparent=alpha,
                                    seconds=seconds, fps=None, hardware_encode=nvenc)
                values = [[], []]
                render_times = [[], []]
                disk_peak = 0
                t0 = perf_counter()
                for i in range(repeats):
                    signatures = []
                    for hardware in (i % 2, 1 - i % 2):
                        elapsed = 0.

                        def timed(renderer, *args):
                            nonlocal elapsed
                            start = perf_counter()
                            result = gpu(*args) if hardware else cpu_paint(renderer, *args)
                            elapsed += ms(start)
                            return result

                        output = folder / 'export.mp4'
                        statuses = []

                        def progress(*_):
                            nonlocal disk_peak
                            disk_peak = max(disk_peak, sum(f.stat().st_size for f in folder.rglob('*')
                                                          if f.is_file()))

                        if adaptive and hardware:
                            start = perf_counter()
                            export(output, 'Media', video, settings, 'mp4',
                                   progress=progress, status=statuses.append)
                            values[hardware].append(ms(start))
                            if 'ASCII rendering: WebGPU' not in statuses or 'ASCII rendering: CPU fallback' in statuses:
                                raise RuntimeError(f'{name}: WebGPU was not used throughout: {statuses}')
                        else:
                            with (patch.object(Renderer, 'paint', timed),
                                  patch.object(engine, 'should_accelerate', return_value=False)):
                                start = perf_counter()
                                export(output, 'Media', video, settings, 'mp4',
                                       progress=progress, status=statuses.append)
                                values[hardware].append(ms(start))
                        progress()
                        render_times[hardware].append(elapsed)
                        if statuses[-1] != 'Encoded with ' + expected:
                            raise RuntimeError(f'{expected}: {statuses}')
                        signatures.append(decoded_signature(output))
                        output.unlink()
                    if signatures[0] != signatures[1]:
                        raise AssertionError(f'{name} {expected}: decoded pixels or timing differ')
                report(f'MP4 {name} {expected}', values)
                if not adaptive:
                    print(f'  compose CPU/GPU {median(render_times[0]):.1f}/{median(render_times[1]):.1f} ms', flush=True)
                print(f'  {signatures[0][0]} exact decoded frames and audio packets, sampled output/scratch '
                      f'{disk_peak / 2**20:.1f} MiB ({ms(t0) / 1000:.1f} s with verification)', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('media', nargs='?', type=Path, help='optional video')
    parser.add_argument('--photo', type=Path)
    parser.add_argument('--frames', type=int, default=8)
    parser.add_argument('--seconds', type=float, default=2)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--export', action='store_true')
    parser.add_argument('--export-case', action='append', default=[])
    parser.add_argument('--encoder', choices=('both', 'software', 'hardware'), default='both')
    parser.add_argument('--adaptive', action='store_true', help='time automatic selection and device startup in each MP4 export')
    parser.add_argument('--skip-render', action='store_true')
    args = parser.parse_args()
    if not (2 <= args.frames <= 30 and 2 <= args.repeats <= 6 and .5 <= args.seconds <= 10):
        parser.error('frames 2–30, repeats 2–6, seconds 0.5–10')
    if (args.preview and not (args.photo or args.media)) or (args.export and not args.media):
        parser.error('supply a photo or a video for preview and a video with audio for export')
    if args.adaptive and not (args.export and args.export_case):
        parser.error('--adaptive needs --export and a qualified --export-case')
    needs_gpu = not args.skip_render or args.preview or (args.export and not args.adaptive)
    gpu = Compositor() if needs_gpu else None
    if gpu:
        gpu.linear = True
        print('Adapter:', gpu.device.adapter.info, flush=True)
    try:
        if not args.skip_render:
            compare_pixels(gpu, args.photo, args.media, args.frames)
        if args.preview:
            compare_preview(gpu, args.photo, args.media, args.frames)
        if args.export:
            encoders = {'both': (False, True), 'software': (False,), 'hardware': (True,)}
            compare_export(gpu, args.media, args.repeats, args.seconds, args.export_case,
                           encoders[args.encoder], args.adaptive)
    finally:
        if gpu:
            print(f'Peak explicit GPU buffers: {gpu.peak_buffer_bytes / 2**20:.1f} MiB', flush=True)
            gpu.close()


if __name__ == '__main__':
    main()
