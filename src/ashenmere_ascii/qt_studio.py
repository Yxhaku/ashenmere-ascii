"""Qt Quick entry point and bridge to the media session."""
from pathlib import Path
import sys

from PIL import Image
from PySide6 import QtQuickControls2
from PySide6.QtCore import QObject, Property, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QFontDatabase, QGuiApplication, QIcon, QImage
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickImageProvider

from .ascii_ring import AsciiRing
from .session import Session, read_project, write_project
from .studio_engine import COLORS, RAMPS, crop_bounds
from .workspace import APP_NAME, QUICK_CANVASES

ROOT = Path(__file__).parent
MEDIA_FILTER = 'Media (*.mp4 *.mov *.avi *.mkv *.webm *.png *.jpg *.jpeg *.gif *.webp *.bmp *.apng)'


def qt_image(image):
    rgb = image if image.mode == 'RGB' else image.convert('RGB')
    return QImage(rgb.tobytes(), rgb.width, rgb.height, rgb.width * 3,
                  QImage.Format.Format_RGB888).copy()


class LiveImages(QQuickImageProvider):
    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.preview = QImage()
        self.crop = QImage()
        self.artwork = QImage()

    def requestImage(self, name, size, requested_size):
        if name.startswith('artwork-'):
            image = self.artwork
        else:
            image = self.crop if name == 'crop' else self.preview
        size.setWidth(image.width())
        size.setHeight(image.height())
        return image


class StudioBridge(QObject):
    changed = Signal()
    settingsChanged = Signal()
    timelineChanged = Signal()
    frameChanged = Signal()
    migrationNeeded = Signal(str)
    readyToClose = Signal()

    def __init__(self, images, parent=None):
        super().__init__(parent)
        self.session = Session()
        self.images = images
        self._artwork = AsciiRing(images, self)
        self.last_state = self.last_settings = self.last_timeline = None
        self.frame = 0
        self.pending_project = None
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    @Property('QVariantMap', notify=changed)
    def state(self):
        s = self.session
        return dict(
            name=Path(s.path).name if s.path else '', info=s.source_info,
            loading=s.import_job is not None, loaded=s.source is not None,
            animated=s.animated, hasAudio=s.has_audio, formats=list(s.formats), format=s.format,
            canvas=s.canvas, mode=s.mode, zoom=s.zoom, playing=s.running,
            grid=s.grid, summary=s.summary, warning=s.warning, status=s.status,
            exportStatus=s.export_status,
            valid=s.valid and not s.busy, busy=s.busy, progress=s.fraction,
            progressText=s.progress_text, encoder=s.encoder, backend=s.backend,
            cancelling=s.busy and s.export_cancel.is_set(),
        )

    @Property('QVariantMap', notify=settingsChanged)
    def values(self):
        return self.session.settings.copy()

    @Property('QVariantMap', notify=timelineChanged)
    def timeline(self):
        s = self.session
        return dict(position=s.position, duration=s.duration, end=s.last_position)

    @Property(str, notify=frameChanged)
    def previewUrl(self):
        return f'image://workspace/frame-{self.frame}' if not self.images.preview.isNull() else ''

    @Property('QStringList', constant=True)
    def canvases(self):
        return list(QUICK_CANVASES)

    @Property('QStringList', constant=True)
    def ramps(self):
        return list(RAMPS)

    @Property('QStringList', constant=True)
    def colors(self):
        return list(COLORS)

    @Property(str, constant=True)
    def mediaFilter(self):
        return MEDIA_FILTER

    @Property(QObject, constant=True)
    def artwork(self):
        return self._artwork

    def publish(self):
        for value, attr, signal in (
            (self.state, 'last_state', self.changed),
            (self.values, 'last_settings', self.settingsChanged),
            (self.timeline, 'last_timeline', self.timelineChanged),
        ):
            if value != getattr(self, attr):
                setattr(self, attr, value)
                signal.emit()

    def tick(self):
        s = self.session
        if s.closing:
            if s.finish_close():
                self.timer.stop()
                self.readyToClose.emit()
            return
        s.poll()
        if s.revision != self.frame:
            self.frame = s.revision
            self.images.preview = qt_image(s.image) if s.image is not None else QImage()
            self.frameChanged.emit()
        clipboard = s.poll_export()
        if clipboard is not None:
            QGuiApplication.clipboard().setText(clipboard)
        self.publish()

    @Slot(str, 'QVariant')
    def edit(self, key, value):
        if key in self.session.settings:
            self.session.edit(key, value)
            self.publish()

    @Slot(str, str)
    def select(self, key, value):
        s = self.session
        allowed = dict(canvas=QUICK_CANVASES, format=s.formats,
                       mode=('Original', 'ASCII', 'Compare'), zoom=('Fit', '100%', '200%'))
        if key in allowed and value in allowed[key] and getattr(s, key) != value:
            setattr(s, key, value)
            if key in ('canvas', 'format'):
                s.refresh()
            else:
                s.invalidate()
            self.publish()

    @Slot(int, int)
    def viewport(self, width, height):
        size = max(1, width), max(1, height)
        if self.session.viewport != size:
            self.session.viewport = size
            if self.session.zoom == 'Fit':
                self.session.invalidate()

    @Slot(QUrl)
    def openMedia(self, url):
        if url.isLocalFile():
            self.session.request_source(url.toLocalFile())
            self.publish()

    @Slot(QUrl)
    def openProject(self, url):
        if not url.isLocalFile():
            return
        try:
            path, settings, legacy, notes, export_format = read_project(url.toLocalFile())
            project = path, settings, legacy, export_format
            if notes:
                self.pending_project = project
                self.migrationNeeded.emit('\n'.join(notes))
            else:
                self.session.request_source(*project)
        except (OSError, ValueError) as error:
            self.session.status = f'Could not open project: {error}'
        self.publish()

    @Slot(bool)
    def confirmMigration(self, allow):
        if allow and self.pending_project:
            self.session.request_source(*self.pending_project)
        self.pending_project = None
        self.publish()

    @Slot(QUrl)
    def saveProject(self, url):
        s = self.session
        if s.source:
            try:
                write_project(url.toLocalFile(), s.kind, s.path, s.get_settings(), s.source, s.format)
                s.status = 'Project saved'
            except (OSError, ValueError) as error:
                s.status = f'Could not save project: {error}'
        self.publish()

    @Slot()
    def fullSource(self):
        self.session.full_source()
        self.publish()

    @Slot()
    def reset(self):
        self.session.reset()
        self.publish()

    @Slot()
    def toggle(self):
        self.session.toggle()
        self.publish()

    @Slot(float)
    def seek(self, position):
        self.session.seek(position)
        self.publish()

    @Slot(result='QVariantList')
    def initCrop(self):
        s = self.session
        if s.crop_frame is None or s.import_job:
            return []
        s.running = False
        image = Image.fromarray(s.crop_frame)
        image.thumbnail((1000, 760), Image.Resampling.LANCZOS)
        self.images.crop = qt_image(image)
        self.publish()
        return list(crop_bounds(s.settings['crop']))

    @Slot(float, float, float, float)
    def crop(self, x0, y0, x1, y1):
        value = ','.join(f'{part:.8f}' for part in (x0, y0, x1, y1))
        try:
            crop_bounds(value)
            self.edit('crop', value)
        except ValueError as error:
            self.session.status = str(error)
            self.publish()

    @Slot()
    def releaseCrop(self):
        self.images.crop = QImage()

    @Slot(QUrl)
    def exportTo(self, url):
        if url.isLocalFile():
            try:
                self.session.start_export(url.toLocalFile())
            except ValueError as error:
                self.session.status = f'Could not export: {error}'
            self.publish()

    @Slot()
    def copyAscii(self):
        try:
            self.session.start_export(copy=True)
        except ValueError as error:
            self.session.status = str(error)
        self.publish()

    @Slot()
    def cancel(self):
        self.session.request_cancel()
        self.publish()

    @Slot()
    def shutdown(self):
        if not self.session.closing:
            self._artwork.animating = False
            self.session.close()


def load_window():
    if QtQuickControls2.QQuickStyle.name() != 'Basic':
        QtQuickControls2.QQuickStyle.setStyle('Basic')
    font_id = QFontDatabase.addApplicationFont(str(ROOT / 'assets' / 'Inter.ttf'))
    engine = QQmlApplicationEngine()
    images = LiveImages()
    bridge = StudioBridge(images, engine)
    engine.addImageProvider('workspace', images)
    chrome = None
    if sys.platform == 'win32' and QGuiApplication.platformName() == 'windows':
        from .window_chrome import WindowChrome
        chrome = WindowChrome(QGuiApplication.instance(), engine)
    properties = {'studio': bridge}
    if chrome is not None:
        properties['chrome'] = chrome
    if font_id >= 0:
        properties['interfaceFont'] = QFontDatabase.applicationFontFamilies(font_id)[0]
    engine.setInitialProperties(properties)
    engine.load(QUrl.fromLocalFile(str(ROOT / 'qml' / 'Main.qml')))
    if engine.rootObjects():
        window = engine.rootObjects()[0]
        if chrome:
            chrome.attach(window)
        window.show()
    return engine, bridge


def main():
    app = QGuiApplication()
    app.setApplicationName(APP_NAME)
    if sys.platform == 'linux':
        app.setDesktopFileName('ashenmere-ascii')
    app.setWindowIcon(QIcon(str(ROOT / 'assets' / 'ashenmere.ico')))
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    engine, bridge = load_window()
    if not engine.rootObjects():
        bridge.shutdown()
        print('Could not load the Qt Quick workspace.', file=sys.stderr)
        return 1
    return app.exec()
