"""Presentation-time regressions with distinct decoded frames and real encoders."""
from bisect import bisect_right
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import av
import cv2
import numpy as np

from ashenmere_ascii.workspace import source_timing
from ashenmere_ascii.studio_encoding import Encoder, probe_hardware, software_encoder
from ashenmere_ascii.studio_engine import Renderer, Settings, Source, export, plan_timing
from .test_cfr import ffmpeg


SOURCE_PTS = [Fraction(i, 30) for i in (*range(30), *range(30, 90, 3))]
SOURCE_END = Fraction(44, 15)


def make_vfr(path, delay=0, audio=True, audio_delay=0):
    width, height = 160, 90
    y, x = np.indices((height, width))
    video = bytearray()
    for i in range(90):
        rgb = np.stack(((x*2+i*53) % 256, (y*3+i*71) % 256, ((x ^ y)*3+i*29) % 256), axis=-1)
        video.extend(rgb.astype(np.uint8).tobytes())
    args = ['-y', '-itsoffset', str(delay), '-f', 'rawvideo', '-pix_fmt', 'rgb24',
            '-video_size', '160x90', '-framerate', '30', '-i', 'pipe:0']
    if audio:
        args += ['-itsoffset', str(audio_delay), '-f', 'lavfi', '-i', 'anoisesrc=sample_rate=48000:seed=455:duration=3.6',
                 '-c:a', 'aac', '-b:a', '192k']
    args += ['-vf', "select='lt(n,30)+not(mod(n,3))'", '-fps_mode', 'passthrough',
             '-c:v', 'libx264', '-threads', '2', '-g', '15', '-bf', '3',
             '-pix_fmt', 'yuv420p', '-video_track_timescale', '15360', '-movie_timescale', '15360', str(path)]
    subprocess.run([software_encoder().exe, '-v', 'error', *args], input=video, check=True)


def decoded(path):
    with av.open(path) as media:
        stream = media.streams.video[0]
        frames = [(f.pts*f.time_base, f.duration*f.time_base, f.to_ndarray(format='rgb24'))
                  for f in media.decode(stream)]
        return frames, stream.duration*stream.time_base


def resample(image):
    return cv2.resize(np.asarray(image), (40, 22), interpolation=cv2.INTER_AREA).astype(np.int16)


class VFRTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        cls.source = cls.folder/'uneven.mp4'
        make_vfr(cls.source)
        with av.open(cls.source) as media:
            assert media.streams.video[0].codec_context.has_b_frames
        cls.source_frames, _ = decoded(cls.source)
        assert [t for t, _, _ in cls.source_frames] == SOURCE_PTS
        assert sum(cls.source_frames[-1][:2]) == SOURCE_END
        cls.settings = Settings(width=320,height=180,columns=32,fps=None,seconds=SOURCE_END)
        renderer = Renderer(cls.settings)
        cls.expected = np.array([resample(renderer.render(rgb)) for _, _, rgb in cls.source_frames])

    def assert_video(self, path, pts, end, indices):
        frames, duration = decoded(path)
        self.assertEqual(duration, end)
        self.assertEqual([p for p, _, _ in frames], pts)
        self.assertEqual([d for _, d, _ in frames], [b-a for a,b in zip(pts, pts[1:]+[end])])
        observed = [int(np.argmin(np.abs(self.expected-resample(rgb)).mean(axis=(1, 2, 3))))
                    for _, _, rgb in frames]
        self.assertEqual(observed, indices)

    def assert_audio(self, path, start=Fraction(0), end=SOURCE_END, source=None):
        def pcm(file, position):
            data = ffmpeg('-ss', f'{float(position):.9f}', '-i', file, '-t', '0.15',
                          '-map', '0:a:0', '-ac', '1', '-ar', '22050', '-f', 'f32le', '-')
            return np.frombuffer(data, dtype='<f4')
        with av.open(path) as media:
            audio = media.streams.audio[0]
            self.assertEqual(audio.codec_context.name, 'aac')
            self.assertLessEqual(abs(audio.duration*audio.time_base-end), Fraction(1, 200))
        for position in (Fraction(1, 10), end-Fraction(1, 4)):
            a, b = pcm(source or self.source, start+position), pcm(path, position)
            self.assertEqual(len(a), len(b))
            scores = [np.corrcoef(a[24:-24], b[24+i:len(b)-24+i])[0, 1] for i in range(-24, 25)]
            self.assertLessEqual(abs(int(np.argmax(scores))-24), 1)
            self.assertGreater(max(scores), .95)

    def test_metadata_seek_and_full_cpu(self):
        src = Source(path=self.source)
        try:
            self.assertTrue(src.variable_rate)
            self.assertEqual(source_timing(src), (None, SOURCE_END))
            self.assertEqual(src.count, 50)
            for index in (49, 1, 33, 2, 48):
                np.testing.assert_array_equal(src.frame(SOURCE_PTS[index]), self.source_frames[index][2])
        finally:
            src.close()
        out = export(self.folder/'full-cpu.mp4', 'Media', self.source, self.settings, 'mp4')
        self.assert_video(out, SOURCE_PTS, SOURCE_END, list(range(50)))
        self.assert_audio(out)

    def test_cut_inside_two_frame_holds(self):
        start, end = Fraction(32, 30), Fraction(53, 30)
        s = replace(self.settings, start=start, seconds=end-start)
        out = export(self.folder/'cut.mp4', 'Media', self.source, s, 'mp4')
        indices = list(range(30, 38))
        pts = [0] + [SOURCE_PTS[i]-start for i in indices[1:]]
        self.assert_video(out, pts, end-start, indices)
        self.assert_audio(out, start, end-start)

    def test_manual_cfr_samples_in_presentation_time(self):
        out = export(self.folder/'resampled.mp4', 'Media', self.source,
                     replace(self.settings, fps=30), 'mp4')
        pts = [Fraction(i, 30) for i in range(88)]
        self.assert_video(out, pts, SOURCE_END, [bisect_right(SOURCE_PTS, p)-1 for p in pts])
        self.assert_audio(out)

    def test_delayed_video_uses_video_origin_for_audio(self):
        path = self.folder/'late-video.mp4'
        make_vfr(path, delay=0.3)
        input_frames, _ = decoded(path)
        self.assertEqual(input_frames[0][0], Fraction(3, 10))
        self.assertEqual(sum(input_frames[-1][:2]), SOURCE_END + Fraction(3, 10))
        out = export(self.folder/'late-out.mp4', 'Media', path, self.settings, 'mp4')
        self.assert_video(out, SOURCE_PTS, SOURCE_END, list(range(50)))
        self.assert_audio(out, Fraction(3, 10), source=path)

    def test_delayed_audio_keeps_its_offset(self):
        path = self.folder/'late-audio.mp4'
        make_vfr(path, audio_delay=0.3)
        out = export(self.folder/'late-audio-out.mp4', 'Media', path, self.settings, 'mp4')
        self.assert_video(out, SOURCE_PTS, SOURCE_END, list(range(50)))
        with av.open(path) as original, av.open(out) as exported:
            a, b = original.streams.audio[0], exported.streams.audio[0]
            self.assertGreater(b.start_time*b.time_base, Fraction(1, 4))
            # The new AAC stream can advertise an extra priming packet.
            self.assertLess(abs(a.start_time*a.time_base-b.start_time*b.time_base), Fraction(1, 40))
        a, b = (np.frombuffer(ffmpeg('-ss', '0.6', '-i', p, '-t', '0.2',
                                     '-map', '0:a:0', '-ac', '1', '-ar', '22050', '-f', 'f32le', '-'),
                               dtype='<f4') for p in (path, out))
        self.assertGreater(np.corrcoef(a, b)[0, 1], .95)

    def test_real_nvenc_with_audio(self):
        hardware = probe_hardware(320, 180, Fraction(375, 22))
        if hardware is None or hardware.codec != 'h264_nvenc':
            self.skipTest('working NVIDIA NVENC unavailable')
        status = []
        out = export(self.folder/'nvenc.mp4', 'Media', self.source,
                     replace(self.settings, hardware_encode=True), 'mp4', status=status.append)
        self.assertEqual(status[-1], 'Encoded with NVIDIA NVENC')
        self.assert_video(out, SOURCE_PTS, SOURCE_END, list(range(50)))
        self.assert_audio(out)

    def test_hardware_fallback_preserves_timestamps(self):
        bad = Encoder(software_encoder().exe,'invalid_encoder',(), 'Broken GPU')
        status = []
        with patch('ashenmere_ascii.studio_engine.probe_hardware', return_value=bad):
            out = export(self.folder/'fallback.mp4', 'Media', self.source,
                         replace(self.settings, hardware_encode=True), 'mp4', status=status.append)
        self.assertIn('Hardware encoding failed · restarting on CPU', status)
        self.assertEqual(status[-1], 'Encoded with CPU / libx264')
        self.assert_video(out, SOURCE_PTS, SOURCE_END, list(range(50)))
        self.assert_audio(out)

    def test_ping_pong_and_cancel(self):
        s = replace(self.settings, start=1, seconds=Fraction(2, 5), loop='Ping-pong')
        src = Source(path=self.source)
        try:
            plan = plan_timing(src, s)
            self.assertEqual([plan.index(float(plan.offset(i))) for i in range(plan.length)],
                             [0, 1, 2, 3, 2, 1])
        finally:
            src.close()
        out = export(self.folder/'reverse.mp4', 'Media', self.source, s, 'mp4')
        self.assert_video(out, [Fraction(i,10) for i in range(6)], Fraction(3,5), [30,31,32,33,32,31])
        with av.open(out) as media:
            self.assertFalse(media.streams.audio)
        cancelled = self.folder/'cancel.mp4'
        cancelled.write_bytes(b'previous export')
        previous_files = set(self.folder.iterdir())
        progress = []
        with self.assertRaises(InterruptedError):
            export(cancelled, 'Media', self.source, self.settings, 'mp4',
                   progress=lambda i,_: progress.append(i), cancel=lambda: len(progress)>=5)
        self.assertEqual(cancelled.read_bytes(), b'previous export')
        self.assertEqual(set(self.folder.iterdir()), previous_files)

    def test_cold_timestamp_scan_can_be_cancelled(self):
        path = self.folder/'cold.mp4'
        path.write_bytes(self.source.read_bytes())
        checks = iter([False]*6 + [True])
        with self.assertRaises(InterruptedError):
            Source(path=path, cancel=lambda: next(checks, True))
        src = Source(path=path)
        try:
            self.assertTrue(src.variable_rate)
            self.assertEqual(src.count, 50)
        finally:
            src.close()
