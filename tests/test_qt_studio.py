"""Smoke tests for the shipped QML, backed by real media jobs."""
import json
import ctypes as c
from ctypes import wintypes as w
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch

import av
import numpy as np
from PIL import Image
from PySide6.QtCore import QMetaObject, QObject, QPoint, Qt, QUrl
from PySide6.QtGui import QColor, QGuiApplication, QWindow
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest

from ashenmere_ascii.qt_studio import load_window
from .test_cfr import make_video, packet_timing
from .test_studio import fixture
from .test_vfr import SOURCE_END, decoded, make_vfr


class QtWorkspace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.engine, self.bridge = load_window()
        roots = self.engine.rootObjects()
        self.assertEqual(len(roots), 1)
        self.window = roots[0]
        self.session = self.bridge.session
        temporary = TemporaryDirectory()
        self.folder = Path(temporary.name)
        self.addCleanup(temporary.cleanup)
        self.addCleanup(self.close_window)
        self.until(self.window.isExposed)

    def until(self, predicate, timeout=12):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return
            time.sleep(.012)
        self.fail(f'Timed out: {self.bridge.state}, preview {self.session.job_key} / {self.session.revision}')

    def close_window(self):
        self.bridge.shutdown()
        self.until(lambda: not self.window.isVisible())
        self.engine.deleteLater()
        QTest.qWait(20)

    def control(self, name):
        item = self.window.findChild(QQuickItem, name)
        if item is None:
            items = [self.window.contentItem()]
            while items:
                candidate = items.pop()
                if candidate.objectName() == name:
                    item = candidate
                    break
                items.extend(candidate.childItems())
        self.assertIsNotNone(item, name)
        return item

    def click(self, name):
        item = self.control(name)
        point = item.mapToScene(item.boundingRect().center()).toPoint()
        QTest.mouseClick(self.window, Qt.MouseButton.LeftButton, pos=point)
        self.app.processEvents()

    def load(self, path):
        self.bridge.openMedia(QUrl.fromLocalFile(str(path)))
        self.until(lambda: self.session.path is not None and Path(self.session.path) == path and bool(self.bridge.previewUrl))

    def test_photo_workspace_crop_copy_and_export(self):
        self.assertEqual(self.window.title(), 'Ashenmere ASCII')
        self.assertFalse(self.control('exportButton').isEnabled())
        image = self.folder / 'photo.png'
        Image.new('RGB', (300, 500), '#908070').save(image)
        self.load(image)
        self.assertTrue(self.control('exportButton').isEnabled())
        self.assertFalse(self.control('seekBar').isVisible())
        self.assertFalse(self.control('hardwareEncoding').isVisible())
        self.assertEqual(self.control('canvasChoice').property('displayText'), 'Auto (sharp)')
        self.click('CompareTab')
        self.assertEqual(self.session.mode, 'Compare')
        self.click('advancedButton')
        self.assertTrue(self.control('advancedSettings').isVisible())
        self.click('advancedButton')
        columns = self.control('columnsField')
        self.click('columnsField')
        QTest.keyClick(self.window, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        for key in (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_0):
            QTest.keyClick(self.window, key)
        QTest.keyClick(self.window, Qt.Key.Key_Return)
        self.until(lambda: self.session.get_settings().columns == 120)
        self.assertEqual(columns.property('text'), '120')
        brightness = self.control('brightnessField')
        self.click('brightnessField')
        QTest.keyClick(self.window, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        for key in (Qt.Key.Key_0, Qt.Key.Key_Period, Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_5):
            QTest.keyClick(self.window, key)
        QTest.keyClick(self.window, Qt.Key.Key_Return)
        self.assertEqual(self.session.get_settings().brightness, .125)
        QTest.keyClick(self.window, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(self.window, Qt.Key.Key_9)
        QTest.keyClick(self.window, Qt.Key.Key_Escape)
        self.assertEqual(brightness.property('text'), '0.125')
        QTest.keyClick(self.window, Qt.Key.Key_Backtab)
        self.assertTrue(self.control('brightnessSlider').hasActiveFocus())
        QTest.keyClick(self.window, Qt.Key.Key_Right)
        self.assertEqual(self.session.get_settings().brightness, .135)
        self.bridge.edit('background', '#65707a')
        self.assertEqual(self.control('backgroundSwatch').property('color'), QColor('#65707a'))
        self.bridge.select('canvas', 'Original size')
        self.click('cropButton')
        self.until(lambda: self.control('cropFrame').isVisible() and self.control('cropFrame').property('paintedWidth') > 5)
        frame = self.control('cropFrame')
        center = frame.mapToScene(frame.boundingRect().center()).toPoint()
        dx, dy = int(frame.property('paintedWidth') * .43), int(frame.property('paintedHeight') * .43)
        start, end = center - QPoint(dx, dy), center + QPoint(dx, 0)
        QTest.mousePress(self.window, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(self.window, end)
        QTest.mouseRelease(self.window, Qt.MouseButton.LeftButton, pos=end)
        apply = self.window.findChild(QQuickItem, 'applyCrop')
        self.assertIsNotNone(apply)
        QTest.mouseClick(self.window, Qt.MouseButton.LeftButton,
                         pos=apply.mapToScene(apply.boundingRect().center()).toPoint())
        self.until(lambda: bool(self.session.settings['crop']))
        self.assertLess(self.session.get_settings().height, 300)
        self.bridge.edit('crop', '')
        self.assertEqual(self.session.get_settings().height, 500)
        self.bridge.copyAscii()
        self.until(lambda: self.session.status == 'ASCII copied')
        self.assertGreater(len(self.app.clipboard().text()), 10)
        output = self.folder / 'export.png'
        self.bridge.exportTo(QUrl.fromLocalFile(str(output)))
        self.until(output.exists)
        with Image.open(output) as result:
            self.assertEqual(result.size, (300, 500))
        self.bridge.reset()
        self.assertEqual(self.session.get_settings().columns, 200)
        self.assertEqual(columns.property('text'), '200')
        self.assertEqual(float(brightness.property('text')), 0.)
        self.assertEqual(self.control('backgroundSwatch').property('color'), QColor('#000000'))
        self.control('formatChoice').forceActiveFocus()
        QTest.keyClick(self.window, Qt.Key.Key_Down)
        self.assertEqual(self.session.format, 'TXT')

    def test_gif_timing_auto_canvas_and_format_controls(self):
        self.load(fixture(self.folder, count=55))
        self.assertEqual(self.session.format, 'GIF')
        self.assertEqual(self.session.canvas, 'Auto (sharp)')
        self.assertIn('2000 × 1000', self.session.summary)
        self.assertIn('160 × 80 px', self.session.source_info)
        self.assertIn('5.50 s', self.session.source_info)
        self.assertNotIn('video_quality', self.bridge.values)
        self.assertFalse(self.control('hardwareEncoding').isVisible())
        self.bridge.select('format', 'MP4')
        self.assertTrue(self.control('hardwareEncoding').isVisible())
        self.assertFalse(self.session.get_settings().hardware_encode)
        self.bridge.select('format', 'GIF')
        self.bridge.select('canvas', 'Original size')
        for name, value in dict(fps='20', seconds='999', loop='Ping-pong').items():
            self.bridge.edit(name, value)
        self.assertIn('20 FPS (custom)', self.session.summary)
        self.assertIn('218 frames', self.session.summary)
        self.bridge.fullSource()
        settings = self.session.get_settings()
        self.assertEqual((settings.fps, settings.seconds, settings.loop), (None, 5.5, 'Repeat'))
        self.assertIn('10 FPS (source)', self.session.summary)
        self.assertIn('55 frames', self.session.summary)
        self.bridge.select('canvas', 'Full HD (1920 × 1080)')
        self.assertTrue(self.control('exportButton').isEnabled())
        self.bridge.select('canvas', 'Auto (sharp)')
        for columns in (120, 160):
            self.bridge.edit('columns', columns)
            self.assertEqual(self.session.get_settings().width, columns * 10)
        self.bridge.reset()
        self.assertIn('2000 × 1000', self.session.summary)

    def test_photo_project_restores_export_format(self):
        image = self.folder / 'source.png'
        Image.new('RGB', (160, 90), '#908070').save(image)
        self.load(image)
        self.bridge.select('format', 'TXT')
        project = self.folder / 'project.json'
        url = QUrl.fromLocalFile(str(project))
        self.bridge.saveProject(url)
        data = json.loads(project.read_text(encoding='utf-8'))
        self.assertEqual(data.pop('export_format'), 'TXT')
        self.bridge.select('format', 'PNG')
        self.bridge.openProject(url)
        self.until(lambda: self.session.import_job is None)
        self.assertEqual(self.control('formatChoice').property('displayText'), 'TXT')

        for invalid in ({}, {'export_format': 'MP4'}, {'export_format': 'PDF'}, {'export_format': ['TXT']}):
            with self.subTest(invalid=invalid):
                project.write_text(json.dumps(data | invalid), encoding='utf-8')
                self.bridge.select('format', 'TXT')
                self.bridge.openProject(url)
                self.until(lambda: self.session.import_job is None)
                self.assertEqual(self.session.status, 'Media ready')
                self.assertEqual(self.control('formatChoice').property('displayText'), 'PNG')

    def test_short_cpu_mp4_export_keeps_audio(self):
        source = self.folder / 'source.mp4'
        rate = Fraction(12)
        make_video(source, rate, 12, audio=True)
        self.load(source)
        self.assertTrue(self.session.has_audio)
        self.assertEqual(self.session.format, 'MP4')
        self.bridge.select('canvas', 'Original size')
        self.bridge.edit('columns', 32)
        self.assertFalse(self.session.get_settings().hardware_encode)
        self.assertTrue(self.control('exportButton').isEnabled())

        output = self.folder / 'export.mp4'
        self.bridge.exportTo(QUrl.fromLocalFile(str(output)))
        self.until(lambda: not self.session.busy, timeout=30)
        self.assertTrue(self.session.status.startswith('Saved export.mp4'), self.session.status)
        self.assertEqual(self.session.encoder, 'CPU / libx264')
        self.assertEqual(packet_timing(output), [(index / rate, 1 / rate) for index in range(12)])
        with av.open(str(output)) as result:
            self.assertEqual(result.streams.video[0].codec_context.name, 'h264')
            self.assertEqual(len(result.streams.audio), 1)
            self.assertEqual(result.streams.audio[0].codec_context.name, 'aac')
            audio = list(result.decode(audio=0))
            self.assertGreaterEqual(sum(frame.samples for frame in audio), 46080)
            self.assertTrue(any(np.max(np.abs(frame.to_ndarray())) > .01 for frame in audio))

    def test_import_does_not_replace_active_export_status(self):
        first, second = (self.folder / name for name in ('first.png', 'second.png'))
        for path in (first, second):
            Image.new('RGB', (160, 120)).save(path)
        self.load(first)
        release = Event()

        def wait_for_cancel(path, kind, source, settings, fmt, progress, cancel, position, status):
            if not release.wait(5) or not cancel():
                raise AssertionError('Expected export cancellation')
            raise InterruptedError

        destination = self.folder / 'export.png'
        status = self.control('exportStatus')
        with patch('ashenmere_ascii.session.export', wait_for_cancel):
            self.bridge.exportTo(QUrl.fromLocalFile(str(destination)))
            try:
                self.load(second)
                self.assertEqual(status.property('text'), 'Exporting…')
                self.bridge.cancel()
                self.assertEqual(status.property('text'), 'Cancelling…')
            finally:
                release.set()
            self.until(lambda: not self.session.busy)
        self.assertEqual(self.control('operationStatus').property('text'), 'Export cancelled')
        self.assertFalse(destination.exists())

    def test_cfr_round_trip_preserves_fraction_and_legacy_settings(self):
        video = self.folder / 'cfr.mp4'
        rate = Fraction(30000, 1001)
        make_video(video, rate, 90)
        self.load(video)
        self.assertEqual(self.session.get_settings().fps, rate)
        self.assertEqual(self.session.settings['fps'], '29.97003')
        self.assertIn('2000 × 1126', self.session.summary)
        self.assertIn('90 frames', self.session.summary)
        self.assertTrue(self.control('hardwareEncoding').isVisible())
        self.assertTrue(self.control('seekBar').isVisible())
        self.bridge.edit('fps', '29.97003')
        self.assertEqual(self.session.get_settings().fps, Fraction('29.97003'))
        for name, value in dict(start='.5', seconds='1', fps='24', loop='Ping-pong').items():
            self.bridge.edit(name, value)
        self.assertIn('46 frames', self.session.summary)
        self.bridge.fullSource()
        self.assertEqual(self.session.get_settings().seconds, Fraction(3003, 1000))
        self.assertEqual(self.session.settings['loop'], 'Repeat')
        self.click('playButton')
        self.until(lambda: self.session.position > .1)
        self.assertTrue(self.session.running)
        self.click('restartButton')
        self.assertFalse(self.session.running)
        self.assertEqual(self.session.position, 0.)
        self.bridge.seek(float(89 / rate))
        self.until(lambda: self.session.preview_job is None and self.session.last_request[1] == 89)
        project = self.folder / 'project.json'
        url = QUrl.fromLocalFile(str(project))
        self.bridge.saveProject(url)
        legacy = json.loads(project.read_text(encoding='utf-8'))
        self.assertEqual(legacy['timing_exact']['fps'], '30000/1001')
        self.assertIsInstance(legacy['settings']['fps'], float)
        for exact in (True, False):
            if not exact:
                legacy.pop('timing_exact')
                legacy['settings']['fps'] = 29.97003
                project.write_text(json.dumps(legacy), encoding='utf-8')
            self.bridge.edit('fps', '24')
            self.bridge.openProject(url)
            self.until(lambda: self.session.import_job is None and self.session.get_settings().fps == rate)
            self.assertIn('90 frames', self.session.summary)

    def test_vfr_seek_project_and_cancellation(self):
        video = self.folder / 'vfr.mp4'
        make_vfr(video, audio=False)
        frames, _ = decoded(video)
        self.load(video)
        self.assertIn('VFR', self.session.source_info)
        self.assertEqual(self.session.settings['fps'], 'Source')
        self.assertIn('50 frames', self.session.summary)
        self.bridge.seek(1.05)
        self.until(lambda: self.session.preview_job is None and self.session.last_request[1] == 30)
        np.testing.assert_array_equal(self.session.crop_frame, frames[30][2])
        self.bridge.edit('fps', '30')
        self.assertIn('88 frames', self.session.summary)
        self.bridge.fullSource()
        self.assertIsNone(self.session.get_settings().fps)
        self.assertEqual(self.session.get_settings().seconds, SOURCE_END)
        project = self.folder / 'project.json'
        url = QUrl.fromLocalFile(str(project))
        self.bridge.saveProject(url)
        legacy = json.loads(project.read_text(encoding='utf-8'))
        self.assertTrue(legacy['use_source_fps'])
        self.bridge.edit('fps', '30')
        self.bridge.openProject(url)
        self.until(lambda: self.session.import_job is None and self.session.get_settings().fps is None)
        legacy.pop('use_source_fps')
        legacy.pop('timing_exact')
        legacy['settings']['fps'] = 30
        project.write_text(json.dumps(legacy), encoding='utf-8')
        self.bridge.openProject(url)
        self.until(lambda: self.session.import_job is None and self.session.get_settings().fps == 30)
        self.assertIn('88 frames', self.session.summary)
        output = self.folder / 'cancel.mp4'
        output.write_bytes(b'previous result')
        self.bridge.exportTo(QUrl.fromLocalFile(str(output)))
        self.assertTrue(self.control('exportProgress').isVisible())
        self.click('cancelExportButton')
        self.until(lambda: not self.session.busy)
        self.assertEqual(output.read_bytes(), b'previous result')
        self.window.resize(700, 540)
        output_jump = self.control('outputJump')
        self.until(lambda: output_jump.isVisible() and
                   self.window.width() > output_jump.mapToScene(output_jump.boundingRect().center()).x())
        scroll = self.control('settingsScroll')
        self.click('outputJump')
        self.assertGreater(scroll.property('contentItem').property('contentY'), 0)
        output_point = self.control('formatChoice').mapToItem(scroll, QPoint(0, 0))
        self.assertGreaterEqual(output_point.y(), 0)
        self.assertLess(output_point.y(), scroll.height())
        self.click('appearanceJump')
        self.assertEqual(scroll.property('contentItem').property('contentY'), 0)

    def test_native_caption_hit_regions_and_maximized_work_area(self):
        if self.window.property('chrome') is None:
            self.skipTest('Needs the Windows Qt platform plugin')
        user = c.WinDLL('user32')
        user.ClientToScreen.argtypes = [w.HWND, c.POINTER(w.POINT)]
        user.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        user.SendMessageW.restype = c.c_ssize_t
        user.IsZoomed.argtypes = [w.HWND]
        hwnd = int(self.window.winId())

        def hit(x, y):
            scale = self.window.devicePixelRatio()
            native = w.POINT(round(x * scale), round(y * scale))
            self.assertTrue(user.ClientToScreen(hwnd, c.byref(native)))
            return user.SendMessageW(hwnd, 0x84, 0, (native.x & 0xffff) | ((native.y & 0xffff) << 16))

        def hit_item(name):
            item = self.control(name)
            point = item.mapToScene(item.boundingRect().center())
            return hit(point.x(), point.y())

        self.window.resize(700, 540)
        self.until(lambda: self.window.width() == 700)
        self.assertEqual(hit(300, 25), 2)  # HTCAPTION
        self.assertEqual(hit(300, 1), 12)  # HTTOP
        self.assertEqual(hit(1, 1), 13)  # HTTOPLEFT
        self.assertEqual(hit_item('projectButton'), 1)  # HTCLIENT
        self.assertEqual(hit_item('maximizeWindow'), 9)  # HTMAXBUTTON
        self.assertEqual(hit_item('closeWindow'), 1)
        self.window.showMaximized()
        self.until(lambda: user.IsZoomed(hwnd) and self.control('maximizeWindow').property('text') == 'Restore')
        available = self.window.screen().availableGeometry()
        actual = self.window.geometry()
        for edge in ('top', 'bottom', 'left', 'right'):
            self.assertLessEqual(abs(getattr(actual, edge)() - getattr(available, edge)()), 2)
        self.assertEqual(hit_item('maximizeWindow'), 9)
        self.window.showNormal()
        self.until(lambda: self.window.visibility() == QWindow.Visibility.Windowed)
        self.assertEqual((self.window.width(), self.window.height()), (700, 540))

    def test_empty_animation_lifecycle(self):
        artwork = self.bridge.artwork
        ring = self.control('emptyAnimation')
        brand = self.control('emptyBrand')
        open_media = self.control('emptyOpenMedia')
        self.window.resize(700, 500)
        self.until(lambda: self.window.width() == 700 and brand.height() < 400
                   and ring.mapToItem(brand, 0, 0).y() >= 0
                   and open_media.mapToItem(brand, 0, open_media.height()).y() <= brand.height())
        chrome = self.window.property('chrome')
        if chrome:
            original_read_motion = chrome.read_motion
            try:
                chrome.read_motion = lambda: False
                settings_change = w.MSG()
                settings_change.message = 0x001a
                chrome.handle(settings_change)
                self.assertFalse(artwork.property('animating'))
                chrome.read_motion = lambda: True
                chrome.handle(settings_change)
            finally:
                chrome.read_motion = original_read_motion

        initial = artwork._phase
        self.until(lambda: artwork._phase != initial)
        if self.app.platformName() in ('xcb', 'wayland'):
            # Hiding works without a window manager or a minimize notification.
            self.window.hide()
        else:
            self.window.showMinimized()
        self.until(lambda: not artwork.property('animating'))
        paused = artwork._phase
        QTest.qWait(110)
        self.assertEqual(artwork._phase, paused)
        self.window.showNormal()
        self.until(lambda: artwork._phase != paused)

        unsupported = self.folder / 'missing.png'
        self.bridge.openMedia(QUrl.fromLocalFile(str(unsupported)))
        self.assertTrue(self.bridge.state['loading'])
        self.assertFalse(artwork.property('animating'))
        self.until(lambda: artwork.property('animating'))

        image = self.folder / 'photo.png'
        Image.new('RGB', (240, 180), '#908070').save(image)
        self.load(image)
        self.assertFalse(artwork.property('animating'))
        self.assertFalse(ring.isVisible())

    def test_caption_close_confirms_and_cancels_active_export(self):
        video = self.folder / 'cfr.mp4'
        make_video(video, Fraction(30), 90)
        self.load(video)
        destination = self.folder / 'previous.mp4'
        destination.write_bytes(b'previous export')
        self.bridge.exportTo(QUrl.fromLocalFile(str(destination)))
        self.assertTrue(self.session.busy)
        dialog = self.window.findChild(QObject, 'closeConfirmation')
        self.assertIsNotNone(dialog)
        self.window.close()
        self.assertTrue(dialog.property('visible'))
        self.assertFalse(self.session.closing)
        self.assertTrue(QMetaObject.invokeMethod(dialog, 'reject'))
        self.assertTrue(self.window.isVisible())
        self.assertFalse(self.session.export_cancel.is_set())
        self.window.close()
        self.assertTrue(dialog.property('visible'))
        self.assertTrue(QMetaObject.invokeMethod(dialog, 'accept'))
        self.until(lambda: not self.window.isVisible())
        self.assertTrue(self.session.closing)
        self.assertEqual(destination.read_bytes(), b'previous export')
