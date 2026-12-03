"""Custom caption hit regions for a normal resizable Win32 window."""
import ctypes as c
from ctypes import wintypes as w

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QPointF, Property, Signal
from PySide6.QtQuick import QQuickItem


WM_NCCALCSIZE = 0x0083
WM_NCHITTEST = 0x0084
WM_NCMOUSEMOVE = 0x00A0
WM_NCLBUTTONDOWN = 0x00A1
WM_NCLBUTTONUP = 0x00A2
WM_NCMOUSELEAVE = 0x02A2
WM_MOUSEMOVE, WM_LBUTTONUP, WM_CAPTURECHANGED = 0x0200, 0x0202, 0x0215
WM_SYSCOMMAND = 0x0112
WM_SETTINGCHANGE = 0x001A
WM_CANCELMODE = 0x001F
HTCLIENT, HTCAPTION, HTMAXBUTTON = 1, 2, 9
HTTOP, HTTOPLEFT, HTTOPRIGHT = 12, 13, 14
SC_MAXIMIZE, SC_RESTORE = 0xF030, 0xF120
SPI_GETCLIENTAREAANIMATION = 0x1042
SWP_FRAMECHANGED = 0x0020
SM_CYSIZEFRAME, SM_CXPADDEDBORDER = 33, 92


class MouseTracking(c.Structure):
    _fields_ = [('size', w.DWORD), ('flags', w.DWORD), ('window', w.HWND),
                ('hover_time', w.DWORD)]


class CaptionEvents(QAbstractNativeEventFilter):
    def __init__(self, chrome):
        super().__init__()
        self.chrome = chrome

    def nativeEventFilter(self, event_type, message):
        if event_type == b'windows_generic_MSG' and self.chrome.hwnd:
            msg = w.MSG.from_address(int(message))
            if msg.hWnd == self.chrome.hwnd:
                return self.chrome.handle(msg)
        return False, 0


class WindowChrome(QObject):
    maximizeStateChanged = Signal()
    motionChanged = Signal()

    def __init__(self, app, parent):
        super().__init__(parent)
        self.app = app
        self.hwnd = None
        self.hover = self.pressed = self.tracking = False
        self.user = c.WinDLL('user32')
        self.user.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        self.user.DefWindowProcW.restype = c.c_ssize_t
        self.user.ScreenToClient.argtypes = [w.HWND, c.POINTER(w.POINT)]
        self.user.GetClientRect.argtypes = [w.HWND, c.POINTER(w.RECT)]
        self.user.GetDpiForWindow.argtypes = [w.HWND]
        self.user.GetSystemMetricsForDpi.argtypes = [c.c_int, w.UINT]
        self.user.IsZoomed.argtypes = [w.HWND]
        self.user.SetCapture.argtypes = [w.HWND]
        self.user.GetCursorPos.argtypes = [c.POINTER(w.POINT)]
        self.user.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        self.user.SetWindowPos.argtypes = [w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT]
        self.user.SystemParametersInfoW.argtypes = [w.UINT, w.UINT, c.c_void_p, w.UINT]
        self.user.TrackMouseEvent.argtypes = [c.POINTER(MouseTracking)]
        self.motion = self.read_motion()
        self.events = CaptionEvents(self)

    @Property(bool, notify=motionChanged)
    def animationsEnabled(self):
        return self.motion

    @Property(bool, notify=maximizeStateChanged)
    def maximizeHovered(self):
        return self.hover

    @Property(bool, notify=maximizeStateChanged)
    def maximizePressed(self):
        return self.pressed and self.hover

    def read_motion(self):
        enabled = w.BOOL()
        success = self.user.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, c.byref(enabled), 0)
        return not success or bool(enabled.value)

    def attach(self, window):
        self.window = window
        size = window.size()
        self.caption = window.findChild(QQuickItem, 'windowCaption')
        self.maximize = window.findChild(QQuickItem, 'maximizeWindow')
        self.controls = [window.findChild(QQuickItem, name)
                         for name in ('projectButton', 'minimizeWindow', 'closeWindow')]
        self.hwnd = int(window.winId())
        self.app.installNativeEventFilter(self.events)
        window.destroyed.connect(self.detach)
        # Ask Windows to recalculate the frame with the existing window styles.
        self.user.SetWindowPos(self.hwnd, None, 0, 0, 0, 0,
                               SWP_FRAMECHANGED | 0x0001 | 0x0002 | 0x0004 | 0x0010)
        window.resize(size)

    def detach(self):
        self.hwnd = None
        self.app.removeNativeEventFilter(self.events)

    def set_maximize_state(self, hover, pressed=False):
        if (hover, pressed) != (self.hover, self.pressed):
            self.hover, self.pressed = hover, pressed
            self.maximizeStateChanged.emit()

    def hit_test(self, packed_point):
        point = w.POINT(c.c_short(packed_point & 0xffff).value,
                        c.c_short((packed_point >> 16) & 0xffff).value)
        return self.hit_at(point)

    def hit_at(self, point):
        if not self.user.ScreenToClient(self.hwnd, c.byref(point)):
            return None
        client = w.RECT()
        if not self.user.GetClientRect(self.hwnd, c.byref(client)):
            return None
        if not self.user.IsZoomed(self.hwnd):
            dpi = self.user.GetDpiForWindow(self.hwnd)
            edge = (self.user.GetSystemMetricsForDpi(SM_CYSIZEFRAME, dpi)
                    + self.user.GetSystemMetricsForDpi(SM_CXPADDEDBORDER, dpi))
            if 0 <= point.y < edge and -edge <= point.x < client.right + edge:
                if point.x < edge:
                    return HTTOPLEFT
                if point.x >= client.right - edge:
                    return HTTOPRIGHT
                return HTTOP
        scale = self.window.devicePixelRatio()
        scene = QPointF(point.x / scale, point.y / scale)
        if not (0 <= scene.x() < self.window.width() and 0 <= scene.y() < self.window.height()):
            return None
        if not self.caption.property('hitEnabled'):
            return HTCLIENT
        if any(item.contains(item.mapFromScene(scene)) for item in self.controls):
            return HTCLIENT
        if self.maximize.contains(self.maximize.mapFromScene(scene)):
            return HTMAXBUTTON
        if self.caption.mapFromScene(scene).y() < self.caption.height():
            return HTCAPTION
        return HTCLIENT

    def cursor_on_maximize(self):
        point = w.POINT()
        return bool(self.user.GetCursorPos(c.byref(point))) and self.hit_at(point) == HTMAXBUTTON

    def handle(self, msg):
        kind = msg.message
        if kind == WM_NCCALCSIZE and msg.wParam:
            client = w.RECT.from_address(msg.lParam)
            left, top = client.left, client.top
            self.user.DefWindowProcW(msg.hWnd, kind, msg.wParam, msg.lParam)
            # Keep the system's resize and maximized work-area insets, minus the caption.
            client.top = top + (client.left - left if self.user.IsZoomed(msg.hWnd) else 0)
            return True, 0
        if kind == WM_NCHITTEST:
            result = self.hit_test(msg.lParam)
            if result is not None:
                return True, result
        elif kind == WM_NCMOUSEMOVE:
            self.set_maximize_state(msg.wParam == HTMAXBUTTON, self.pressed)
            if not self.tracking:
                track = MouseTracking(c.sizeof(MouseTracking), 0x12, self.hwnd, 0)
                self.tracking = bool(self.user.TrackMouseEvent(c.byref(track)))
        elif kind == WM_NCLBUTTONDOWN and msg.wParam == HTMAXBUTTON:
            self.user.SetCapture(self.hwnd)
            self.set_maximize_state(True, True)
            return True, 0
        elif self.pressed and kind in (WM_MOUSEMOVE, WM_LBUTTONUP, WM_NCLBUTTONUP):
            inside = self.cursor_on_maximize()
            released = kind != WM_MOUSEMOVE
            self.set_maximize_state(inside, not released)
            if released:
                self.user.ReleaseCapture()
                if inside:
                    command = SC_RESTORE if self.user.IsZoomed(self.hwnd) else SC_MAXIMIZE
                    self.user.PostMessageW(self.hwnd, WM_SYSCOMMAND, command, 0)
            return True, 0
        elif kind in (WM_NCMOUSELEAVE, WM_CANCELMODE, WM_CAPTURECHANGED):
            self.tracking = False
            self.set_maximize_state(False, self.pressed and kind == WM_NCMOUSELEAVE)
        elif kind == WM_SETTINGCHANGE:
            enabled = self.read_motion()
            if enabled != self.motion:
                self.motion = enabled
                self.motionChanged.emit()
        return False, 0
