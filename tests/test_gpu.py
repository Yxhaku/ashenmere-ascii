"""WebGPU parity tests. Run explicitly in .runtime/gpu on a hardware adapter."""
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from ashenmere_ascii import studio_engine as engine
from ashenmere_ascii import studio_gpu
from ashenmere_ascii.studio_raster import compose
from tests.test_sharp_baseline import (
    MANIFEST,
    PUBLIC_MANIFEST,
    HistoricalRenderer,
    digest,
    has_recorded_font_and_freetype,
    public_fixture_rgb,
)
from tests.test_cfr import make_video
from tests.test_ui import close_studio


class GPUFallback(unittest.TestCase):
    def test_missing_dependency_and_initialization_failure(self):
        args = self.input()
        expected = compose(*args)
        for error in (ImportError('wgpu absent'), RuntimeError('no adapter'),
                      MemoryError('allocation denied')):
            with self.subTest(error=error), patch.object(studio_gpu, 'Compositor', side_effect=error) as open_gpu:
                backend = studio_gpu.ExportCompositor(lambda: False, Mock())
                self.assertEqual(backend(*args), expected)
                self.assertEqual(backend(*args), expected)
                self.assertLessEqual(open_gpu.call_count, 1)

    @unittest.skipUnless(find_spec('wgpu'), 'Optional WebGPU environment is unavailable')
    def test_late_device_loss_falls_back_without_retrying(self):
        args = self.input()
        expected = compose(*args)
        gpu = Mock(side_effect=[expected, expected, RuntimeError('device was lost')])
        status = Mock()
        with (patch.object(studio_gpu, 'Compositor', return_value=gpu),
              patch.object(studio_gpu, 'perf_counter_ns', side_effect=[0, 35_000_000,
                                                                      40_000_000, 50_000_000])):
            backend = studio_gpu.ExportCompositor(lambda: False, status)
            for _ in range(4):
                self.assertEqual(backend(*args), expected)
            backend.close()
        self.assertEqual(gpu.call_count, 3)
        gpu.close.assert_called_once()
        self.assertEqual([call.args[0] for call in status.call_args_list],
                         ['ASCII rendering: WebGPU', 'ASCII rendering: CPU fallback'])

    @unittest.skipUnless(find_spec('wgpu'), 'Optional WebGPU environment is unavailable')
    def test_cancel_propagates_instead_of_using_cpu(self):
        cancel = Event()

        def interrupt(*_):
            cancel.set()
            raise InterruptedError('cancelled in readback')

        gpu = Mock(side_effect=interrupt)
        with (patch.object(studio_gpu, 'Compositor', return_value=gpu),
              patch.object(studio_gpu, 'compose') as cpu):
            backend = studio_gpu.ExportCompositor(cancel.is_set, Mock())
            try:
                with self.assertRaises(InterruptedError):
                    backend(*self.input())
                cpu.assert_not_called()
            finally:
                backend.close()
        gpu.close.assert_called_once()

    @unittest.skipUnless(find_spec('wgpu'), 'Optional WebGPU environment is unavailable')
    def test_switch_source_then_close_during_gpu_export(self):
        import tkinter as tk
        from ashenmere_ascii.studio import Studio

        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest('No graphical display')
        app = Studio(root)
        entered = Event()
        gpu = Mock()

        def open_gpu(cancel):
            def dispatch(*_):
                entered.set()
                deadline = monotonic() + 4
                while monotonic() < deadline:
                    engine.check_cancel(cancel)
                    sleep(.01)
                raise TimeoutError('test did not cancel the dispatch')
            gpu.side_effect = dispatch
            return gpu

        def until(test):
            deadline = monotonic() + 4
            while monotonic() < deadline:
                root.update()
                if test():
                    return
                sleep(.01)
            self.fail(app.status.get())

        closed = False
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source, next_source = folder / 'source.mp4', folder / 'new.png'
            output = folder / 'output.mp4'
            with (patch.object(studio_gpu, 'Compositor', side_effect=open_gpu),
                  patch.object(engine, 'should_accelerate', return_value=True),
                  patch('ashenmere_ascii.studio.filedialog.asksaveasfilename', return_value=str(output)),
                  patch('ashenmere_ascii.studio.messagebox.askyesno', return_value=True)):
                try:
                    make_video(source, 24, 12)
                    Image.new('RGB', (64, 40), 'blue').save(next_source)
                    output.write_bytes(b'prior export')
                    app.request_source('Media', str(source))
                    until(lambda: app.source is not None and app.photo is not None)
                    app.start_export(override='mp4')
                    task = app.worker
                    until(entered.is_set)
                    app.request_source('Media', str(next_source))
                    until(lambda: app.path == str(next_source) and app.preview_job is None)
                    self.assertTrue(task.is_alive())
                    self.assertFalse(gpu.close.called)
                    close_studio(app)
                    closed = True
                    self.assertFalse(task.is_alive())
                    gpu.close.assert_called_once()
                    self.assertEqual(output.read_bytes(), b'prior export')
                    self.assertEqual(set(folder.iterdir()), {source, next_source, output})
                finally:
                    if not closed:
                        close_studio(app)

    @staticmethod
    def input():
        return (np.full((1, 8, 8), 255, np.uint8), np.zeros((1, 1), np.int32),
                np.array([[[255, 41, 19]]], np.uint8), np.array([[True]]),
                np.array([31, 42, 53], np.uint8), False, (8, 8))


@unittest.skipUnless(find_spec('wgpu'), 'Optional WebGPU test environment is unavailable')
class WebGPUParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.gpu = studio_gpu.Compositor()
        except RuntimeError as exc:
            if str(exc) == 'No hardware WebGPU adapter' or str(exc).startswith('Request adapter failed ('):
                raise unittest.SkipTest(str(exc)) from exc
            raise
        cls.addClassCleanup(cls.gpu.close)

    def test_sharp_default_pixels_ascii_and_fit(self):
        from tests.test_sharp_baseline import SharpDefaultBaseline

        fixture = SharpDefaultBaseline()
        for case in MANIFEST['cases']:
            with self.subTest(case=case['input']):
                renderer, rgb = fixture.load_case(case)
                size = 203, 119
                cpu = renderer.preview(rgb, size, lambda: False)
                with patch.object(engine, 'compose', self.gpu):
                    export = renderer.render(rgb)
                    preview = renderer.preview(rgb, size, lambda: False)
                    text = renderer.text(rgb).encode('utf-8')
                self.assertEqual(export.mode, case['image_mode'])
                self.assertEqual(digest(export.tobytes()), case['sha256']['pixels_u8'])
                self.assertEqual(digest(text), case['sha256']['txt_utf8'])
                self.assertEqual((preview.mode, preview.size, preview.tobytes()),
                                 (cpu.mode, cpu.size, cpu.tobytes()))

    def test_public_synthetic_pixels_ascii_and_fit(self):
        exact_font = has_recorded_font_and_freetype(PUBLIC_MANIFEST['environment'])
        for case in PUBLIC_MANIFEST['cases']:
            with self.subTest(case=case['input']):
                rgb = public_fixture_rgb(self, case)
                renderer = HistoricalRenderer(engine.Settings(**case['settings']))
                size = 203, 119
                cpu_export = renderer.render(rgb)
                cpu_preview = renderer.preview(rgb, size, lambda: False)
                with patch.object(engine, 'compose', self.gpu):
                    export = renderer.render(rgb)
                    preview = renderer.preview(rgb, size, lambda: False)
                    text = renderer.text(rgb).encode('utf-8')
                self.assertEqual(export.mode, case['image_mode'])
                self.assertEqual((export.mode, export.size, export.tobytes()),
                                 (cpu_export.mode, cpu_export.size, cpu_export.tobytes()))
                self.assertEqual((preview.mode, preview.size, preview.tobytes()),
                                 (cpu_preview.mode, cpu_preview.size, cpu_preview.tobytes()))
                self.assertEqual(digest(text), case['sharp_default']['txt_utf8'])
                if exact_font:
                    self.assertEqual(digest(export.tobytes()), case['sharp_default']['pixels_u8'])

    def test_reused_buffers_with_new_atlas_mode_and_geometry(self):
        rng = np.random.default_rng(827)
        first = None
        for shape, mask_shape in [((11, 17), (128, 9, 7)), ((11, 17), (128, 9, 7)),
                                  ((13, 19), (128, 9, 7))]:
            masks = rng.integers(0, 256, mask_shape, dtype=np.uint8)
            ids = rng.integers(0, 128, shape, dtype=np.int32)
            ids[0, 0] = 127
            colors = np.broadcast_to(np.array([255, 48, 172], np.uint8), (*shape, 3))
            active = rng.random(shape) < .5
            active[0, 0] = True
            for transparent in (True, False):
                for background in ([0, 0, 0], [255, 127, 3]):
                    args = masks, ids, colors, active, background, transparent, (147, 102)
                    expected = compose(*args)
                    actual = self.gpu(*args)
                    pixels = expected.tobytes()
                    self.assertEqual((actual.mode, actual.size, actual.tobytes()),
                                     (expected.mode, expected.size, pixels))
                    first = first or (actual, pixels)
        self.assertEqual(first[0].tobytes(), first[1])
