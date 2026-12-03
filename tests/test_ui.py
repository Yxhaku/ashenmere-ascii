"""Desktop smoke test; needs a display (Linux: xvfb-run -a python -m unittest tests.test_ui)."""
from contextlib import ExitStack
import tempfile, time, unittest, tkinter as tk
from fractions import Fraction
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from ashenmere_ascii.studio import Studio
from .test_cfr import make_video
from .test_studio import fixture
from .test_vfr import SOURCE_END, decoded, make_vfr

def close_studio(app):
    root=app.root
    for job in root.tk.splitlist(root.tk.call('after','info')):
        root.after_cancel(job)
    app.close()
    deadline=time.monotonic()+3
    while time.monotonic()<deadline:
        try:
            if not root.winfo_exists(): return
        except tk.TclError:
            return
        root.update()
        time.sleep(.01)
    raise AssertionError('Studio did not close')


class DesktopSmoke(unittest.TestCase):
    def test_vfr_preview_output_and_legacy_project(self):
        try: root=tk.Tk()
        except tk.TclError: self.skipTest('No graphical display')
        app=Studio(root)

        def until(predicate):
            end=time.monotonic()+12
            while time.monotonic()<end:
                root.update()
                if predicate(): return
                time.sleep(.015)
            self.fail(f'Timed out: {app.status.get()}')

        def close():
            close_studio(app)

        with tempfile.TemporaryDirectory() as td, ExitStack() as cleanup:
            cleanup.callback(close)
            video=Path(td)/'vfr.mp4'
            make_vfr(video,audio=False)
            frames,_=decoded(video)
            app.request_source('Media',str(video))
            until(lambda: app.crop_frame is not None)
            self.assertIn('VFR',app.source_info.get())
            self.assertEqual(app.vars['fps'].get(),'Source')
            self.assertIn('VFR (source) · 50 frames',app.timing_summary.cget('text'))
            app.scrub('1.05')
            until(lambda: app.preview_job is None and app.last_request[1]==30)
            np.testing.assert_array_equal(app.crop_frame,frames[30][2])
            app.vars['fps'].set('30')
            until(lambda:'30 FPS (custom) · 88 frames' in app.timing_summary.cget('text'))
            app.source_timing_btn.invoke()
            self.assertEqual((app.get_settings().fps,app.get_settings().seconds),(None,SOURCE_END))
            self.assertIn('VFR (source) · 50 frames',app.timing_summary.cget('text'))

            project=Path(td)/'vfr.json'
            with patch('ashenmere_ascii.studio.filedialog.asksaveasfilename',return_value=str(project)):
                app.save_project()
            original=json.loads(project.read_text(encoding='utf-8'))
            self.assertTrue(original['use_source_fps'])
            self.assertIsInstance(original['settings']['fps'],float)
            app.vars['fps'].set('30')
            with patch('ashenmere_ascii.studio.filedialog.askopenfilename',return_value=str(project)):
                app.open_project()
            until(lambda: app.import_job is None and app.get_settings().fps is None)
            original.pop('use_source_fps')
            original.pop('timing_exact')
            original['settings']['fps']=30
            project.write_text(json.dumps(original),encoding='utf-8')
            with patch('ashenmere_ascii.studio.filedialog.askopenfilename',return_value=str(project)):
                app.open_project()
            until(lambda: app.import_job is None and app.get_settings().fps==30)
            until(lambda:'30 FPS (custom) · 88 frames' in app.timing_summary.cget('text'))

    def test_cfr_full_source_and_project_round_trip(self):
        try: root=tk.Tk()
        except tk.TclError: self.skipTest('No graphical display')
        app=Studio(root)

        def until(predicate):
            end=time.monotonic()+12
            while time.monotonic()<end:
                root.update()
                if predicate(): return
                time.sleep(.015)
            self.fail(f'Timed out: {app.status.get()}')

        def close():
            close_studio(app)

        with tempfile.TemporaryDirectory() as td, ExitStack() as cleanup:
            cleanup.callback(close)
            rate=Fraction(30000,1001)
            video=Path(td)/'video.mp4'
            make_video(video,rate,90)
            app.request_source('Media',str(video))
            until(lambda: app.source is not None and app.import_job is None)
            self.assertEqual(app.get_settings().fps,rate)
            self.assertEqual(app.vars['fps'].get(),'29.97003')
            self.assertIn('90 frames',app.timing_summary.cget('text'))
            app.vars['fps'].set('29.97003')
            self.assertEqual(app.get_settings().fps,Fraction('29.97003'))
            app.vars['start'].set('.5')
            app.vars['seconds'].set('1')
            app.vars['fps'].set('24')
            app.vars['loop'].set('Ping-pong')
            until(lambda:'46 frames' in app.timing_summary.cget('text'))
            self.assertIn('24 FPS (custom)',app.timing_summary.cget('text'))
            app.source_timing_btn.invoke()
            settings=app.get_settings()
            self.assertEqual((settings.start,settings.fps,settings.seconds,settings.loop),
                             (0,rate,Fraction(3003,1000),'Repeat'))
            self.assertIn('90 frames',app.timing_summary.cget('text'))
            until(lambda: app.preview_job is None and app.photo is not None)
            app.scrub(str(float(89/rate)))
            until(lambda: app.preview_job is None and app.last_request[1]==89)

            project=Path(td)/'saved.json'
            with patch('ashenmere_ascii.studio.filedialog.asksaveasfilename',return_value=str(project)):
                app.save_project()
            data=json.loads(project.read_text(encoding='utf-8'))
            self.assertEqual(data['version'],2)
            self.assertEqual(data['timing_exact']['fps'],'30000/1001')
            self.assertIsInstance(data['settings']['fps'],float)
            for legacy in (False,True):
                if legacy:
                    data.pop('timing_exact')
                    data['settings']['fps']=29.97003
                    project.write_text(json.dumps(data),encoding='utf-8')
                app.vars['fps'].set('24')
                with patch('ashenmere_ascii.studio.filedialog.askopenfilename',return_value=str(project)):
                    app.open_project()
                until(lambda: app.import_job is None and app.get_settings().fps==rate)
                self.assertIn('90 frames',app.timing_summary.cget('text'))

    def test_workspace(self):
        try: root=tk.Tk()
        except tk.TclError: self.skipTest('No graphical display')
        media_dir=tempfile.TemporaryDirectory(); media=fixture(media_dir.name,count=55); app=Studio(root); errors=[]; root.report_callback_exception=lambda *args:errors.append(args)
        def until(predicate, seconds=12):
            end=time.monotonic()+seconds
            while time.monotonic()<end:
                root.update()
                if predicate(): return
                time.sleep(.015)
            self.fail(f'Timed out: {app.status.get()}, {errors}')
        try:
            self.assertEqual(root.title(),'Ashenmere ASCII')
            root.update(); self.assertTrue(app.export_btn.instate(['disabled']))
            app.request_source('Media',str(media)); until(lambda: app.source is not None and app.photo is not None and 'Fast' not in app.meta.cget('text'))
            self.assertEqual(app.quick_canvas.get(),'Auto (sharp)'); self.assertEqual((app.get_settings().width,app.get_settings().height),(2000,1000)); self.assertNotIn('video_quality',app.vars); app.quick_canvas.set('Original size'); app.quick_size(); app.format.set('GIF'); root.update()
            self.assertFalse(app.hardware_check.winfo_manager()); app.format.set('MP4'); root.update(); self.assertTrue(app.hardware_check.winfo_ismapped()); self.assertFalse(app.get_settings().hardware_encode); app.format.set('GIF'); root.update(); self.assertIn('160 × 80 px',app.source_info.get()); self.assertIn('10 FPS',app.source_info.get()); self.assertIn('5.50 s',app.source_info.get())
            app.vars['fps'].set(20); app.vars['seconds'].set(999); app.vars['loop'].set('Ping-pong'); root.update(); self.assertIn('20 FPS (custom)',app.timing_summary.cget('text')); self.assertIn('218 frames',app.timing_summary.cget('text'))
            app.source_timing_btn.invoke(); root.update(); self.assertIsNone(app.get_settings().fps); self.assertEqual(app.get_settings().seconds,5.5); self.assertEqual(app.get_settings().loop,'Repeat'); self.assertIn('55 frames',app.timing_summary.cget('text')); self.assertIn('10 FPS (source)',app.timing_summary.cget('text'))
            app.toggle(); until(lambda:app.position>.15 and 'chars' in app.meta.cget('text')); app.toggle(); until(lambda:not app.running)
            app.toggle_advanced(); root.update(); self.assertTrue(app.advanced_panel.winfo_ismapped()); app.toggle_advanced()
            app.vars['brightness'].set(.23); root.update(); self.assertAlmostEqual(app.get_settings().brightness,.23)
            app.format.set('GIF'); app.quick_canvas.set('Full HD (1920 × 1080)'); app.quick_size(); until(lambda:app.export_btn.instate(['!disabled']))
            app.quick_canvas.set('Auto (sharp)'); app.vars['columns'].set(120); app.quick_size(); until(lambda:app.get_settings().width==1200)
            app.vars['columns'].set(160); until(lambda:app.get_settings().width==1600)
            app.format.set('MP4'); root.update(); self.assertTrue(app.hardware_check.winfo_ismapped()); app.reset_quick(); root.update(); self.assertEqual(app.quick_canvas.get(),'Auto (sharp)'); self.assertEqual((app.get_settings().width,app.get_settings().height),(2000,1000))
            app.vars['columns'].set(200); app.quick_canvas.set('Original size'); app.quick_size()
            with tempfile.TemporaryDirectory() as td:
                p=Path(td)/'portrait.png'; Image.new('RGB',(300,500),'white').save(p)
                app.request_source('Media',str(p)); until(lambda: app.path==str(p) and app.import_job is None)
                self.assertFalse(app.hardware_check.winfo_manager()); self.assertEqual(app.format.get(),'PNG'); self.assertFalse(app.timeline_row.winfo_manager()); self.assertEqual((app.get_settings().width,app.get_settings().height),(300,500))
                until(lambda:app.crop_frame is not None)
                app.open_crop(); root.update(); dialog=next(w for w in root.winfo_children() if isinstance(w,tk.Toplevel)); canvas=next(w for w in dialog.winfo_children() if isinstance(w,tk.Canvas)); w,h=int(canvas.cget('width')),int(canvas.cget('height'))
                canvas.event_generate('<Button-1>',x=0,y=0); canvas.event_generate('<B1-Motion>',x=w,y=h//2); canvas.event_generate('<ButtonRelease-1>',x=w,y=h//2); root.update()
                from tkinter import ttk
                button=next(w for frame in dialog.winfo_children() if isinstance(frame,ttk.Frame) for w in frame.winfo_children() if isinstance(w,ttk.Button) and w.cget('text')=='Apply crop'); button.invoke()
                until(lambda:app.get_settings().width==300)
                expected_height = round(500 * (h // 2) / h)
                self.assertEqual(app.get_settings().height, expected_height)
                app.set_crop(''); self.assertEqual((app.get_settings().width,app.get_settings().height),(300,500)); app.copy_ascii(); until(lambda:app.status.get()=='ASCII copied'); self.assertGreater(len(root.clipboard_get()),10)
            self.assertFalse(errors)
        finally:
            app.cancel.set(); app.executor.shutdown(wait=True,cancel_futures=True)
            if app.source: app.source.close()
            for src in app.retired: src.close()
            root.destroy(); media_dir.cleanup()
if __name__=='__main__': unittest.main()
