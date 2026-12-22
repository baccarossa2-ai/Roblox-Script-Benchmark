"""Collegamento con il computer: cattura schermo, tastiera, mouse.

Windows  -> SendInput (scan code) + mss, finestra di Roblox trovata da sola.
Linux/Mac -> pynput + mss (su Mac la rotazione camera non e' garantita).
"""

import ctypes
import sys
import time

import numpy as np

from .keys import EXTENDED, MOUSE, SCAN, check


class Backend:
    """Interfaccia comune (la implementa anche il simulatore)."""

    def now(self) -> float:
        return time.perf_counter()

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)

    def grab(self) -> np.ndarray:
        raise NotImplementedError

    def key(self, name: str, down: bool) -> None:
        raise NotImplementedError

    def mouse_move(self, dx: int, dy: int) -> None:
        raise NotImplementedError

    def wheel(self, notches: int) -> None:
        raise NotImplementedError

    def cursor(self) -> tuple | None:
        """Posizione del cursore in frazioni della finestra di gioco (fuori da 0-1 = fuori finestra)."""
        return None

    def point(self, fx: float, fy: float) -> None:
        """Porta il cursore in un punto della finestra di gioco, in frazioni 0-1."""

    def focused(self) -> bool:
        return True

    def activate(self) -> None:
        pass

    def panic(self) -> bool:
        return False

    def close(self) -> None:
        pass


class _Screen:
    def __init__(self):
        import mss

        self._sct = mss.MSS() if hasattr(mss, "MSS") else mss.mss()

    def full(self) -> dict:
        monitors = self._sct.monitors
        return dict(monitors[1] if len(monitors) > 1 else monitors[0])

    def grab(self, region: dict) -> np.ndarray:
        shot = np.asarray(self._sct.grab(region))
        return np.ascontiguousarray(shot[:, :, :3])  # BGRA -> BGR

    def close(self):
        self._sct.close()


# ---------------------------------------------------------------- Windows


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_int32), ("dy", ctypes.c_int32), ("mouseData", ctypes.c_uint32),
                ("dwFlags", ctypes.c_uint32), ("time", ctypes.c_uint32),
                ("dwExtraInfo", ctypes.c_size_t)]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_uint16), ("wScan", ctypes.c_uint16), ("dwFlags", ctypes.c_uint32),
                ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("u", _INPUTUNION)]


_MOUSE_FLAGS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}
_KEYUP, _SCANCODE, _EXTENDEDKEY = 0x0002, 0x0008, 0x0001
_MOVE, _WHEEL = 0x0001, 0x0800


def make_key_input(name: str, down: bool) -> _INPUT:
    name = check(name)
    event = _INPUT()
    if name in MOUSE:
        event.type = 0
        event.u.mi.dwFlags = _MOUSE_FLAGS[MOUSE[name]][0 if down else 1]
        return event
    event.type = 1
    event.u.ki.wScan = SCAN[name]
    event.u.ki.dwFlags = (_SCANCODE | (0 if down else _KEYUP)
                          | (_EXTENDEDKEY if name in EXTENDED else 0))
    return event


def make_mouse_input(dx: int = 0, dy: int = 0, wheel: int = 0) -> _INPUT:
    event = _INPUT()
    event.type = 0
    event.u.mi.dx, event.u.mi.dy = int(dx), int(dy)
    event.u.mi.dwFlags = _WHEEL if wheel else _MOVE
    event.u.mi.mouseData = (int(wheel) * 120) & 0xFFFFFFFF
    return event


class WindowsBackend(Backend):
    """`window_title`: titolo esatto della finestra, oppure 'testo*' per "contiene testo"."""

    def __init__(self, window_title: str = "Roblox", panic_key: str = "f8"):
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._setup_prototypes()
        try:  # coordinate reali anche con lo zoom di Windows al 125/150%
            self.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except (AttributeError, OSError):
            self.user32.SetProcessDPIAware()
        self.title = window_title
        self.screen = _Screen()
        self.hwnd = None
        self._next_lookup = 0.0
        self._panic_vk = 0x70 + int(panic_key.lower().lstrip("f")) - 1
        self._last = None
        self._find_window()

    def _setup_prototypes(self):
        from ctypes import wintypes

        u = self.user32
        u.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int)
        u.SendInput.restype = wintypes.UINT
        u.GetForegroundWindow.restype = wintypes.HWND
        u.IsWindow.argtypes = u.IsWindowVisible.argtypes = (wintypes.HWND,)
        u.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
        u.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
        u.ClientToScreen.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.POINT))
        u.SetForegroundWindow.argtypes = (wintypes.HWND,)
        u.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
        u.GetCursorPos.argtypes = (ctypes.POINTER(wintypes.POINT),)
        u.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
        u.GetAsyncKeyState.argtypes = (ctypes.c_int,)
        u.GetAsyncKeyState.restype = ctypes.c_short
        self._enum_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        u.EnumWindows.argtypes = (self._enum_type, wintypes.LPARAM)
        self._wintypes = wintypes

    def _matches(self, title: str) -> bool:
        wanted = self.title.lower()
        title = title.strip().lower()
        return wanted[:-1] in title if wanted.endswith("*") else title == wanted

    def _find_window(self):
        found = []

        def visit(hwnd, _):
            if self.user32.IsWindowVisible(hwnd):
                buf = ctypes.create_unicode_buffer(256)
                self.user32.GetWindowTextW(hwnd, buf, 256)
                if buf.value and self._matches(buf.value):
                    found.append(hwnd)
            return True

        self.user32.EnumWindows(self._enum_type(visit), 0)
        self.hwnd = found[0] if found else None
        return self.hwnd

    def _region(self):
        if not self.hwnd or not self.user32.IsWindow(self.hwnd):
            if self.now() >= self._next_lookup:  # non rifare la ricerca a ogni frame
                self._next_lookup = self.now() + 1.0
                self._find_window()
        if not self.hwnd:
            return None
        rect, point = self._wintypes.RECT(), self._wintypes.POINT(0, 0)
        self.user32.GetClientRect(self.hwnd, ctypes.byref(rect))
        self.user32.ClientToScreen(self.hwnd, ctypes.byref(point))
        if rect.right < 100 or rect.bottom < 100:  # ridotta a icona
            return None
        return {"left": point.x, "top": point.y, "width": rect.right, "height": rect.bottom}

    def grab(self):
        region = self._region()
        if region is None:
            if self._last is None:
                raise RuntimeError(f"Finestra '{self.title}' non trovata: apri il gioco e riprova.")
            return self._last
        self._last = self.screen.grab(region)
        return self._last

    def _send(self, event):
        if self.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(_INPUT)) != 1:
            raise OSError(ctypes.get_last_error(), "SendInput rifiutato da Windows (Roblox avviato "
                          "come amministratore? Avvia anche questo programma come amministratore)")

    def key(self, name, down):
        self._send(make_key_input(name, down))

    def mouse_move(self, dx, dy):
        self._send(make_mouse_input(dx, dy))

    def wheel(self, notches):
        self._send(make_mouse_input(wheel=notches))

    def cursor(self):
        region, point = self._region(), self._wintypes.POINT()
        if region is None or not self.user32.GetCursorPos(ctypes.byref(point)):
            return None
        return ((point.x - region["left"]) / region["width"], (point.y - region["top"]) / region["height"])

    def point(self, fx, fy):
        region = self._region()
        if region:
            self.user32.SetCursorPos(region["left"] + round(fx * region["width"]),
                                     region["top"] + round(fy * region["height"]))
            self.mouse_move(1, 0)         # un movimento vero: cosi' il gioco nota la nuova posizione
            self.mouse_move(-1, 0)

    def focused(self):
        return bool(self.hwnd) and self.user32.GetForegroundWindow() == self.hwnd

    def activate(self):
        if self.hwnd or self._find_window():
            self.user32.ShowWindow(self.hwnd, 9)  # SW_RESTORE
            self.user32.SetForegroundWindow(self.hwnd)

    def panic(self):
        return bool(self.user32.GetAsyncKeyState(self._panic_vk) & 0x8000)

    def close(self):
        self.screen.close()


# ---------------------------------------------------------------- Linux / macOS


class PynputBackend(Backend):
    _SPECIAL = {"space": "space", "shift": "shift", "rshift": "shift_r", "ctrl": "ctrl", "alt": "alt",
                "tab": "tab", "esc": "esc", "enter": "enter", "backspace": "backspace", "up": "up",
                "down": "down", "left": "left", "right": "right", "pageup": "page_up",
                "pagedown": "page_down", **{f"f{i}": f"f{i}" for i in range(1, 13)}}

    def __init__(self, region=None, panic_key: str = "f8"):
        from pynput import keyboard, mouse

        self._kb, self._ms = keyboard.Controller(), mouse.Controller()
        self._Key, self._Button = keyboard.Key, mouse.Button
        self.screen = _Screen()
        self.region = region or self.screen.full()
        self._panic = False
        panic = getattr(keyboard.Key, panic_key.lower())
        self._listener = keyboard.Listener(on_press=lambda k: self._on_press(k, panic))
        self._listener.daemon = True
        self._listener.start()

    def _on_press(self, key, panic):
        if key == panic:
            self._panic = True

    def grab(self):
        return self.screen.grab(self.region)

    def key(self, name, down):
        name = check(name)
        if name in MOUSE:
            button = getattr(self._Button, MOUSE[name])
            (self._ms.press if down else self._ms.release)(button)
            return
        key = getattr(self._Key, self._SPECIAL[name]) if name in self._SPECIAL else name
        (self._kb.press if down else self._kb.release)(key)

    def mouse_move(self, dx, dy):
        self._ms.move(int(dx), int(dy))

    def wheel(self, notches):
        self._ms.scroll(0, notches)

    def cursor(self):
        x, y = self._ms.position
        r = self.region
        return (x - r["left"]) / r["width"], (y - r["top"]) / r["height"]

    def point(self, fx, fy):
        r = self.region
        self._ms.position = (r["left"] + round(fx * r["width"]), r["top"] + round(fy * r["height"]))

    def panic(self):
        pressed, self._panic = self._panic, False
        return pressed

    def close(self):
        self._listener.stop()
        self.screen.close()


def open_backend(cfg: dict) -> Backend:
    if sys.platform == "win32":
        return WindowsBackend(cfg["window_title"], cfg["panic_key"])
    region = cfg.get("region")
    if region:
        region = dict(zip(("left", "top", "width", "height"), map(int, region)))
    return PynputBackend(region, cfg["panic_key"])
