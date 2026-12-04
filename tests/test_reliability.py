"""Regressions for preview priority, automatic sizing and export cancellation."""
from dataclasses import replace
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from ashenmere_ascii import session as media_session
from ashenmere_ascii import studio_engine as engine
from ashenmere_ascii.workspace import sharp_size
from ashenmere_ascii.studio_encoding import Encoder, probe_hardware
from ashenmere_ascii.studio_engine import Settings, Source, export
from .session_support import open_session, poll_until
from .test_cfr import make_video
from .test_vfr import make_vfr


class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.source=self.folder/'still.png'
        Image.new('RGB',(32,32),'orange').save(self.source)
        self.target=self.folder/'existing.mp4'
        self.target.write_bytes(b'original')
        self.settings=Settings(width=640,height=480,columns=60,fps=20,seconds=.25)

    def assert_clean(self, before):
        self.assertEqual(self.target.read_bytes(),b'original')
        self.assertEqual(set(self.folder.iterdir()),before)

    def sleeper(self, **kwargs):
        return subprocess.Popen([sys._base_executable,'-c','import time; time.sleep(20)'],
                                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),**kwargs)

    def test_cutoff_for_blocked_cfr_hardware_and_cpu_retry(self):
        for mode in ('cpu','hardware','cancel-before-fallback','cancel-during-fallback'):
            with self.subTest(mode=mode):
                cancel,blocked=Event(),Event()
                children=[]
                errors=[]
                phases=[]
                before=set(self.folder.iterdir())
                hardware=Encoder(sys._base_executable,'h264_nvenc',(),'NVIDIA NVENC')
                def start(*args,**kwargs):
                    if 'fallback' in mode and not children:
                        proc=subprocess.Popen([sys._base_executable,'-c','raise SystemExit(1)'],
                                              stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,
                                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                    else:
                        proc=self.sleeper(stdin=subprocess.PIPE)
                        blocked.set()
                    children.append(proc)
                    return proc

                def status(msg):
                    phases.append(msg)
                    if 'restarting' in msg and mode=='cancel-before-fallback':
                        cancel.set()
                        blocked.set()

                def work():
                    try:
                        export(self.target,'Media',self.source,replace(self.settings,hardware_encode=mode!='cpu'),
                               'mp4',cancel=cancel.is_set,status=status)
                    except Exception as exc:
                        errors.append(exc)

                with patch.object(engine,'ffmpeg_process',side_effect=start), patch.object(engine,'probe_hardware',return_value=hardware):
                    task=Thread(target=work)
                    task.start()
                    try:
                        self.assertTrue(blocked.wait(3),phases)
                        time.sleep(.08)
                        cancel.set()
                        task.join(1.5)
                        self.assertFalse(task.is_alive(),phases)
                        self.assertEqual(len(errors),1)
                        self.assertIsInstance(errors[0],InterruptedError)
                        self.assertEqual(len(children),2 if mode=='cancel-during-fallback' else 1)
                        self.assertTrue(all(p.poll() is not None and p.stdin.closed for p in children))
                    finally:
                        cancel.set()
                        for p in children:
                            if p.poll() is None: p.kill()
                            p.wait(timeout=3)
                        task.join(3)
                self.assert_clean(before)

    def test_cancel_real_nvenc_when_available(self):
        video=self.folder/'nvenc.mp4'
        make_video(video,20,12)
        encoder=probe_hardware(self.settings.width,self.settings.height,self.settings.fps)
        if encoder is None or encoder.codec!='h264_nvenc':
            self.skipTest('No working NVIDIA NVENC')
        cancel=Event()
        children=[]
        before=set(self.folder.iterdir())
        real_start=engine.ffmpeg_process
        def start(*args,**kwargs):
            proc=real_start(*args,**kwargs)
            children.append(proc)
            return proc
        def progress(*_):
            self.assertIsNone(children[0].poll())
            cancel.set()
        with (patch.object(engine,'probe_hardware',return_value=encoder),
              patch.object(engine,'ffmpeg_process',side_effect=start), self.assertRaises(InterruptedError)):
            export(self.target,'Media',video,replace(self.settings,hardware_encode=True),
                   'mp4',progress,cancel.is_set)
        self.assertEqual(len(children),1)
        self.assertIsNotNone(children[0].returncode)
        self.assertTrue(children[0].stdin.closed)
        self.assert_clean(before)

    def test_cancel_render_and_animation_writer(self):
        from .test_animation import source_file
        source,_=source_file(self.folder,'apng')
        render=engine.Renderer.render
        for fmt in ('gif','apng','mp4'):
            for phase in ('render','written'):
                cancel=Event()
                before=set(self.folder.iterdir())
                def rasterizer(renderer,rgb):
                    if phase=='render': cancel.set()
                    return render(renderer,rgb)
                def progress(*_):
                    if phase=='written': cancel.set()
                with (self.subTest(fmt=fmt,phase=phase), patch.object(engine.Renderer,'render',rasterizer),
                      self.assertRaises(InterruptedError)):
                    export(self.target,'Media',source,self.settings,fmt,progress,cancel.is_set)
                self.assert_clean(before)

    def test_cancel_during_audio_and_mux(self):
        cfr=self.folder/'sound.mp4'
        make_video(cfr,20,12,audio=True)
        audio_launched, cancel=Event(),Event()
        children=[]
        def start(args, log, **kwargs):
            if '-c:a' in args:
                child=self.sleeper()
                audio_launched.set()
            else:
                child=real_start(args,log,**kwargs)
            children.append(child)
            return child
        def cancel_when_audio():
            if audio_launched.wait(3): cancel.set()
        real_start=engine.ffmpeg_process
        before=set(self.folder.iterdir())
        with patch.object(engine,'ffmpeg_process',side_effect=start):
            monitor=Thread(target=cancel_when_audio)
            monitor.start()
            try:
                with self.assertRaises(InterruptedError):
                    export(self.target,'Media',cfr,self.settings,'mp4',cancel=cancel.is_set)
            finally: monitor.join(4)
        self.assertTrue(audio_launched.is_set())
        self.assertTrue(all(p.poll() is not None for p in children))
        self.assert_clean(before)

        vfr=self.folder/'variable.mp4'
        make_vfr(vfr)
        checks=0
        muxing=False
        def status(value):
            nonlocal muxing
            muxing=value=='Writing video timestamps…'
        def during_mux():
            nonlocal checks
            if muxing: checks+=1
            return checks>=4
        before=set(self.folder.iterdir())
        with self.assertRaises(InterruptedError):
            export(self.target,'Media',vfr,replace(self.settings,fps=None,seconds=1),
                   'mp4',status=status,cancel=during_mux)
        self.assertEqual(checks,4)
        self.assert_clean(before)

    def test_close_while_child_is_blocked(self):
        session = open_session(self)
        session.request_source(str(self.source))
        poll_until(session, lambda: session.source is not None)
        session.format = 'MP4'
        session.refresh()
        children=[]
        def launch(*args,**kwargs):
            p=self.sleeper(stdin=subprocess.PIPE)
            children.append(p)
            return p
        before=set(self.folder.iterdir())
        with patch.object(engine, 'ffmpeg_process', side_effect=launch):
            session.start_export(self.target)
            try:
                poll_until(session, lambda: bool(children))
                task = session.worker
                session.close()
                poll_until(session, session.finish_close)
                self.assertFalse(task.is_alive())
                self.assertTrue(session.export_cancel.is_set())
                self.assertTrue(children[0].stdin.closed)
            finally:
                for p in children:
                    if p.poll() is None: p.kill()
                    p.wait(timeout=3)
        self.assert_clean(before)

    def test_auto_sharp_panoramas_small_canvases_and_tall_crop(self):
        for w,h,columns,ratio in [(300,500,200,.7),(4096,80,400,1),(1,1,20,.35),
                                  (4096,1,300,.7),(100,1000,160,.7),(100,1000,200,.4)]:
            a,b=sharp_size(w,h,columns,ratio)
            self.assertLessEqual(max(a,b),4096)
            self.assertLessEqual(abs(a*h-b*w),max(w,h))
            replace(self.settings,width=a,height=b,columns=columns,font_ratio=ratio).validate()
        self.assertEqual(sharp_size(2050,4096,400,.35),(1822,3640))
        replace(self.settings,width=1822,height=3640,columns=400,font_ratio=.35).validate()
        session = open_session(self)
        portrait = self.folder / 'tall.png'
        Image.new('RGB', (100, 1000), 'white').save(portrait)
        session.request_source(str(portrait))
        poll_until(session, lambda: session.crop_frame is not None)
        self.assertEqual(session.settings['columns'], 200)
        self.assertFalse(session.valid)
        self.assertIn('Try 163 columns', session.warning)
        session.edit('columns', '163')
        self.assertTrue(session.valid)
        self.assertEqual((session.get_settings().width, session.get_settings().height), (410, 4096))
        session.edit('columns', '200')
        session.edit('crop', '0,0,1,0.4')
        self.assertTrue(session.valid)
        self.assertEqual(session.get_settings().columns, 200)
        self.assertEqual((session.get_settings().width, session.get_settings().height), (1024, 4096))

    def test_latest_import_and_preview_supersede_running_requests(self):
        session = open_session(self)
        other = self.folder / 'other.png'
        Image.new('RGB', (40, 30), 'blue').save(other)
        original = media_session.read_source
        started = Event()
        cancelled = Event()

        def read(kind, path, cancel):
            if path == str(self.source):
                started.set()
                for _ in range(100):
                    if cancel():
                        cancelled.set()
                        raise InterruptedError
                    time.sleep(.01)
            return original(kind, path, cancel)

        with patch.object(media_session, 'read_source', side_effect=read):
            session.request_source(str(self.source))
            self.assertTrue(started.wait(1))
            session.request_source(str(other))
            poll_until(session, lambda: session.path == str(other) and session.image is not None)
        self.assertTrue(cancelled.is_set())
        np.testing.assert_array_equal(session.crop_frame[0, 0], [0, 0, 255])

        original_preview = session.renderer.render_preview
        started.clear()
        abandoned = []

        def preview(src, settings, source_time, mode, zoom, viewport, cancel, matte):
            if settings.brightness == .1:
                started.set()
                for _ in range(100):
                    if cancel():
                        abandoned.append(True)
                        raise InterruptedError
                    time.sleep(.01)
            return original_preview(src, settings, source_time, mode, zoom, viewport, cancel, matte)

        with patch.object(session.renderer, 'render_preview', side_effect=preview):
            session.edit('brightness', .1)
            poll_until(session, started.is_set)
            old = session.image
            session.edit('brightness', .2)
            session.edit('brightness', .3)
            poll_until(session, lambda: session.image is not old and session.preview_job is None)
        self.assertEqual(abandoned, [True])
        self.assertEqual(session.renderer.render_key.brightness, .3)

    def test_animation_seek_cache_preserves_frames_and_limit(self):
        from .test_animation import source_file
        for fmt in ('gif','apng'):
            path,_=source_file(self.folder,fmt)
            src=Source(path=path)
            try:
                last=src.frame(src.clock.time_at(3),preview=True)
                for i in (2,1,0,2,3):
                    cached=src.frame(src.clock.time_at(i),preview=True)
                    exact=src.frame(src.clock.time_at(i))
                    np.testing.assert_array_equal(cached,exact)
                np.testing.assert_array_equal(last,src.frame(src.clock.time_at(3)))
                self.assertLessEqual(src.animation.preview_bytes,24*1024**2)
                self.assertLessEqual(len(src.animation.preview_cache),32)
            finally: src.close()
