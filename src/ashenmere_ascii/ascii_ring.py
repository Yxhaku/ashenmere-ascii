"""Decorative, bounded ASCII surface for the empty Qt Quick preview."""
from math import tau
from time import monotonic

import numpy as np
from PySide6.QtCore import QObject, QPointF, Property, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFont, QGlyphRun, QImage, QPainter, QRawFont


RAMP = '.,:;-+=*#%@'
SHADES = ('#353437', '#484645', '#605d59', '#77736e',
          '#918b83', '#aaa39a', '#c6beb4', '#e6e1da')
STEP_X, STEP_Y = 5.6, 8.3
PERIOD = 36.0

# A fixed mesh controls the maximum work per frame independently of window size.
U, V = (angle.ravel() for angle in np.meshgrid(
    np.linspace(0, tau, 144, endpoint=False), np.linspace(0, tau, 42, endpoint=False)))
CU, SU, CV, SV = np.cos(U), np.sin(U), np.cos(V), np.sin(V)


def ring_cells(phase, width, height):
    radius = 1.08 + .16 * np.cos(3 * U + phase) + .07 * np.sin(5 * U - 2 * phase)
    tube = .38 + .07 * np.sin(2 * U - phase) + .04 * np.cos(5 * U + 2 * phase)
    rim = radius + tube * CV
    x, y = rim * CU, .94 * rim * SU
    z = tube * SV + .17 * np.sin(2 * U + phase) + .055 * np.cos(3 * U - phase)
    nx, ny, nz = CV * CU, CV * SU, SV

    tilt = .56 + .14 * np.sin(phase)
    ct, st = np.cos(tilt), np.sin(tilt)
    y, z = ct * y - st * z, st * y + ct * z
    ny, nz = ct * ny - st * nz, st * ny + ct * nz
    roll = phase + .25
    cr, sr = np.cos(roll), np.sin(roll)
    x, y = cr * x - sr * y, sr * x + cr * y
    nx, ny = cr * nx - sr * ny, sr * nx + cr * ny

    scale = min(width / 3.62, height / 3.45) * 4.9 / (4.9 - z)
    columns, rows = int(width / STEP_X), int(height / STEP_Y)
    gx = np.rint(x * scale / STEP_X + (columns - 1) / 2).astype(np.int32)
    gy = np.rint(y * scale / STEP_Y + (rows - 1) / 2).astype(np.int32)
    valid = np.flatnonzero((gx >= 0) & (gx < columns) & (gy >= 0) & (gy < rows))
    if not valid.size:
        return ()
    cell = gy * columns + gx
    ordered = valid[np.lexsort((z[valid], cell[valid]))]
    front = ordered[np.r_[cell[ordered][1:] != cell[ordered][:-1], True]]
    diffuse = np.maximum(0, -.48 * nx - .53 * ny + .69 * nz)
    wave = .5 + .5 * np.sin(4 * U - 2 * V - 3 * phase)
    light = (.16 + .66 * diffuse + .13 * wave * (diffuse + .25))[front]
    shades = np.minimum(len(SHADES) - 1, (light * len(SHADES)).astype(int))
    glyphs = np.minimum(len(RAMP) - 1, ((light - .09) * len(RAMP)).astype(int))
    px = width / 2 + (gx[front] - (columns - 1) / 2) * STEP_X - 2.5
    py = height / 2 + (gy[front] - (rows - 1) / 2) * STEP_Y + 3
    return px, py, glyphs, shades


class AsciiRing(QObject):
    animatingChanged = Signal()
    frameChanged = Signal()

    def __init__(self, images, parent=None):
        super().__init__(parent)
        self._images = images
        self._viewport = (0, 0, 1.)
        self._drawn_size = None
        self._frame = 0
        self._phase = .61
        self._last_tick = 0.
        self._timer = QTimer(self, interval=33, timerType=Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self.advance)
        font = QFont('Consolas')
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPixelSize(9)
        self._font = QRawFont.fromFont(font)
        self._glyphs = self._font.glyphIndexesForString(RAMP)

    @Property(str, notify=frameChanged)
    def frameUrl(self):
        return f'image://workspace/artwork-{self._frame}' if self._frame else ''

    @Property(bool, notify=animatingChanged)
    def animating(self):
        return self._timer.isActive()

    @animating.setter
    def animating(self, enabled):
        if enabled == self._timer.isActive():
            return
        if enabled:
            self._last_tick = monotonic()
            self._timer.start()
        else:
            self._timer.stop()
        self.animatingChanged.emit()

    def advance(self):
        now = monotonic()
        self._phase = (self._phase + (now - self._last_tick) * tau / PERIOD) % tau
        self._last_tick = now
        self.draw_frame()

    @Slot(int, int, float, bool)
    def viewport(self, width, height, scale, visible):
        self._viewport = width, height, scale
        if visible and self._viewport != self._drawn_size:
            self.draw_frame()

    def draw_frame(self):
        width, height, scale = self._viewport
        if width <= 0 or height <= 0:
            return
        cells = ring_cells(self._phase, width, height)
        if not cells:
            return
        x, y, glyphs, shades = cells
        image = QImage(round(width * scale), round(height * scale), QImage.Format.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(scale)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        for shade, color in enumerate(SHADES):
            indices = np.flatnonzero(shades == shade)
            if not indices.size:
                continue
            run = QGlyphRun()
            run.setRawFont(self._font)
            run.setGlyphIndexes([self._glyphs[glyphs[i]] for i in indices])
            run.setPositions([QPointF(x[i], y[i]) for i in indices])
            painter.setPen(QColor(color))
            painter.drawGlyphRun(QPointF(), run)
        painter.end()
        self._images.artwork = image
        self._drawn_size = self._viewport
        self._frame += 1
        self.frameChanged.emit()
