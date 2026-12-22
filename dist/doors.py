"""DOORS (tutti i piani)
=====================
Script per far giocare un'AI. Usa solo schermo, tastiera e mouse: non modifica Roblox.

PER LA PERSONA
  1. Installa Python 3.10+ e poi:  python -m pip install numpy opencv-python mss mcp pynput
  2. Estrai tutto lo zip, apri il gioco in finestra, poi:  python doors.py controlla
  3. Collega l'AI:  python doors.py config-mcp   (incolla il testo nelle impostazioni MCP dell'AI)
     Senza MCP l'AI puo' usare:  python doors.py console   (un comando JSON per riga)
  F8 ferma tutto. Con un'altra finestra in primo piano lo script non preme nulla.

PER L'AI CHE RICEVE QUESTO FILE
  Lo script e' il tuo corpo: ~60 volte al secondo muove il personaggio, punta la camera e reagisce.
  Tu fai la strategia. Deve girare sul computer dove e' aperto Roblox: se hai ricevuto solo il testo,
  salvalo come doors.py e avvialo li'. Se non puoi eseguire programmi su quel computer, dillo.
    1. guide            leggi strategia, tasti e fasi
    2. start            scegli la fase giusta: il personaggio parte da solo
    3. calibrate        solo la prima volta, da fermo e con sfondo visibile
    4. screenshot       con grid=true vedi le coordinate
    5. learn_target     insegna ogni voce di still_to_learn, 2-3 esempi da distanze diverse:
                        senza bersagli i riflessi collegati restano spenti. Leggi la voce check:
                        se dice DEBOLE il riquadro era sbagliato, usa forget e riprova
    6. bench_start      inizia a registrare la partita
    7. goal, macro, add_rule, phase   gioca; cambia phase appena cambia capitolo o minigioco.
                        click(x, y) serve per menu, voti e pulsanti
    8. wait_event       aspetta il prossimo evento invece di fare screenshot a ripetizione
    9. bench_end        win, loss o draw: scrivi il risultato VERO, serve per il benchmark

FASI: hotel, biblioteca, seek, quadro_elettrico, miniere, grumble, diga, outdoors, rooms, backdoor
"""

import argparse
import base64
import ctypes
import functools
import json
import math
import re
import shutil
import sys
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass
from dataclasses import dataclass, field
from pathlib import Path

try:
    import cv2
    import numpy as np
except ImportError:
    sys.exit("Mancano le librerie. Esegui: python -m pip install numpy opencv-python mss mcp pynput")


# ==============================================================================
# Nomi dei tasti e relativi scan code (posizione fisica, quindi indipendente dal layout).
# ==============================================================================

MOUSE = {"m1": "left", "m2": "right", "m3": "middle"}

SCAN = {
    "esc": 0x01, "1": 0x02, "2": 0x03, "3": 0x04, "4": 0x05, "5": 0x06, "6": 0x07,
    "7": 0x08, "8": 0x09, "9": 0x0A, "0": 0x0B, "-": 0x0C, "=": 0x0D, "backspace": 0x0E,
    "tab": 0x0F, "q": 0x10, "w": 0x11, "e": 0x12, "r": 0x13, "t": 0x14, "y": 0x15,
    "u": 0x16, "i": 0x17, "o": 0x18, "p": 0x19, "enter": 0x1C, "ctrl": 0x1D, "a": 0x1E,
    "s": 0x1F, "d": 0x20, "f": 0x21, "g": 0x22, "h": 0x23, "j": 0x24, "k": 0x25,
    "l": 0x26, "shift": 0x2A, "z": 0x2C, "x": 0x2D, "c": 0x2E, "v": 0x2F, "b": 0x30,
    "n": 0x31, "m": 0x32, ",": 0x33, ".": 0x34, "/": 0x35, "rshift": 0x36, "alt": 0x38,
    "space": 0x39, "f1": 0x3B, "f2": 0x3C, "f3": 0x3D, "f4": 0x3E, "f5": 0x3F,
    "f6": 0x40, "f7": 0x41, "f8": 0x42, "f9": 0x43, "f10": 0x44, "f11": 0x57, "f12": 0x58,
    "up": 0x48, "left": 0x4B, "right": 0x4D, "down": 0x50, "pageup": 0x49, "pagedown": 0x51,
}
EXTENDED = {"up", "left", "right", "down", "pageup", "pagedown"}
MOVEMENT = {"w", "a", "s", "d"}


def check(key: str) -> str:
    """Normalizza un nome di tasto; solleva ValueError se non esiste."""
    k = str(key).strip().lower()
    if k in SCAN or k in MOUSE:
        return k
    raise ValueError(f"tasto sconosciuto: {key!r}")


# ==============================================================================
# Impostazioni predefinite; un config.json accanto allo script puo' cambiarle.
# ==============================================================================

DEFAULTS = {
    "window_title": "Roblox", "region": None, "server_privato": False, "assist": 2,
    "sempre_in_movimento": True, "fps": 60, "work_width": 800, "soglia_bloccato": 0.8,
    "panic_key": "f8",
    "camera": {"mode": "rmb", "deg_per_count": 0.3, "latency": 0.05, "fov_v": 70},
    "openvocab": {"enabled": False, "model": "yolov8s-world.pt", "confidence": 0.15},
    "keys": {},
}


def load_config(path: Path) -> dict:
    data = {}
    if Path(path).exists():
        try:
            data = json.loads(Path(path).read_text("utf-8-sig"))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"config.json non valido, riga {exc.lineno}: {exc.msg}")
    cfg = {**DEFAULTS, **data}
    for group in ("camera", "openvocab"):
        cfg[group] = {**DEFAULTS[group], **data.get(group, {})}
    if cfg["assist"] not in (0, 1, 2):
        raise SystemExit("config.json: assist deve essere 0, 1 oppure 2")
    return cfg


def save_calibration(result: dict, mode: str, path: Path):
    """Un file a parte, cosi' config.json resta solo del proprietario."""
    data = json.loads(path.read_text("utf-8")) if path.exists() else {}
    path.parent.mkdir(parents=True, exist_ok=True)
    data[mode] = {k: result[k] for k in ("deg_per_count", "latency")}
    data["mode"] = mode
    path.write_text(json.dumps(data, indent=2), "utf-8")


def load_calibration(path: Path) -> dict:
    """Ultima misura riuscita, con la modalita' di camera che ha funzionato davvero."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text("utf-8"))
        return {**data[data["mode"]], "measured_mode": data["mode"]}
    except (json.JSONDecodeError, KeyError):
        return {}


# ==============================================================================
# Collegamento con il computer: cattura schermo, tastiera, mouse.
# ==============================================================================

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


# ==============================================================================
# Le "mani": tasti tenuti premuti, tocchi con rilascio automatico, macro non bloccanti.
# ==============================================================================

def parse_macro(text: str, keymap: dict | None = None) -> list[tuple]:
    """Trasforma una macro testuale in eventi (istante, 'down'|'up'|'wheel', tasto).

    Sintassi, elementi separati da spazi:
      m1            tocco (50 ms)          m1:120        tocco di 120 ms
      space+m1      premuti insieme        m1*4          ripetuto 4 volte
      wait:200      pausa di 200 ms        wheel:3       rotella (negativo = giu')
    I nomi possono essere tasti (q, 1, space, m1...) o azioni del profilo (block, dash...).
    """
    keymap = keymap or {}
    events, t = [], 0.0
    for token in str(text).split():
        body, _, times = token.partition("*")
        repeat = int(times) if times else 1
        if not 1 <= repeat <= 100:
            raise ValueError(f"ripetizione non valida in {token!r}")
        name, _, arg = body.partition(":")
        for _ in range(repeat):
            if name == "wait":
                t += _millis(arg, token)
            elif name == "wheel":
                events.append((t, "wheel", int(arg)))
                t += 0.03
            else:
                chord = [check(keymap.get(k, k)) for k in name.split("+")]
                duration = _millis(arg, token) if arg else 0.05
                for i, k in enumerate(chord):  # leggero sfasamento: l'ordine deve essere leggibile dal gioco
                    events.append((t + i * 0.02, "down", k))
                t += duration + (len(chord) - 1) * 0.02
                events.extend((t, "up", k) for k in reversed(chord))
                t += 0.04
    if t > 30:
        raise ValueError("macro troppo lunga (massimo 30 secondi)")
    return events


def _millis(arg: str, token: str) -> float:
    try:
        value = float(arg)
    except ValueError:
        raise ValueError(f"durata mancante o non valida in {token!r}") from None
    if not 0 <= value <= 10000:
        raise ValueError(f"durata fuori limite in {token!r}")
    return value / 1000.0


class Hands:
    """Unico punto che preme tasti: sa sempre cosa e' premuto e puo' rilasciare tutto."""

    def __init__(self, backend):
        self.b = backend
        self.down: set[str] = set()
        self._since: dict[str, float] = {}
        self._wanted: set[str] = set()   # tenuti premuti dal comando corrente
        self._owned: dict[str, float] = {}  # tocchi: tasto -> istante di rilascio
        self._macro: list[tuple] = []
        self._macro_start = 0.0
        self._macro_keys: set[str] = set()
        self._double: dict[str, float] = {}  # doppio tocco in corso: tasto -> fine
        self.aimed = None                # tasto del mouse diretto a un punto preciso: non ricentrare

    # -- primitive
    def _press(self, key):
        if key not in self.down:
            if key in MOUSE and key != self.aimed:
                self._cursor_on_game()
            self.b.key(key, True)
            self.down.add(key)
            self._since[key] = self.b.now()

    def _cursor_on_game(self):
        """Un clic con il cursore fuori dalla zona di gioco finirebbe su un'altra finestra."""
        at = self.b.cursor()
        if at and not (0.2 < at[0] < 0.8 and 0.2 < at[1] < 0.8):
            self.b.point(0.5, 0.5)

    def held_for(self, key) -> float:
        """Secondi da cui il tasto e' premuto (0 se non lo e')."""
        return self.b.now() - self._since[key] if key in self.down else 0.0

    def _release(self, key):
        if key in self.down:
            self.b.key(key, False)
            self.down.discard(key)

    def tap(self, key: str, ms: float = 50):
        key = check(key)
        if key in self.down:  # gia' giu': il gioco vedrebbe un solo tocco
            self._release(key)
        self._press(key)
        self._owned[key] = self.b.now() + ms / 1000.0

    # -- macro
    @property
    def busy(self) -> bool:
        return bool(self._macro)

    def run_macro(self, events: list[tuple]):
        self.cancel_macro()
        self._macro = sorted(events, key=lambda e: e[0])
        self._macro_start = self.b.now()

    def cancel_macro(self):
        self._macro = []
        for key in list(self._macro_keys):
            self._release(key)
        self._macro_keys.clear()

    # -- ciclo
    def hold(self, keys):
        self._wanted = {check(k) for k in keys}

    def double_tap_hold(self, key: str):
        """Doppio tocco e poi tenuto (corsa con W-W in The Strongest Battlegrounds)."""
        if key in self.down or key in self._double:
            return
        now = self.b.now()
        self._press(key)
        self._owned[key] = now + 0.05
        self._double[key] = now + 0.12

    def update(self):
        now = self.b.now()
        while self._macro and now - self._macro_start >= self._macro[0][0]:
            _, kind, key = self._macro.pop(0)
            if kind == "wheel":
                self.b.wheel(key)
            elif kind == "down":
                if key in self.down:
                    self._release(key)
                self._press(key)
                self._macro_keys.add(key)
            else:
                self._release(key)
                self._macro_keys.discard(key)
        for key, until in list(self._owned.items()):
            if now >= until:
                del self._owned[key]
                self._release(key)
        for key, until in list(self._double.items()):
            if now >= until:
                del self._double[key]
        reserved = self._owned.keys() | self._macro_keys | self._double.keys()
        for key in list(self.down - self._wanted - reserved):
            self._release(key)
        for key in self._wanted - self.down - reserved:
            self._press(key)

    def release_all(self):
        self._macro, self._wanted = [], set()
        self._macro_keys.clear()
        self._owned.clear()
        self._double.clear()
        for key in list(self.down):
            self._release(key)


# ==============================================================================
# Visione veloce: trova bersagli nel fotogramma e misura i segnali utili ai riflessi.
# ==============================================================================

# Intervalli HSV di OpenCV (tinta 0-179)
COLORS = {
    "red": [((0, 130, 90), (8, 255, 255)), ((172, 130, 90), (179, 255, 255))],
    "orange": [((9, 140, 110), (20, 255, 255))],
    "yellow": [((21, 120, 120), (34, 255, 255))],
    "green": [((38, 90, 70), (82, 255, 255))],
    "cyan": [((83, 90, 90), (98, 255, 255))],
    "blue": [((99, 110, 70), (125, 255, 255))],
    "purple": [((126, 80, 70), (155, 255, 255))],
    "white": [((0, 0, 225), (179, 30, 255))],
}
_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


def clean_name(name: str) -> str:
    """Nome usabile come file; evita anche percorsi come '../x'."""
    name = str(name).strip().lower().replace(" ", "_")
    if not _NAME.match(name):
        raise ValueError(f"nome non valido: {name!r} (lettere minuscole, numeri, _ e -)")
    return name


@dataclass
class Detection:
    name: str
    x: float
    y: float
    w: float
    h: float
    score: float
    t: float            # istante di cattura del fotogramma in cui e' stato visto
    frame_h: int = 1
    frame_w: int = 1

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2

    @property
    def size(self):
        """Altezza come frazione dello schermo: cresce quando ci si avvicina."""
        return self.h / self.frame_h

    def as_dict(self):
        return {"name": self.name, "box": [round(v) for v in (self.x, self.y, self.w, self.h)],
                "size": round(self.size, 3), "score": round(float(self.score), 2)}


def _bins(hsv: np.ndarray) -> np.ndarray:
    """Indice 0-863 per pixel: 24 tinte x 6 saturazioni x 6 luminosita'."""
    h = (hsv[:, :, 0] * (24 / 180.0)).astype(np.int32)
    s = (hsv[:, :, 1] // 43).astype(np.int32)
    v = (hsv[:, :, 2] // 43).astype(np.int32)
    return (np.minimum(h, 23) * 6 + np.minimum(s, 5)) * 6 + np.minimum(v, 5)


def _signature(patch: np.ndarray) -> np.ndarray:
    hist = np.bincount(_bins(cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)).ravel(), minlength=864)
    return hist.astype(np.float32) / max(1, hist.sum())


def _similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Coefficiente di Bhattacharyya: 1 = stessi colori, 0 = nessun colore in comune."""
    return float(np.sqrt(a * b).sum())


def _boxes(mask: np.ndarray, min_area: float):
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    return [tuple(int(v) for v in stats[i]) for i in range(1, count) if stats[i, 4] >= min_area]


class TargetStore:
    """Bersagli, stati e barre imparati per un gioco, salvati su disco."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.targets: dict[str, dict] = {}
        self.regions: dict[str, dict] = {}
        self._load()

    # -- apprendimento
    def learn_target(self, name, frame, box, kind="object"):
        """kind 'object' = cosa nel mondo 3D; 'hud' = icona/scritta fissa dell'interfaccia."""
        if kind not in ("object", "hud"):
            raise ValueError("kind deve essere 'object' oppure 'hud'")
        name = clean_name(name)
        x, y, w, h = clip_box(box, frame)
        patch = frame[y:y + h, x:x + w].copy()
        inside = _signature(patch)
        outside_mask = np.ones(frame.shape[:2], bool)
        outside_mask[y:y + h, x:x + w] = False
        bins = _bins(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV))
        outside = np.bincount(bins[outside_mask], minlength=864).astype(np.float32)
        outside /= max(1.0, outside.sum())
        sample = {"patch": patch, "sig": inside, "out": outside}
        entry = self.targets.setdefault(name, {"kind": kind, "samples": []})
        entry["kind"] = kind
        entry["samples"] = (entry["samples"] + [sample])[-6:]  # piu' esempi = piu' angolazioni
        self._prepare(entry)
        self._save_target(name)
        return {"name": name, "kind": kind, "samples": len(entry["samples"])}

    @staticmethod
    def _prepare(entry):
        """Tabella colore -> probabilita' di appartenere al bersaglio e non allo sfondo."""
        inside = np.mean([s["sig"] for s in entry["samples"]], axis=0)
        outside = np.mean([s["out"] for s in entry["samples"]], axis=0)
        entry["lut"] = (inside / (inside + 2.0 * outside + 1e-4)).astype(np.float32)
        entry["sig"] = inside
        entry["aspect"] = float(np.median([s["patch"].shape[0] / s["patch"].shape[1]
                                           for s in entry["samples"]]))

    def learn_state(self, region, label, frame, box):
        region, label = clean_name(region), clean_name(label)
        x, y, w, h = clip_box(box, frame)
        fh, fw = frame.shape[:2]
        entry = self.regions.get(region)
        if entry is None or entry.get("type") != "state":
            entry = self.regions[region] = {"type": "state", "labels": {}}
            entry["rect"] = [x / fw, y / fh, w / fw, h / fh]
        rx, ry, rw, rh = self._rect(entry, frame)  # sempre la stessa zona per tutte le etichette
        entry["labels"][label] = _signature(frame[ry:ry + rh, rx:rx + rw]).tolist()
        self._save_regions()
        return {"region": region, "labels": sorted(entry["labels"])}

    def learn_bar(self, name, frame, box):
        """Barra (vita, stamina...) da imparare quando e' PIENA."""
        name = clean_name(name)
        x, y, w, h = clip_box(box, frame)
        fh, fw = frame.shape[:2]
        hsv = cv2.cvtColor(frame[y:y + h, x:x + w], cv2.COLOR_BGR2HSV).reshape(-1, 3)
        self.regions[name] = {"type": "bar", "rect": [x / fw, y / fh, w / fw, h / fh],
                              "hsv": np.median(hsv, axis=0).tolist()}
        self._save_regions()
        return {"bar": name, "fill": self.bar(name, frame)}

    # -- lettura
    @staticmethod
    def _rect(entry, frame):
        fh, fw = frame.shape[:2]
        rx, ry, rw, rh = entry["rect"]
        return round(rx * fw), round(ry * fh), max(1, round(rw * fw)), max(1, round(rh * fh))

    def state(self, region, frame):
        """Etichetta piu' somigliante, oppure None se nessuna convince."""
        entry = self.regions.get(region)
        if not entry or entry["type"] != "state":
            return None
        x, y, w, h = self._rect(entry, frame)
        sig = _signature(frame[y:y + h, x:x + w])
        ranked = sorted(((_similarity(sig, np.asarray(ref, np.float32)), label)
                         for label, ref in entry["labels"].items()), reverse=True)
        if not ranked or ranked[0][0] < 0.55:
            return None
        if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 0.05:
            return None
        return ranked[0][1]

    def bar(self, name, frame):
        entry = self.regions.get(name)
        if not entry or entry["type"] != "bar":
            return None
        x, y, w, h = self._rect(entry, frame)
        hsv = cv2.cvtColor(frame[y:y + h, x:x + w], cv2.COLOR_BGR2HSV).astype(np.int32)
        ref = np.asarray(entry["hsv"])
        dh = np.abs(hsv[:, :, 0] - ref[0])
        dh = np.minimum(dh, 180 - dh)
        colored = ref[1] > 60
        ok = (np.abs(hsv[:, :, 1] - ref[1]) < 70) & (np.abs(hsv[:, :, 2] - ref[2]) < 70)
        if colored:
            ok &= dh < 12
        return round(float((ok.mean(axis=0) > 0.4).mean()), 3)

    def names(self):
        return {"targets": {n: {"kind": e["kind"], "samples": len(e["samples"])}
                            for n, e in self.targets.items()},
                "regions": {n: (sorted(e["labels"]) if e["type"] == "state" else "bar")
                            for n, e in self.regions.items()}}

    def forget(self, name):
        name = clean_name(name)
        known = name in self.targets or name in self.regions
        self.targets.pop(name, None)
        if self.regions.pop(name, None):
            self._save_regions()
        shutil.rmtree(self.folder / name, ignore_errors=True)
        return known

    # -- disco
    def _save_target(self, name):
        folder = self.folder / name
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        entry = self.targets[name]
        for i, sample in enumerate(entry["samples"]):
            ok, data = cv2.imencode(".png", sample["patch"])  # imwrite fallisce con percorsi non ASCII
            if ok:
                (folder / f"{i}.png").write_bytes(data.tobytes())
            np.save(folder / f"{i}.npy", sample["out"])
        (folder / "info.json").write_text(json.dumps({"kind": entry["kind"]}), "utf-8")

    def _save_regions(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "regions.json").write_text(json.dumps(self.regions), "utf-8")

    def _load(self):
        regions = self.folder / "regions.json"
        if regions.exists():
            self.regions = json.loads(regions.read_text("utf-8"))
        for info in sorted(self.folder.glob("*/info.json")):
            samples = []
            for png in sorted(info.parent.glob("*.png")):
                patch = cv2.imdecode(np.frombuffer(png.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
                out = png.with_suffix(".npy")
                if patch is not None and out.exists():
                    samples.append({"patch": patch, "sig": _signature(patch),
                                    "out": np.load(out, allow_pickle=False)})
            if samples:
                entry = {"kind": json.loads(info.read_text("utf-8"))["kind"], "samples": samples}
                self._prepare(entry)
                self.targets[info.parent.name] = entry


def clip_box(box, frame):
    fh, fw = frame.shape[:2]
    x, y, w, h = (round(float(v)) for v in box)
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(fw, x + w), min(fh, y + h)
    if x1 - x0 < 4 or y1 - y0 < 4:
        raise ValueError(f"riquadro troppo piccolo o fuori dallo schermo: {box} (schermo {fw}x{fh})")
    return x0, y0, x1 - x0, y1 - y0


class Vision:
    """Tiene la storia recente dei fotogrammi e calcola le percezioni solo quando servono."""

    def __init__(self, store: TargetStore, work_width=800, self_box=None, openvocab=None):
        self.store = store
        self.work_width = work_width
        self.self_box = self_box          # zona del proprio personaggio (frazioni), o None
        self.openvocab = openvocab
        self.frame = None
        self.t = 0.0
        self._small = None
        self._prev_small = None
        self._luma = deque(maxlen=240)
        self._sizes: dict[str, deque] = {}
        self._cache: dict[str, list] = {}
        self._hsv = self._bin_map = None
        self.change = 255.0               # quanto e' cambiata l'immagine dall'ultimo fotogramma

    # -- ciclo
    def update(self, raw: np.ndarray, t: float):
        h, w = raw.shape[:2]
        if w > self.work_width:
            raw = cv2.resize(raw, (self.work_width, round(h * self.work_width / w)),
                             interpolation=cv2.INTER_AREA)
        self.frame, self.t = raw, t
        self._cache.clear()
        self._hsv = self._bin_map = None
        self._prev_small = self._small
        self._small = cv2.cvtColor(cv2.resize(raw, (160, 90), interpolation=cv2.INTER_AREA),
                                   cv2.COLOR_BGR2GRAY)
        self._luma.append((t, float(self._small.mean())))
        if self._prev_small is not None:
            diff = cv2.absdiff(self._small, self._prev_small)
            diff[25:80, 55:105] = 0       # ignora il proprio personaggio, che si anima da fermo
            self.change = float(diff.mean())
        if self.openvocab:
            self.openvocab.submit(raw, t)
        return self

    @property
    def size(self):
        return self.frame.shape[1], self.frame.shape[0]

    def hsv(self):
        if self._hsv is None:
            self._hsv = cv2.cvtColor(self.frame, cv2.COLOR_BGR2HSV)
        return self._hsv

    # -- ricerca
    def knows(self, name: str) -> bool:
        if name.startswith("@"):
            return name == "@moving" or name[1:] in COLORS
        return name.lower().replace(" ", "_") in self.store.targets or bool(self.openvocab)

    def find_all(self, name: str) -> list[Detection]:
        if name not in self._cache:
            self._cache[name] = self._search(name)
        return self._cache[name]

    def find(self, name: str) -> Detection | None:
        found = self.find_all(name)
        if not found:
            return None
        best = max(found, key=lambda d: d.score * (0.3 + d.size))
        history = self._sizes.setdefault(name, deque(maxlen=60))
        if not history or history[-1][0] != best.t:
            history.append((best.t, best.size))
        return best

    def _search(self, name):
        fw, fh = self.size
        if name == "@moving":
            raw = self._moving()
        elif name.startswith("@"):
            if name[1:] not in COLORS:
                raise ValueError(f"colore sconosciuto {name!r}; disponibili: {', '.join(COLORS)}")
            raw = self._color(name[1:])
        elif name.lower().replace(" ", "_") in self.store.targets:
            entry = self.store.targets[name.lower().replace(" ", "_")]
            raw = self._template(entry) if entry["kind"] == "hud" else self._learned(entry)
        elif self.openvocab:
            return [Detection(name, *box, score, t, fh, fw)
                    for box, score, t in self.openvocab.latest(name, self.t)]
        else:
            raise ValueError(f"bersaglio {name!r} non imparato: fai uno screenshot e usa learn_target")
        found = [Detection(name, *box, score, self.t, fh, fw) for box, score in raw]
        return [d for d in found if not self._is_self(d)]

    def _is_self(self, d):
        if not self.self_box or not d.name.startswith("@"):
            return False
        x, y, w, h = self.self_box
        return x <= d.cx / d.frame_w <= x + w and y <= d.cy / d.frame_h <= y + h

    def _color(self, color):
        mask = np.zeros(self.frame.shape[:2], np.uint8)
        for low, high in COLORS[color]:
            mask |= cv2.inRange(self.hsv(), np.array(low), np.array(high))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        area = mask.size
        return [((x, y, w, h), min(1.0, a / (w * h) * (0.5 + min(0.5, a / area * 50))))
                for x, y, w, h, a in _boxes(mask, area * 0.0003) if a / (w * h) > 0.3]

    def _learned(self, entry):
        """Colori caratteristici del bersaglio -> macchie -> verifica con l'istogramma."""
        if self._bin_map is None:
            self._bin_map = _bins(self.hsv())
        prob = entry["lut"][self._bin_map]
        mask = (cv2.blur(prob, (3, 3)) > 0.45).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        out = []
        candidates = sorted(_boxes(mask, 30), key=lambda b: -b[4])[:12]
        for x, y, w, h, area in candidates:
            fill = area / (w * h)
            ratio = (h / w) / entry["aspect"]
            shape = min(ratio, 1 / ratio)
            match = _similarity(_signature(self.frame[y:y + h, x:x + w]), entry["sig"])
            score = match * (0.6 + 0.4 * fill) * (0.7 + 0.3 * shape)
            if score > 0.45:
                out.append(((x, y, w, h), score))
        return out

    def _template(self, entry):
        """Elementi fissi dell'interfaccia: confronto diretto, con piccole variazioni di scala."""
        gray = cv2.cvtColor(self.frame, cv2.COLOR_BGR2GRAY)
        best = None
        for sample in entry["samples"]:
            patch = cv2.cvtColor(sample["patch"], cv2.COLOR_BGR2GRAY)
            for scale in (1.0, 0.9, 1.1):
                tpl = patch if scale == 1.0 else cv2.resize(patch, None, fx=scale, fy=scale)
                h, w = tpl.shape
                if h >= gray.shape[0] or w >= gray.shape[1] or tpl.std() < 2:
                    continue
                _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED))
                if score > 0.72 and (best is None or score > best[1]):
                    best = ((x, y, w, h), float(score))
                if score > 0.95:
                    return [best]
        return [best] if best else []

    def _moving(self):
        if self._prev_small is None:
            return []
        a, b = self._prev_small.astype(np.float32), self._small.astype(np.float32)
        (dx, dy), _ = cv2.phaseCorrelate(a, b)
        moved = cv2.warpAffine(a, np.float32([[1, 0, dx], [0, 1, dy]]), (160, 90),
                               borderMode=cv2.BORDER_REPLICATE)
        mask = (cv2.blur(np.abs(b - moved), (3, 3)) > 14).astype(np.uint8)
        mask = cv2.dilate(mask, np.ones((3, 3), np.uint8))
        if mask.mean() > 0.35:            # troppo movimento: non distinguibile dalla camera
            return []
        sx, sy = self.size[0] / 160, self.size[1] / 90
        return [((x * sx, y * sy, w * sx, h * sy), min(1.0, 0.4 + a_ / 300))
                for x, y, w, h, a_ in _boxes(mask, 12)]

    # -- segnali per i riflessi
    def flicker(self, window=1.2):
        """Luci che tremano (Rush/Ambush/Blitz in DOORS): almeno 4 inversioni ampie in ~1 s."""
        values = [v for t, v in self._luma if t >= self.t - window]
        if len(values) < 8:
            return False
        mean = max(8.0, sum(values) / len(values))
        turns, anchor, direction = 0, values[0], 0
        for v in values[1:]:
            if abs(v - anchor) > 0.12 * mean:
                new = 1 if v > anchor else -1
                if direction and new != direction:
                    turns += 1
                direction, anchor = new, v
            elif direction and (v - anchor) * direction > 0:
                anchor = v
        return turns >= 4

    def darkness(self):
        return self._luma[-1][1] / 255.0 if self._luma else 1.0

    def tint(self, color):
        """Frazione dello schermo coperta da un colore."""
        mask = np.zeros(self.frame.shape[:2], np.uint8)
        for low, high in COLORS[color]:
            mask |= cv2.inRange(self.hsv(), np.array(low), np.array(high))
        return float(mask.mean() / 255.0)

    def approaching(self, name, growth=1.25, window=0.5):
        if not self.find(name):
            return False
        sizes = [(t, s) for t, s in self._sizes[name] if t >= self.t - window]
        return len(sizes) >= 3 and sizes[-1][1] > sizes[0][1] * growth


# ==============================================================================
# Rilevatore a vocabolario aperto (opzionale): cerca oggetti descritti a parole.
# ==============================================================================

class OpenVocab:
    def __init__(self, model_name="yolov8s-world.pt", confidence=0.15, model=None):
        if model is None:
            from ultralytics import YOLO

            model = YOLO(model_name)
        self.model, self.confidence = model, confidence
        self.words: list[str] = []
        self._used: dict[str, float] = {}
        self._loaded: list[str] = []
        self._frame = None
        self._results: dict[str, tuple] = {}
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = False
        self.error = None
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def submit(self, frame, t):
        with self._lock:
            self._frame = (frame, t)
        if self.words:
            self._wake.set()

    def latest(self, word, now, max_age=0.6):
        with self._lock:
            self._used[word] = now
            if word not in self.words:
                self.words = sorted(self.words + [word])
                self._wake.set()
            t, boxes = self._results.get(word, (0, []))
        return [(box, score, t) for box, score in boxes] if now - t <= max_age else []

    def _loop(self):
        while not self._stop:
            self._wake.wait(0.5)
            self._wake.clear()
            with self._lock:
                job, self._frame = self._frame, None
                if job:  # dimentica le parole non richieste da 10 s: meno classi = piu' veloce
                    self.words = [w for w in self.words if job[1] - self._used.get(w, 0) < 10]
                words = list(self.words)
            if not job or not words:
                continue
            try:
                if words != self._loaded:
                    self.model.set_classes(words)
                    self._loaded = words
                self._store(self.model.predict(job[0], conf=self.confidence, verbose=False)[0], job[1], words)
            except Exception as exc:  # il gioco deve continuare anche se il modello fallisce
                self.error = f"{type(exc).__name__}: {exc}"
                time.sleep(1.0)

    def _store(self, result, t, words):
        found = {w: [] for w in words}
        for xyxy, conf, cls in zip(result.boxes.xyxy.tolist(), result.boxes.conf.tolist(),
                                   result.boxes.cls.tolist()):
            x0, y0, x1, y1 = xyxy
            found[words[int(cls)]].append(((x0, y0, x1 - x0, y1 - y0), conf))
        with self._lock:
            for word, boxes in found.items():
                self._results[word] = (t, boxes)

    def close(self):
        self._stop = True
        self._wake.set()
        self._thread.join(timeout=3)


# ==============================================================================
# Camera: porta un bersaglio al centro compensando il ritardo tra mouse e immagine.
# ==============================================================================

class Camera:
    MAX_COUNTS = 400  # per ciclo: oltre, alcuni giochi scartano il movimento

    def __init__(self, backend, cfg: dict):
        self.b = backend
        self.mode = cfg.get("mode", "rmb")
        if self.mode not in ("rmb", "locked"):
            raise ValueError("camera.mode deve essere 'rmb' oppure 'locked'")
        self.deg_per_count = float(cfg.get("deg_per_count", 0.3))
        self.latency = float(cfg.get("latency", 0.05))
        self.fov_v = float(cfg.get("fov_v", 70))
        self.pitch = 0.0                   # stima, 0 = orizzonte, positivo = verso l'alto
        self._sent = deque(maxlen=400)     # (istante, yaw, pitch) gia' inviati
        self._rest = [0.0, 0.0]            # frazioni di conteggio non ancora inviate
        self._active_until = -1.0
        self.muted = False                 # vero mentre un riflesso ha il controllo della camera
        self.button_ready = lambda: True   # il motore la sostituisce: il tasto destro e' gia' giu'?

    @property
    def wants_button(self) -> bool:
        """Vero se in questo momento serve tenere premuto il tasto destro."""
        return self.mode == "rmb" and self.b.now() < self._active_until

    def fov_h(self, w, h):
        return math.degrees(2 * math.atan(math.tan(math.radians(self.fov_v / 2)) * w / h))

    def angles(self, det):
        """Angolo (yaw, pitch) tra il centro dello schermo e il bersaglio nel suo fotogramma."""
        f = (det.frame_h / 2) / math.tan(math.radians(self.fov_v / 2))
        return (math.degrees(math.atan((det.cx - det.frame_w / 2) / f)),
                math.degrees(math.atan((det.frame_h / 2 - det.cy) / f)))

    def unseen(self, t_frame):
        """Rotazione gia' ordinata ma non ancora visibile nel fotogramma catturato a t_frame."""
        yaw = pitch = 0.0
        for t, y, p in reversed(self._sent):
            if t <= t_frame - self.latency:
                break
            yaw, pitch = yaw + y, pitch + p
        return yaw, pitch

    def error(self, det):
        yaw, pitch = self.angles(det)
        uy, up = self.unseen(det.t)
        return yaw - uy, pitch - up

    def track(self, det, gain=0.75, pitch_gain=0.6, deadzone=0.6):
        """Un passo verso il bersaglio; ritorna l'errore residuo in gradi."""
        yaw, pitch = self.error(det)
        if abs(yaw) > deadzone or abs(pitch) > deadzone * 2:
            self.look(yaw * gain, pitch * pitch_gain)
        return yaw, pitch

    def look(self, yaw: float, pitch: float = 0.0) -> bool:
        """Gira di `yaw` gradi (positivo = destra) e `pitch` gradi (positivo = su).

        Ritorna False se il movimento non e' partito: va richiesto di nuovo al ciclo dopo.
        """
        if self.muted:
            return False
        if self.mode == "rmb" and not self.button_ready():
            self._active_until = self.b.now() + 0.35   # prima il tasto destro, poi il movimento
            return False
        target_pitch = max(-80.0, min(80.0, self.pitch + pitch))
        pitch = target_pitch - self.pitch
        cx = yaw / self.deg_per_count + self._rest[0]
        cy = -pitch / self.deg_per_count + self._rest[1]
        dx = int(max(-self.MAX_COUNTS, min(self.MAX_COUNTS, round(cx))))
        dy = int(max(-self.MAX_COUNTS, min(self.MAX_COUNTS, round(cy))))
        # il resto conserva solo la parte frazionaria: cio' che supera il massimo si ricalcola
        self._rest = [cx - round(cx), cy - round(cy)]
        if not dx and not dy:
            return True
        now = self.b.now()
        self._active_until = now + 0.35
        self.b.mouse_move(dx, dy)
        yaw, pitch = dx * self.deg_per_count, -dy * self.deg_per_count
        self._sent.append((now, yaw, pitch))
        self.pitch += pitch
        return True

    # -- calibrazione (bloccante: il motore deve essere fermo)
    def calibrate(self, grab, hands):
        """Misura gradi per conteggio e ritardo muovendo la camera di quantita' note."""
        hold = {"m2"} if self.mode == "rmb" else set()
        hands.hold(hold)
        hands.update()
        self.b.sleep(0.25)
        ratios, delays = [], []
        try:
            counts = 4                      # cresce finche' lo spostamento e' ben misurabile
            while counts <= 256:
                shift, trust, _ = self._probe(grab, counts)
                self._probe(grab, -counts)
                if trust > 0.15 and abs(shift) >= 0.02 * self._probe_width:
                    break
                counts *= 2
            else:
                counts = 0
            for signed in (counts, -counts) * 3 if counts else ():
                shift, trust, delay = self._probe(grab, signed)
                f = (self._probe_height / 2) / math.tan(math.radians(self.fov_v / 2))
                if trust > 0.12 and abs(shift) > 2:
                    ratios.append(-math.degrees(math.atan(shift / f)) / signed)
                    if delay is not None:
                        delays.append(delay)
        finally:
            hands.hold(set())
            hands.update()
        if len(ratios) < 3 or not 0.005 < abs(float(np.median(ratios))) < 3:
            raise RuntimeError("calibrazione fallita: l'immagine non ruota con il mouse. Entra nel gioco, "
                               "stai in un punto con sfondo visibile e controlla camera.mode")
        ratio = float(np.median(ratios))
        if ratio < 0:
            raise RuntimeError("la camera gira al contrario: disattiva l'inversione del mouse in Roblox")
        self.deg_per_count = round(ratio, 5)
        if delays:
            self.latency = round(min(0.25, float(np.median(delays))), 4)
        self._level(hands)
        return {"deg_per_count": self.deg_per_count, "latency": self.latency, "samples": len(ratios)}

    def _probe(self, grab, counts):
        """Muove di `counts` e misura (spostamento in pixel, affidabilita', ritardo)."""
        before = _gray(grab())
        self._probe_height, self._probe_width = before.shape
        t0, delay, after = self.b.now(), None, before
        self.b.mouse_move(counts, 0)
        while self.b.now() - t0 < 0.3:
            self.b.sleep(0.005)
            t = self.b.now()
            after = _gray(grab())
            if delay is None and cv2.absdiff(before, after).mean() > 1.0:
                delay = t - t0
        return (*_shift(before, after), delay)

    def _level(self, hands):
        """Porta la camera al limite basso e poi quasi all'orizzonte: da qui il pitch e' noto."""
        hands.hold({"m2"} if self.mode == "rmb" else set())
        hands.update()
        self.b.sleep(0.15)                 # il gioco blocca il cursore solo un attimo dopo la pressione
        try:
            for degrees in (-170, 70):
                left = round(-degrees / self.deg_per_count)
                while left:
                    step = max(-self.MAX_COUNTS, min(self.MAX_COUNTS, left))
                    self.b.mouse_move(0, step)
                    self.b.sleep(0.02)
                    left -= step
            self.b.sleep(0.08)             # lascia arrivare l'ultimo movimento prima di rilasciare
        finally:
            hands.hold(set())
            hands.update()
        self.pitch = -10.0
        self._sent.clear()


def _gray(frame):
    h, w = frame.shape[:2]
    if w > 640:
        frame = cv2.resize(frame, (640, round(h * 640 / w)), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)


def _shift(before, after):
    """Spostamento orizzontale in pixel, misurato sulla fascia alta (senza il personaggio)."""
    h, w = before.shape
    band = slice(int(h * 0.12), int(h * 0.45))
    a, b = before[band].astype(np.float32), after[band].astype(np.float32)
    window = cv2.createHanningWindow((a.shape[1], a.shape[0]), cv2.CV_32F)
    (dx, _), trust = cv2.phaseCorrelate(a, b, window)
    return dx, trust


# ==============================================================================
# Obiettivi: cosa fa il corpo tra una decisione dell'AI e la successiva.
# ==============================================================================

@dataclass
class Command:
    hold: set = field(default_factory=set)
    run: bool = False


class Goal:
    kind = "?"

    def __init__(self, timeout: float = 0):
        self.timeout = float(timeout)
        self.deadline = None      # istante assoluto: resta lo stesso se l'obiettivo viene ripreso
        self.started = None
        self.result = None

    def tick(self, e, cmd) -> bool:
        if self.started is None:
            self.started = e.now
            if self.deadline is None and self.timeout:
                self.deadline = e.now + self.timeout
            self.begin(e)
        if self.deadline and e.now > self.deadline:
            self.result = "timeout"
            return True
        return self.step(e, cmd)

    def begin(self, e):
        pass

    def step(self, e, cmd) -> bool:
        raise NotImplementedError

    def describe(self):
        return {"kind": self.kind}


class Still(Goal):
    """Fermo immobile."""
    kind = "still"

    def step(self, e, cmd):
        return False


class Walk(Goal):
    """Tiene premuti dei tasti (es. 'w' oppure 'w+d')."""
    kind = "walk"

    def __init__(self, keys="w", run=False, **kw):
        super().__init__(**kw)
        self.keys, self.run = str(keys), bool(run)

    def step(self, e, cmd):
        cmd.hold |= {e.key(k) for k in self.keys.split("+") if k}
        cmd.run = self.run
        return False

    def describe(self):
        return {"kind": self.kind, "keys": self.keys}


class Explore(Goal):
    """Si muove sempre, guarda intorno e si sblocca da solo contro i muri."""
    kind = "explore"

    def __init__(self, run=True, **kw):
        super().__init__(**kw)
        self.run = bool(run)
        self.dodge_until = self.recent_until = self.next_glance = 0.0
        self.turns, self.side = 0, 1

    def step(self, e, cmd):
        cmd.hold.add("w")
        cmd.run = self.run
        if abs(e.camera.pitch + 8) > 6:
            e.camera.look(0, (-8 - e.camera.pitch) * 0.1)
        if e.stuck and e.now >= self.dodge_until:
            e.reset_stuck()
            if e.now > self.recent_until:            # primo tentativo: salto e passo laterale
                e.hands.tap(e.key("jump"), 120)
                self.dodge_until, self.recent_until = e.now + 0.55, e.now + 2.2
            else:                                    # ancora bloccato: cambio direzione
                e.turn(self.side * (80 + 25 * (self.turns % 4)))
                self.turns += 1
                self.side = -self.side
                self.recent_until, self.next_glance = 0.0, e.now + 2.2
                e.emit("stuck", action="turn")
        if e.now < self.dodge_until:
            cmd.hold = {"d" if self.side > 0 else "a"}
            cmd.run = False
        elif e.now >= self.next_glance:
            self.next_glance = e.now + 2.2
            e.turn(self.side * 35)
            self.side = -self.side
        return False


class Find(Goal):
    """Gira a 360 gradi cercando il bersaglio; se non c'e' si sposta e riprova."""
    kind = "find"
    SPIN = 300.0        # gradi al secondo

    def __init__(self, target="", then="track", move=True, **kw):
        kw.setdefault("timeout", 45)
        super().__init__(**kw)
        if not target:
            raise ValueError("find: manca 'target'")
        self.target, self.then, self.move = str(target), str(then), bool(move)
        self.spun, self.layer = 0.0, 0
        self.walk_until, self.walker = 0.0, Explore()
        self.last = None

    def begin(self, e):
        e.require_target(self.target)

    def step(self, e, cmd):
        det = e.vision.find(self.target)
        if det:
            e.emit("found", target=self.target, seconds=round(e.now - self.started, 2), **_brief(det))
            e.camera.track(det)
            if self.then == "goto":
                e.replace_goal(Goto(self.target))
            elif self.then == "track":
                e.replace_goal(Track(self.target))
            self.result = "found"
            return True
        if e.now < self.walk_until:
            self.walker.tick(e, cmd)
            return False
        dt = min(0.05, e.dt)
        speed = 120.0 if e.vision.openvocab and not self.target.startswith("@") else self.SPIN
        pitch = (-8, -30, 15)[self.layer % 3]
        if e.camera.look(speed * dt, (pitch - e.camera.pitch) * 0.2):
            self.spun += speed * dt
        if self.move and self.layer:    # dal secondo giro in poi cerca camminando
            cmd.hold.add("w")
        if self.spun >= 375:
            self.spun, self.layer = 0.0, self.layer + 1
            if self.layer % 3 == 0 and self.move:
                self.walk_until = e.now + 3.0
        return False

    def describe(self):
        return {"kind": self.kind, "target": self.target}


class Track(Goal):
    """Tiene il bersaglio al centro dello schermo."""
    kind = "track"

    def __init__(self, target="", **kw):
        super().__init__(**kw)
        if not target:
            raise ValueError(f"{self.kind}: manca 'target'")
        self.target = str(target)
        self.seen = None
        self.yaw_error = 0.0

    def begin(self, e):
        e.require_target(self.target)
        self.seen = e.now

    def aim(self, e):
        det = e.vision.find(self.target)
        if det:
            self.seen = e.now
            self.yaw_error, _ = e.camera.track(det)
        return det

    def lost(self, e, patience=0.8):
        return e.now - self.seen > patience

    def step(self, e, cmd):
        self.aim(e)
        if self.lost(e):
            e.emit("lost", target=self.target)
            e.replace_goal(Find(self.target, then="track"))
            return True
        return False

    def describe(self):
        return {"kind": self.kind, "target": self.target, "yaw_error": round(self.yaw_error, 1)}


class Goto(Track):
    """Raggiunge il bersaglio e, se richiesto, preme un tasto (es. interact)."""
    kind = "goto"

    def __init__(self, target="", stop_size=0.35, interact="", run=True, hold_ms=60, stay=0, **kw):
        kw.setdefault("timeout", 40)
        super().__init__(target=target, **kw)
        self.stop_size, self.interact = float(stop_size), str(interact)
        self.run, self.hold_ms = bool(run), float(hold_ms)
        self.stay, self.stay_until = float(stay), None   # secondi da restare immobili dopo l'arrivo
        self.last_size, self.side = 0.0, 1
        self.dodges, self.dodge_until = 0, 0.0

    def step(self, e, cmd):
        if self.stay_until:             # nascosto: un solo passo farebbe uscire dal nascondiglio
            return e.now > self.stay_until
        det = self.aim(e)
        if det:
            self.last_size = det.size
            if det.size >= self.stop_size and abs(self.yaw_error) < 12:
                return self.arrive(e)
        elif self.lost(e):
            if self.last_size > self.stop_size * 0.6:  # sparito perche' ci siamo sopra
                return self.arrive(e)
            e.emit("lost", target=self.target)
            self.search(e)
            return True
        if e.stuck:                     # aggira: passi laterali sempre piu' lunghi, due per lato
            e.reset_stuck()
            e.hands.tap(e.key("jump"), 120)
            if self.dodges and self.dodges % 2 == 0:
                self.side = -self.side
            self.dodges += 1
            self.dodge_until = e.now + 0.35 + 0.25 * min(self.dodges, 5)
        elif self.dodges and e.now > self.dodge_until + 3:
            self.dodges = 0
        if e.now < self.dodge_until:
            cmd.hold.add("d" if self.side > 0 else "a")
        elif abs(self.yaw_error) < 35:
            cmd.hold.add("w")
            cmd.run = self.run and self.last_size < self.stop_size * 0.7
        return False

    def search(self, e):
        search_again(e, type(self)(**self.params()), self)

    def params(self):
        return {"target": self.target, "stop_size": self.stop_size, "interact": self.interact,
                "run": self.run, "hold_ms": self.hold_ms, "stay": self.stay, "timeout": self.timeout}

    def arrive(self, e):
        if self.interact:
            e.hands.tap(e.key(self.interact), self.hold_ms)
        e.emit("arrived", target=self.target)
        self.result = "arrived"
        if self.stay:
            self.stay_until, self.deadline = e.now + self.stay, None
            return False
        return True


class Collect(Goto):
    """Raccoglie `count` oggetti uguali; ogni `every` li porta a `deliver`, se e' stato insegnato."""
    kind = "collect"

    def __init__(self, target="", count=1, done=0, deliver="", every=4, **kw):
        kw.setdefault("timeout", 0)
        if kw.pop("stay", 0):
            raise ValueError("'stay' vale solo per goto")
        super().__init__(target=target, **kw)
        self.deliver, self.every = str(deliver), max(1, int(every))
        self.carried, self.failed_searches = 0, 0
        self.count, self.done, self.pause_until = int(count), int(done), 0.0

    def params(self):
        return {**super().params(), "count": self.count, "done": self.done,
                "deliver": self.deliver, "every": self.every}

    def step(self, e, cmd):
        if e.now < self.pause_until:
            cmd.hold.add("w")       # attraversa l'oggetto: molti si prendono toccandoli
            self.seen = e.now
            return False
        det = e.vision.find(self.target)
        if det:
            self.failed_searches = 0
        if det and self.last_size > self.stop_size * 0.5 and det.size < self.last_size * 0.5:
            return self.arrive(e)   # quello vicino e' sparito e ora si vede il prossimo: preso al volo
        return super().step(e, cmd)

    def arrive(self, e):
        super().arrive(e)
        self.result = None
        self.done += 1
        self.carried += 1
        self.last_size, self.pause_until = 0.0, e.now + max(0.35, self.hold_ms / 1000 + 0.2)
        finished = self.done >= self.count
        if finished:
            self.result = "collected"
            e.emit("collected", target=self.target, count=self.done)
        if self.can_deliver(e) and (finished or self.carried >= self.every):
            self.go_deliver(e, resume=not finished)
            return True
        return finished

    def can_deliver(self, e):
        return bool(self.deliver and self.carried and e.vision.knows(self.deliver))

    def go_deliver(self, e, resume):
        trip = Goto(self.deliver, stop_size=0.2)
        if resume:
            e.replace_goal(type(self)(**self.params()))
            e.push_goal(trip)
        else:
            e.replace_goal(trip)

    def search(self, e):
        """Non se ne vedono altri: cerca un po', poi mette al sicuro quelli che ha gia' in mano."""
        if self.can_deliver(e) and self.failed_searches:
            return self.go_deliver(e, resume=True)
        resumed = type(self)(**self.params())
        resumed.carried, resumed.failed_searches = self.carried, self.failed_searches + 1
        search_again(e, resumed, self, patience=8 if self.can_deliver(e) else 0)

    def describe(self):
        return {**super().describe(), "done": self.done, "count": self.count}


class Flee(Goal):
    """Si gira dalla parte opposta al pericolo e scappa per `seconds` secondi."""
    kind = "flee"

    def __init__(self, target="", seconds=4, **kw):
        super().__init__(**kw)
        self.target, self.seconds = str(target), float(seconds)
        self.walker = Explore()
        self.turned = False

    def step(self, e, cmd):
        det = e.vision.find(self.target) if self.target and e.vision.knows(self.target) else None
        if det and not self.turned:
            yaw, _ = e.camera.error(det)
            e.turn(yaw - 180 if yaw > 0 else yaw + 180)
            self.turned = True
        self.walker.next_glance = e.now + 9
        self.walker.tick(e, cmd)
        self.result = "escaped"
        return e.now - self.started > self.seconds


class Fight(Track):
    """Duello: insegue, attacca con le combo del profilo, para e scatta quando subisce danni."""
    kind = "fight"
    versus = True

    def __init__(self, target="", close=0.45, combos=("combo",), **kw):
        super().__init__(target=target, **kw)
        self.close = float(close)
        self.combos = [combos] if isinstance(combos, str) else list(combos)
        self.turn_index, self.side, self.side_until = 0, 1, 0.0
        self.last_hp, self.guard_until, self.next_dash = None, 0.0, 0.0

    def step(self, e, cmd):
        det = self.aim(e)
        self._defend(e, cmd)
        if not det:
            if self.lost(e, 0.5) and not e.hands.busy:
                nxt = Fight(self.target, close=self.close, combos=self.combos)
                nxt.turn_index = self.turn_index
                search_again(e, nxt, self)
                return True
            return False
        if e.now < self.guard_until:
            return False
        if det.size < self.close:
            cmd.hold.add("w")
            cmd.run = True
            if e.now > self.next_dash and det.size > self.close * 0.45 and "dash_in" in e.profile.macros:
                self.next_dash = e.now + 5
                e.macro("dash_in")
        elif abs(self.yaw_error) < 20:
            if e.now > self.side_until:     # gira intorno all'avversario: piu' difficile da colpire
                self.side, self.side_until = -self.side, e.now + 0.7
            cmd.hold.add("d" if self.side > 0 else "a")
            if not e.hands.busy:
                e.macro(self.combos[self.turn_index % len(self.combos)])
                self.turn_index += 1
        return False

    def _defend(self, e, cmd):
        hp = e.vision.store.bar("health", e.vision.frame)
        if hp is None:
            return
        if self.last_hp is not None and self.last_hp - hp > 0.02 and e.now > self.guard_until:
            hard_hit = self.last_hp - hp > 0.12
            name = "evade" if hard_hit and "evade" in e.profile.macros else "guard"
            if name in e.profile.macros:
                e.macro(name, force=True)
                self.guard_until = e.now + 0.45
        self.last_hp = hp


def search_again(e, resumed, old, patience=0):
    """Cerca di nuovo il bersaglio perso e poi riprende lo stesso obiettivo, con la stessa scadenza."""
    search = Find(old.target, then="none", timeout=0)
    resumed.deadline = search.deadline = old.deadline
    if patience:
        search.deadline = min(e.now + patience, old.deadline or math.inf)
    e.replace_goal(resumed)
    e.push_goal(search)


def _brief(det):
    return {"size": round(det.size, 3), "score": round(float(det.score), 2)}


KINDS = {c.kind: c for c in (Still, Walk, Explore, Find, Track, Goto, Collect, Flee, Fight)}


def make_goal(spec: dict) -> Goal:
    spec = dict(spec)
    kind = spec.pop("kind", None)
    if kind not in KINDS:
        raise ValueError(f"obiettivo sconosciuto {kind!r}; disponibili: {', '.join(KINDS)}")
    try:
        return KINDS[kind](**spec)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"obiettivo {kind!r}: {exc}") from None


# ==============================================================================
# Regole-riflesso: "quando vedi X, fai subito Y", controllate a ogni fotogramma.
# ==============================================================================

WHEN = {"visible", "not_visible", "approaching", "state", "bar_below", "bar_above", "flicker",
        "dark", "tint", "stuck", "every"}
DO = {"freeze", "hold", "tap", "macro", "goal", "look", "pitch", "face", "face_away", "for"}


class Rule:
    def __init__(self, spec: dict):
        self.name = str(spec.get("name") or "")
        self.when, self.do = dict(spec.get("when") or {}), dict(spec.get("do") or {})
        if not self.name or not self.when or not self.do:
            raise ValueError("una regola richiede name, when e do")
        for given, known in ((self.when, WHEN), (self.do, DO)):
            unknown = set(given) - known
            if unknown:
                raise ValueError(f"regola {self.name!r}: voci sconosciute {sorted(unknown)}")
        self.priority = float(spec.get("priority", 50))
        self.cooldown = float(spec.get("cooldown", 0.3))
        self.versus = bool(spec.get("versus", False))
        self.source = spec
        self.last_fire = -1e9
        self.until = -1e9
        self.fires = 0

    def true_now(self, e) -> bool:
        return all(self._check(e, kind, value) for kind, value in self.when.items())

    def _check(self, e, kind, value):
        v = e.vision
        if kind in ("visible", "not_visible", "approaching"):
            name, size = value if isinstance(value, (list, tuple)) else (value, 0)
            if not v.knows(name):      # bersaglio non ancora imparato: la regola dorme
                return False
            if kind == "approaching":
                return v.approaching(name)
            det = v.find(name)
            seen = bool(det and det.size >= size)
            return seen if kind == "visible" else not seen
        if kind == "state":
            return v.store.state(value[0], v.frame) == value[1]
        if kind in ("bar_below", "bar_above"):
            fill = v.store.bar(value[0], v.frame)
            return fill is not None and (fill < value[1] if kind == "bar_below" else fill > value[1])
        if kind == "flicker":
            return v.flicker() == bool(value)
        if kind == "dark":
            return v.darkness() < value
        if kind == "tint":
            return v.tint(value[0]) > value[1]
        if kind == "stuck":
            return e.stuck == bool(value)
        return e.now - self.last_fire >= float(value)     # every

    def missing(self, e) -> list[str]:
        """Cosa manca perche' la regola possa funzionare (da imparare con learn_*)."""
        need = []
        for kind, value in self.when.items():
            name = value[0] if isinstance(value, (list, tuple)) else value
            if kind in ("visible", "not_visible", "approaching") and not e.vision.knows(name):
                need.append(name)
            elif kind == "state":
                labels = e.vision.store.regions.get(name, {}).get("labels", {})
                if value[1] not in labels:
                    need.append(f"{name}={value[1]}")
            elif kind in ("bar_below", "bar_above") and name not in e.vision.store.regions:
                need.append(name)
        return need


# ==============================================================================
# Il motore: un ciclo a ~60 Hz che vede, decide e agisce tra una risposta dell'AI e l'altra.
# ==============================================================================

ASSIST = {0: "solo comandi manuali", 1: "obiettivi (trova, vai, esplora)", 2: "obiettivi + riflessi"}

CAMERA_ACTIONS = {"pitch", "face", "face_away", "look"}


class Engine:
    def __init__(self, backend, profile, vision, cfg):
        self.b, self.profile, self.vision, self.cfg = backend, profile, vision, cfg
        self.hands = Hands(backend)
        camera_cfg = dict(cfg["camera"])
        camera_cfg["mode"] = camera_cfg.get("measured_mode") or profile.camera_mode or camera_cfg["mode"]
        self.camera = Camera(backend, camera_cfg)
        self.camera.button_ready = lambda: self.hands.held_for("m2") > 0.045
        self.assist = int(cfg.get("assist", 2))
        self.private = cfg.get("server_privato") is True
        self.keys = {**profile.keys, **cfg["keys"].get(profile.id, {})}
        self.now = backend.now()
        self.dt = 1 / 60
        self.fps = 0.0
        self.ticks = 0
        self.stuck = False
        self._still_since = None
        self._turn_left = self._tilt_left = 0.0
        self.goals = []
        self._waiting = None             # obiettivo della fase, in attesa che l'AI insegni il bersaglio
        self.phase = None
        self.rules: list[Rule] = []
        self.custom: dict[str, Rule] = {}
        self.events = deque(maxlen=300)
        self._event_id = 0
        self._new_event = threading.Condition()
        self.lock = threading.RLock()
        self.paused = None
        self.failure = None
        self._thread = None
        self._running = False
        self.set_phase(profile.default_phase)

    # ------------------------------------------------------------ comandi
    def key(self, name: str) -> str:
        return self.keys.get(name, name)

    def set_phase(self, name):
        if name not in self.profile.phases:
            raise ValueError(f"fase {name!r} inesistente; disponibili: {', '.join(self.profile.phases)}")
        with self.lock:
            phase = self.profile.phases[name]
            self.phase = name
            self.rules = [Rule(r) for r in self.profile.rules + phase.rules]
            self.hands.cancel_macro()
            self.goals, self._waiting = [], None
            self.emit("phase", name=name)
            if phase.goal and self.assist >= 1:
                goal = make_goal(phase.goal)
                if self.allowed(goal) and self._ready(goal):
                    self.goals = [goal]
                elif self.allowed(goal):
                    self._waiting = goal
                    if phase.needs:
                        self.goals = [Still()]
                        self.emit("waiting_reflex", rule=phase.needs, goal=goal.kind)
                    else:
                        self.emit("waiting_target", target=goal.target, goal=goal.kind)

    def _ready(self, goal) -> bool:
        """L'obiettivo della fase puo' partire: bersaglio insegnato e riflesso salvavita attivo."""
        target, needs = getattr(goal, "target", ""), self.profile.phases[self.phase].needs
        if target and not self.vision.knows(target):
            return False
        return not needs or (self.assist >= 2 and any(
            r.name == needs and self.allowed(r) and not r.missing(self) for r in self.rules))

    def set_goal(self, spec: dict):
        goal = make_goal(spec)
        if self.assist < 1 and goal.kind not in ("walk", "still"):
            raise PermissionError("livello di assistenza 0: solo comandi manuali")
        if not self.allowed(goal):
            raise PermissionError(VERSUS_HELP)
        if getattr(goal, "target", "") and goal.kind != "flee":
            self.require_target(goal.target)
        with self.lock:
            self.hands.cancel_macro()
            self._turn_left = self._tilt_left = 0.0
            self.goals, self._waiting = [goal], None

    def allowed(self, item) -> bool:
        """Gli automatismi contro altre persone valgono solo in partite private concordate."""
        if self.private:
            return True
        return not (getattr(item, "versus", False)
                    or (self.profile.private_reflexes and isinstance(item, Rule)))

    def push_goal(self, goal):
        self.goals.append(goal)

    def replace_goal(self, goal):
        self._replacement = goal

    def add_rule(self, spec: dict):
        rule = Rule(spec)
        for name in ("hold", "tap"):
            for k in rule.do.get(name, []):
                parse_macro(self.key(k))
        if "macro" in rule.do:
            self.macro_events(rule.do["macro"])
        if "goal" in rule.do:
            rule.versus |= getattr(make_goal(rule.do["goal"]), "versus", False)
        if not self.allowed(rule):
            raise PermissionError(VERSUS_HELP)
        with self.lock:
            self.custom[rule.name] = rule
        return rule

    def remove_rule(self, name):
        with self.lock:
            return self.custom.pop(name, None) is not None

    def macro_events(self, text):
        return parse_macro(self.profile.macros.get(text, text), self.keys)

    def macro(self, text, force=False):
        if force or not self.hands.busy:
            self.hands.run_macro(self.macro_events(text))

    def turn(self, yaw, pitch=0.0):
        """Rotazione rapida distribuita su piu' fotogrammi."""
        if not self.camera.muted:
            self._turn_left, self._tilt_left = float(yaw), float(pitch)

    def require_target(self, name):
        if not self.vision.knows(name):
            raise ValueError(f"bersaglio {name!r} non imparato: fai screenshot e poi learn_target")

    def reset_stuck(self):
        self.stuck, self._still_since = False, None

    # ------------------------------------------------------------ eventi
    def emit(self, kind, /, **data):
        with self._new_event:
            self._event_id += 1
            self.events.append({"id": self._event_id, "t": round(self.b.now(), 2), "event": kind, **data})
            self._new_event.notify_all()

    def events_since(self, last_id):
        return [ev for ev in list(self.events) if ev["id"] > last_id]

    def wait_events(self, last_id, timeout):
        with self._new_event:
            self._new_event.wait_for(lambda: self._event_id > last_id, timeout)
        return self.events_since(last_id)

    # ------------------------------------------------------------ ciclo
    def step(self):
        start = self.b.now()
        frame = self.b.grab()
        self.now = self.b.now()
        self.dt = max(1e-3, self.now - getattr(self, "_prev", self.now - 1 / 60))
        self._prev = self.now
        self.fps = 0.95 * self.fps + 0.05 / self.dt if self.ticks else 1 / self.dt
        self.ticks += 1
        self.vision.update(frame, start)
        if self.b.panic():
            self.emit("panic")
            self._running = False
            self.hands.release_all()
            return
        reason = self.paused or (None if self.b.focused() else "finestra del gioco non in primo piano")
        if reason:
            self.hands.release_all()
            self.blocked = reason
            return
        self.blocked = None
        with self.lock:
            self._decide()

    blocked = None

    def _decide(self):
        cmd = Command()
        active = self._fire_rules() if self.assist >= 2 else []
        frozen = any(rule.do.get("freeze") for rule in active)
        if frozen:
            self.hands.cancel_macro()
            self._turn_left = self._tilt_left = 0.0
        else:
            # se un riflesso sta usando la camera, l'obiettivo muove solo i piedi
            self.camera.muted = any(rule.do.keys() & CAMERA_ACTIONS for rule in active)
            self._run_goal(cmd)
            self.camera.muted = False
            if not any(rule.do.keys() & {"pitch", "face"} for rule in active):
                self._apply_turn()
        self._update_stuck(cmd, frozen)
        hold = set(cmd.hold)
        for rule in active:                       # priorita' decrescente: comanda la prima
            if "hold" in rule.do:
                hold, cmd.run = {self.key(k) for k in rule.do["hold"]}, False
                break
        if frozen:
            hold, cmd.run = set(), False
        if cmd.run and "w" in hold:
            if self.profile.run_style == "hold":
                hold.add(self.key("run"))
            elif self.profile.run_style == "double_w" and "w" not in self.hands.down:
                self.hands.double_tap_hold("w")
        if self.camera.wants_button and not frozen:
            hold.add("m2")
        self.hands.hold(hold)
        self.hands.update()

    def _fire_rules(self):
        active = []
        for rule in sorted([*self.custom.values(), *self.rules], key=lambda r: -r.priority):
            if not self.allowed(rule):
                continue
            true_now = rule.true_now(self)
            if true_now and self.now - rule.last_fire >= rule.cooldown:
                rule.until = self.now + float(rule.do.get("for", 0))
                fresh = self.now - rule.last_fire > rule.cooldown + 0.5
                rule.last_fire = self.now
                rule.fires += 1
                self._fire(rule)
                if fresh:                         # non riempire il registro con ripetizioni
                    self.emit("rule", name=rule.name)
            if true_now or self.now < rule.until:
                active.append(rule)
                self._continuous(rule)
                if rule.do.get("freeze"):         # un blocco annulla tutto cio' che e' meno urgente
                    break
        return active

    def _fire(self, rule):
        do = rule.do
        for k in do.get("tap", []):
            self.hands.tap(self.key(k))
        if "macro" in do:
            self.macro(do["macro"], force=True)
        if "look" in do:
            self.turn(*do["look"])
        if "face_away" in do and self.vision.knows(do["face_away"]):
            det = self.vision.find(do["face_away"])
            if det:
                yaw, _ = self.camera.error(det)
                self._turn_left = yaw - 180 if yaw > 0 else yaw + 180
        if "goal" in do:
            goal = make_goal(do["goal"])
            top = self.goals[-1] if self.goals else None
            same = top and top.kind == goal.kind and getattr(top, "target", "") == getattr(goal, "target", "")
            target = getattr(goal, "target", "")
            if not same and self.allowed(goal) and (not target or self.vision.knows(target)):
                self.goals = self.goals[-3:] + [goal]   # alla fine si torna a quello di prima

    def _continuous(self, rule):
        if "pitch" in rule.do:
            self.camera.look(0, (rule.do["pitch"] - self.camera.pitch) * 0.5)
        if "face" in rule.do and self.vision.knows(rule.do["face"]):
            det = self.vision.find(rule.do["face"])
            if det:
                self.camera.track(det, gain=0.9)

    def _run_goal(self, cmd):
        if self._waiting and self._ready(self._waiting):
            self.emit("goal_start", kind=self._waiting.kind)
            self.goals, self._waiting = [self._waiting, *self.goals[1:]], None
        if not self.goals:
            if self.assist >= 1 and self.cfg.get("sempre_in_movimento", True):
                self.goals.append(Explore())
            else:
                return
        goal = self.goals[-1]
        self._replacement = None
        depth = len(self.goals)
        try:
            finished = goal.tick(self, cmd)
        except ValueError as exc:
            self.emit("goal_error", kind=goal.kind, error=str(exc))
            finished = True
        if finished:
            index = depth - 1
            self.goals[index:index + 1] = [self._replacement] if self._replacement else []
            if goal.result:
                self.emit("goal_done", kind=goal.kind, result=goal.result,
                          target=getattr(goal, "target", ""))

    def _apply_turn(self):
        if abs(self._turn_left) > 0.5 or abs(self._tilt_left) > 0.5:
            yaw = max(-14.0, min(14.0, self._turn_left))
            pitch = max(-14.0, min(14.0, self._tilt_left))
            if self.camera.look(yaw, pitch):
                self._turn_left -= yaw
                self._tilt_left -= pitch

    def _update_stuck(self, cmd, frozen):
        """Bloccato = teniamo premuto avanti, la camera e' ferma e l'immagine non cambia."""
        yaw, pitch = self.camera.unseen(self.vision.t)
        walking = "w" in self.hands.down and "w" in cmd.hold and not frozen
        if not walking or abs(yaw) + abs(pitch) > 0.3 or self.vision.change > self.cfg["soglia_bloccato"]:
            self._still_since = None
            self.stuck = False
        elif self._still_since is None:
            self._still_since = self.now
        else:
            self.stuck = self.now - self._still_since > 0.45

    # ------------------------------------------------------------ thread
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._running, self.failure = True, None
        self._thread = threading.Thread(target=self._loop, name="rbxkit", daemon=True)
        self._thread.start()

    def _loop(self):
        period = 1.0 / float(self.cfg.get("fps", 60))
        try:
            while self._running:
                start = self.b.now()
                self.step()
                self.b.sleep(period - (self.b.now() - start))
        except Exception as exc:
            self.failure = f"{type(exc).__name__}: {exc}"
            self.emit("crash", error=self.failure, where=traceback.format_exc(limit=3))
        finally:
            self._running = False
            self.hands.release_all()              # mai lasciare un tasto premuto

    @property
    def running(self):
        return self._running

    def stop(self):
        self._running = False
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=3)
        self.hands.release_all()

    def status(self):
        return {
            "game": self.profile.id, "phase": self.phase, "running": self.running,
            "blocked": self.blocked, "failure": self.failure, "fps": round(self.fps),
            "goal": self.goals[-1].describe() if self.goals else None,
            "holding": sorted(self.hands.down), "stuck": self.stuck,
            "assist": f"{self.assist} ({ASSIST[self.assist]})", "private_match": self.private,
        }


VERSUS_HELP = ("automatismo disattivato: funziona solo in partite private con persone che lo sanno. "
               "Il proprietario del computer puo' mettere \"server_privato\": true in config.json")


# ==============================================================================
# Registro delle partite e percentuale di vittorie con margine di errore.
# ==============================================================================

RESULTS = ("win", "loss", "draw")


def wilson(wins: int, total: int, z=1.96):
    """Intervallo di confidenza al 95%: con poche partite e' largo, ed e' giusto che si veda."""
    if not total:
        return 0.0, 1.0
    p, z2 = wins / total, z * z
    centre = (p + z2 / (2 * total)) / (1 + z2 / total)
    margin = z * math.sqrt(p * (1 - p) / total + z2 / (4 * total * total)) / (1 + z2 / total)
    return max(0.0, centre - margin), min(1.0, centre + margin)


class Bench:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.current = None

    def start(self, game, phase, player, assist, private):
        self.current = {"game": game, "phase": phase, "player": player or "ai", "assist": assist,
                        "private": private, "started": time.time(), "notes": []}
        return self.current

    def note(self, text):
        if not self.current:
            raise ValueError("nessuna partita in corso: usa prima bench_start")
        self.current["notes"].append(str(text)[:500])

    def end(self, result, score=None):
        if not self.current:
            raise ValueError("nessuna partita in corso: usa prima bench_start")
        if result not in RESULTS:
            raise ValueError(f"risultato {result!r} non valido: usa {', '.join(RESULTS)}")
        run, self.current = self.current, None
        run.update(result=result, score=score, seconds=round(time.time() - run["started"], 1))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(run, ensure_ascii=False) + "\n")
        return run

    def runs(self):
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text("utf-8").splitlines() if line.strip()]

    def report(self):
        groups: dict[tuple, list] = {}
        for run in self.runs():
            groups.setdefault((run["game"], run["phase"], run["player"], run["assist"]), []).append(run)
        rows = []
        for (game, phase, player, assist), runs in sorted(groups.items()):
            wins = sum(r["result"] == "win" for r in runs)
            low, high = wilson(wins, len(runs))
            scores = [r["score"] for r in runs if r.get("score") is not None]
            rows.append({"game": game, "phase": phase, "player": player, "assist": assist,
                         "runs": len(runs), "wins": wins, "win_rate": round(wins / len(runs), 3),
                         "ci95": [round(low, 3), round(high, 3)],
                         "avg_seconds": round(sum(r["seconds"] for r in runs) / len(runs), 1),
                         "avg_score": round(sum(scores) / len(scores), 2) if scores else None})
        return rows


# ==============================================================================
# Tutto cio' che l'AI puo' chiedere. Usato sia dal server MCP sia dalla console.
# ==============================================================================

class Commands:
    def __init__(self, profile, cfg, folder, backend_factory=None):
        """`folder`: dove salvare bersagli imparati, calibrazione e risultati."""
        self.profile, self.cfg, self.folder = profile, cfg, folder
        self._factory = backend_factory or self._open_backend
        self.engine: Engine | None = None
        self.backend = None
        self.openvocab = None
        self.bench = Bench(folder / "risultati.jsonl")
        self.last_event = 0
        self._shot = None                  # ultimo screenshot dato all'AI: i riquadri si riferiscono a questo
        self._lock = threading.RLock()

    def _open_backend(self):

        return open_backend(self.cfg)

    def _engine(self) -> Engine:
        if not self.engine:
            raise ValueError("nessun gioco attivo: usa prima start")
        return self.engine

    # ---------------------------------------------------------------- partita
    def _check_phase(self, phase):
        if phase and phase not in self.profile.phases:
            raise ValueError(f"fase {phase!r} inesistente; disponibili: {', '.join(self.profile.phases)}")

    def guide(self, phase: str = ""):
        self._check_phase(phase)
        info = self.profile.explain(phase or None)
        info["keys"] = {**info["keys"], **self.cfg["keys"].get(self.profile.id, {})}
        return info

    def start(self, phase: str = "", autorun: bool = True):
        self._check_phase(phase)
        with self._lock:
            self.stop()
            if self.backend is None:
                self.backend = self._factory()
            if self.cfg["openvocab"]["enabled"] and self.openvocab is None:

                self.openvocab = OpenVocab(self.cfg["openvocab"]["model"], self.cfg["openvocab"]["confidence"])
            store = TargetStore(self.folder / "bersagli")
            vision = Vision(store, self.cfg["work_width"], self.profile.self_box, self.openvocab)
            saved = load_calibration(self.folder / "calibrazione.json")
            cfg = {**self.cfg, "camera": {**self.cfg["camera"], **saved}}
            self.engine = Engine(self.backend, self.profile, vision, cfg)
            self.last_event, self._shot = 0, None
            if phase and phase != self.engine.phase:
                self.engine.set_phase(phase)
            self.backend.activate()
            self.backend.sleep(0.15)
            vision.update(self.backend.grab(), self.backend.now())
            if autorun:
                self.engine.start()
        return {"started": self.profile.id, "phase": self.engine.phase, "calibrated": bool(saved),
                "learned": store.names(), "still_to_learn": self._missing(),
                "private_match": self.engine.private, "guide": self.guide(self.engine.phase)}

    def _missing(self):
        e = self._engine()
        phase = e.profile.phases[e.phase]
        wanted = {**e.profile.learn, **phase.learn}
        have = set(e.vision.store.targets) | set(e.vision.store.regions)
        asleep = {r.name: r.missing(e) for r in e.rules if r.missing(e)}
        return {"targets": {n: what for n, what in wanted.items() if n not in have},
                "sleeping_reflexes": asleep}

    def stop(self):
        if self.engine:
            self.engine.stop()
        return {"stopped": True}

    def resume(self):
        self._engine().start()
        return self.status()

    def close(self):
        self.stop()
        if self.openvocab:
            self.openvocab.close()
        if self.backend:
            self.backend.close()

    def phase(self, name: str):
        e = self._engine()
        e.set_phase(name)
        p = e.profile.phases[name]
        return {"phase": name, "title": p.title, "tips": p.tips.strip(), "auto_goal": p.goal,
                "still_to_learn": self._missing()}

    # ---------------------------------------------------------------- percezione
    def status(self):
        e = self._engine()
        events = e.events_since(self.last_event)
        if events:
            self.last_event = events[-1]["id"]
        return {**e.status(), "events": events[-25:]}

    def wait_event(self, timeout: float = 5.0):
        """Aspetta che succeda qualcosa invece di chiedere a ripetizione."""
        e = self._engine()
        e.wait_events(self.last_event, max(0.0, min(30.0, float(timeout))))
        return self.status()

    def frame(self, grid: bool = False, show: str = ""):
        """Immagine corrente (BGR). Le coordinate valgono per learn_target, learn_state, learn_bar."""
        e = self._engine()
        with e.lock:
            if not e.running:
                e.vision.update(self.backend.grab(), self.backend.now())
            image = e.vision.frame.copy()
            found = [d for name in filter(None, (s.strip() for s in show.split(",")))
                     for d in e.vision.find_all(name)]
        self._shot = image.copy()
        h, w = image.shape[:2]
        if grid:
            for x in range(100, w, 100):
                cv2.line(image, (x, 0), (x, h), (255, 255, 255), 1)
                cv2.putText(image, str(x), (x + 2, 11), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 255, 255), 1)
            for y in range(100, h, 100):
                cv2.line(image, (0, y), (w, y), (255, 255, 255), 1)
                cv2.putText(image, str(y), (2, y - 3), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 255, 255), 1)
        for d in found:
            cv2.rectangle(image, (int(d.x), int(d.y)), (int(d.x + d.w), int(d.y + d.h)), (0, 255, 0), 2)
            cv2.putText(image, f"{d.name} {d.score:.2f}", (int(d.x), max(10, int(d.y) - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 255, 0), 1)
        return image

    def jpeg(self, grid=False, show="") -> bytes:
        ok, data = cv2.imencode(".jpg", self.frame(grid, show), [cv2.IMWRITE_JPEG_QUALITY, 82])
        if not ok:
            raise RuntimeError("impossibile codificare lo screenshot")
        return data.tobytes()

    def screenshot(self, grid: bool = False, show: str = ""):
        return {"jpeg_base64": base64.b64encode(self.jpeg(grid, show)).decode()}

    def look_for(self, target: str):
        """Il bersaglio e' visibile adesso? Non muove nulla."""
        e = self._engine()
        with e.lock:
            if not e.running:
                e.vision.update(self.backend.grab(), self.backend.now())
            found = sorted(e.vision.find_all(target), key=lambda d: -d.score)
        return {"target": target, "found": [d.as_dict() for d in found[:8]]}

    # ---------------------------------------------------------------- apprendimento
    def learn_target(self, name: str, x: float, y: float, w: float, h: float, kind: str = "object"):
        result = self._learn(lambda s, f: s.learn_target(name, f, (x, y, w, h), kind))
        e = self._engine()
        with e.lock:                       # prova subito a ritrovarlo: un riquadro sbagliato si scopre qui
            frame = e.vision.frame if self._shot is None else self._shot
            found = Vision(e.vision.store, self.cfg["work_width"]).update(frame, 0.0).find_all(result["name"])
        best = max(found, key=lambda d: d.score, default=None)
        hit = best and x - w / 2 <= best.cx <= x + 1.5 * w and y - h / 2 <= best.cy <= y + 1.5 * h
        if hit and best.w < 3 * w and best.h < 3 * h:
            return {**result, "check": "ok" if len(found) == 1 else f"ok, ma vedo {len(found)} cose simili"}
        return {**result, "check": "DEBOLE: non lo ritrovo nel riquadro dato. Fai screenshot(show=nome); se il "
                                   "riquadro era sbagliato usa forget e ripeti, stretto sul colore piu' insolito"}

    def learn_state(self, region: str, label: str, x: float, y: float, w: float, h: float):
        return self._learn(lambda s, f: s.learn_state(region, label, f, (x, y, w, h)))

    def learn_bar(self, name: str, x: float, y: float, w: float, h: float):
        return self._learn(lambda s, f: s.learn_bar(name, f, (x, y, w, h)))

    def _learn(self, action):
        e = self._engine()
        with e.lock:                       # non il fotogramma attuale: mentre l'AI pensava ci si e' mossi
            result = action(e.vision.store, e.vision.frame if self._shot is None else self._shot)
        return {**result, "still_to_learn": self._missing()}

    def forget(self, name: str):
        e = self._engine()
        with e.lock:
            return {"forgotten": e.vision.store.forget(name)}

    # ---------------------------------------------------------------- azione
    def goal(self, kind: str, target: str = "", options: dict | None = None):
        spec = {"kind": kind, **(options or {})}
        if target:
            spec["target"] = target
        e = self._engine()
        e.set_goal(spec)
        return {"goal": e.goals[-1].describe() if e.goals else None}

    def press(self, keys: str, ms: float = 80):
        """Preme uno o piu' tasti insieme, es. 'e' oppure 'w+space'."""
        return self.macro(f"{keys}:{float(ms):g}")

    def click(self, x: float, y: float, button: str = "left"):
        """Clic su un pulsante o una voce di menu, con le coordinate dello screenshot."""
        if button not in ("left", "right"):
            raise ValueError("button deve essere 'left' oppure 'right'")
        e = self._engine()
        w, h = e.vision.size
        if not (0 <= x < w and 0 <= y < h):
            raise ValueError(f"punto fuori dallo schermo: {x},{y} (schermo {w}x{h})")
        if e.blocked:
            raise ValueError(f"non clicco: {e.blocked}")
        key = "m1" if button == "left" else "m2"
        with e.lock:
            e.hands.cancel_macro()
            e.hands.hold(set())
            e.hands.update()               # niente tasto destro della camera durante il clic
            self.backend.sleep(0.05)
            self.backend.point(x / w, y / h)
            self.backend.sleep(0.05)
            e.hands.aimed = key
            try:
                e.hands.tap(key)
                self.backend.sleep(0.05)
                e.hands.update()
            finally:
                e.hands.aimed = None
        return {"clicked": [x, y], "button": button}

    def macro(self, text: str):
        e = self._engine()
        events = e.macro_events(text)
        with e.lock:
            e.hands.run_macro(events)
        return {"running": text, "seconds": round(events[-1][0], 2) if events else 0}

    def look(self, yaw: float = 0, pitch: float = 0):
        e = self._engine()
        with e.lock:
            e.turn(max(-360.0, min(360.0, float(yaw))), max(-160.0, min(160.0, float(pitch))))
        return {"turning": yaw, "tilting": pitch, "pitch_now": round(e.camera.pitch)}

    def add_rule(self, rule: dict):
        e = self._engine()
        added = e.add_rule(rule)
        return {"rule": added.name, "missing": added.missing(e), "active": e.assist >= 2}

    def remove_rule(self, name: str):
        return {"removed": self._engine().remove_rule(name)}

    def rules(self):
        e = self._engine()
        return [{"name": r.name, "priority": r.priority, "when": r.when, "do": r.do, "fires": r.fires,
                 "missing": r.missing(e), "allowed": e.allowed(r)}
                for r in sorted([*e.custom.values(), *e.rules], key=lambda r: -r.priority)]

    def calibrate(self):
        e = self._engine()
        was_running = e.running
        e.stop()
        self.backend.activate()
        self.backend.sleep(0.2)
        try:
            planned = e.camera.mode
            try:
                result = e.camera.calibrate(self.backend.grab, e.hands)
            except RuntimeError:           # Shift Lock spento, o gioco in prima persona: prova l'altro modo
                e.camera.mode = "rmb" if planned == "locked" else "locked"
                try:
                    result = e.camera.calibrate(self.backend.grab, e.hands)
                except RuntimeError:
                    e.camera.mode = planned
                    raise
                if planned == "locked":
                    result["note"] = ("la camera gira solo con il tasto destro: Shift Lock e' spento. Funziona, "
                                      "ma nei combattimenti conviene attivarlo e ripetere calibrate")
            result["mode"] = e.camera.mode
            save_calibration(result, e.camera.mode, self.folder / "calibrazione.json")
        finally:
            e.hands.release_all()
            if was_running:
                e.start()
        return result

    # ---------------------------------------------------------------- benchmark
    def bench_start(self, player: str = "ai"):
        e = self._engine()
        run = self.bench.start(e.profile.id, e.phase, player, e.assist, e.private)
        return {"started": run["game"], "phase": run["phase"], "assist": ASSIST[e.assist]}

    def bench_note(self, text: str):
        self.bench.note(text)
        return {"ok": True}

    def bench_end(self, result: str, score: float | None = None):
        return self.bench.end(result, score)

    def bench_report(self):
        return self.bench.report()


# ==============================================================================
# Server MCP: da' i comandi a qualunque AI compatibile (Claude, Gemini CLI, Cursor, Codex...).
# ==============================================================================

MCP_INSTRUCTIONS = """Kit per giocare a Roblox. Un motore locale a ~60 fps muove personaggio e camera; tu decidi la strategia.
1) guide 2) start(phase) 3) calibrate la prima volta 4) screenshot(grid=True)
5) learn_target sulle cose in still_to_learn 6) goal(...) 7) wait_event e reagisci agli eventi.
click(x, y) preme pulsanti e menu. Se learn_target risponde check=DEBOLE il riquadro era sbagliato: ripeti.
Quando il gioco cambia capitolo o minigioco chiama subito phase. Per cio' che richiede riflessi usa add_rule."""


def build_mcp(c: Commands):
    try:                               # SDK MCP 2.x
        from mcp.server import MCPServer
        from mcp.server.mcpserver import Image
    except ImportError:                # SDK MCP 1.x
        from mcp.server.fastmcp import FastMCP as MCPServer, Image

    server = MCPServer(f"roblox-{c.profile.id.replace('_', '-')}", instructions=MCP_INSTRUCTIONS)

    def tool(method, description):
        @functools.wraps(method)
        def call(*args, **kwargs):
            try:
                return method(*args, **kwargs)
            except (ValueError, PermissionError, RuntimeError, OSError) as exc:
                return {"error": str(exc)}     # testo utile all'AI invece di uno stack trace

        call.__annotations__ = {k: v for k, v in method.__annotations__.items() if k != "return"}
        server.tool(name=method.__name__, description=description)(call)

    tool(c.guide, "Strategia, tasti, macro, fasi e cose da imparare.")
    tool(c.start, "Avvia il motore sulla fase indicata. Da qui in poi il personaggio si muove da solo.")
    tool(c.stop, "Ferma tutto e rilascia ogni tasto.")
    tool(c.resume, "Riparte dopo stop o dopo il tasto di emergenza.")
    tool(c.phase, "Cambia capitolo/notte/minigioco: attiva obiettivo e riflessi giusti.")
    tool(c.status, "Stato del motore ed eventi nuovi.")
    tool(c.wait_event, "Aspetta il prossimo evento (massimo 30 s). Preferiscilo a screenshot ripetuti.")
    tool(c.look_for, "Dice se un bersaglio e' visibile adesso, senza muoversi. Accetta @red @green @blue @yellow "
                     "@orange @purple @cyan @white @moving o un nome imparato.")
    tool(c.learn_target, "Insegna un bersaglio da un riquadro dell'ultimo screenshot. kind: object (mondo 3D) o hud "
                         "(interfaccia). Ripeti 2-3 volte da distanze diverse e controlla la voce check.")
    tool(c.learn_state, "Insegna l'aspetto di una zona dello schermo in uno stato (es. region=light, label=red).")
    tool(c.learn_bar, "Insegna una barra (vita, energia) quando e' PIENA.")
    tool(c.forget, "Dimentica un bersaglio, uno stato o una barra.")
    tool(c.goal, "Cosa deve fare il corpo: explore, find, track, goto, collect, flee, walk, still, fight. "
                 "options: es. {\"interact\":\"e\",\"count\":5,\"stop_size\":0.4}.")
    tool(c.press, "Preme tasti insieme per ms millisecondi, es. keys='w+space'.")
    tool(c.click, "Clicca un pulsante o una voce di menu: x e y sono le coordinate dello screenshot.")
    tool(c.macro, "Sequenza: 'm1*3 wait:200 space+m1 q:80', oppure il nome di una macro della guida.")
    tool(c.look, "Gira la camera di gradi relativi: yaw positivo = destra, pitch positivo = su.")
    tool(c.add_rule, "Aggiunge un riflesso controllato a ogni fotogramma: {name, priority, cooldown, when:{...}, do:{...}}. "
                     "when: visible, not_visible, approaching, state, bar_below, bar_above, flicker, dark, tint, "
                     "stuck, every. do: freeze, hold, tap, macro, goal, look, pitch, face, face_away, for.")
    tool(c.remove_rule, "Toglie un riflesso aggiunto con add_rule.")
    tool(c.rules, "Elenca i riflessi, quante volte sono scattati e cosa manca a quelli inattivi.")
    tool(c.calibrate, "Misura la sensibilita' della camera. Da fare una volta, in gioco, all'aperto e da fermi.")
    tool(c.bench_start, "Inizia a registrare una partita per il benchmark.")
    tool(c.bench_note, "Aggiunge un appunto alla partita in corso.")
    tool(c.bench_end, "Chiude la partita: result = win, loss o draw; score facoltativo.")
    tool(c.bench_report, "Percentuale di vittorie con intervallo di confidenza al 95%.")

    @server.tool(description="Immagine attuale del gioco. grid=True disegna le coordinate; show='nome,@red' "
                             "evidenzia i bersagli riconosciuti.")
    def screenshot(grid: bool = False, show: str = "") -> Image:
        return Image(data=c.jpeg(grid, show), format="jpeg")

    return server


# ==============================================================================
# Riga di comando comune a tutti gli script.
# ==============================================================================

CONSOLE = {"guide", "start", "stop", "resume", "phase", "status", "wait_event", "screenshot",
           "look_for", "learn_target", "learn_state", "learn_bar", "forget", "goal", "press", "click", "macro", "look",
           "add_rule", "remove_rule", "rules", "calibrate", "bench_start", "bench_note", "bench_end",
           "bench_report"}


def show(data):
    print(json.dumps(data, ensure_ascii=False, indent=2), flush=True)


def run_auto(c: Commands, phase: str, seconds: float):
    """Gioca senza AI: obiettivi e riflessi della fase, per il tempo indicato."""
    print("Porto il gioco in primo piano. F8 ferma tutto.")
    started = c.start(phase)
    if not started["calibrated"]:
        print("Prima volta: misuro la sensibilita' della camera...")
        show(c.calibrate())
    if started["still_to_learn"]["targets"]:
        print("Bersagli ancora da insegnare (senza, i riflessi collegati dormono):")
        show(started["still_to_learn"])
    end = time.time() + seconds
    while time.time() < end and c.engine.running:
        for event in c.wait_event(1.0)["events"]:
            print(json.dumps(event, ensure_ascii=False), flush=True)
    if c.engine.failure:
        raise RuntimeError(c.engine.failure)


def run_console(c: Commands, lines=None, out=print):
    """Una riga = un comando JSON: {"cmd": "goal", "args": {"kind": "explore"}}"""
    for line in lines if lines is not None else sys.stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            name = request["cmd"]
            if name not in CONSOLE:
                raise ValueError(f"comando {name!r} sconosciuto; disponibili: {', '.join(sorted(CONSOLE))}")
            if name == "screenshot":           # un file e' piu' comodo di un'immagine in base64
                path = c.folder / "screenshot.jpg"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(c.jpeg(**request.get("args", {})))
                result = {"file": str(path)}
            else:
                result = getattr(c, name)(**request.get("args", {}))
            reply = {"ok": True, "result": result}
        except Exception as exc:
            reply = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        out(json.dumps(reply, ensure_ascii=False), flush=True)


def run_check(cfg):
    ok = sys.version_info >= (3, 10)
    print(f"{'OK' if ok else 'NO'}  Python {sys.version.split()[0]} (serve 3.10 o superiore)")
    try:
        backend = open_backend(cfg)
        frame = backend.grab()
        backend.close()
        if frame.std() < 1:
            raise RuntimeError("immagine vuota: usa la finestra normale, non lo schermo intero esclusivo")
        print(f"OK  finestra '{cfg['window_title']}' vista, {frame.shape[1]}x{frame.shape[0]}")
    except Exception as exc:
        ok = False
        print(f"NO  finestra '{cfg['window_title']}': {exc}")
    return 0 if ok else 1


def print_results(c: Commands):
    rows = c.bench_report()
    if not rows:
        print("Nessuna partita registrata.")
    for r in rows:
        low, high = r["ci95"]
        print(f"{r['phase']:<20} {r['player']:<14} aiuto {r['assist']}  partite {r['runs']:<4} "
              f"vittorie {r['win_rate']:.0%} (intervallo 95%: {low:.0%}-{high:.0%})")


def main(profile, script: str, argv=None) -> int:
    script = Path(script).resolve()
    for stream in (sys.stdin, sys.stdout, sys.stderr):    # accenti corretti anche nella console Windows
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description=f"{profile.title}. Fasi: {', '.join(profile.phases)}",
        epilog="gioca: da solo | mcp: collega l'AI | config-mcp: testo per collegare l'AI | console: comandi JSON | "
               "guida: strategia | controlla: verifica il PC | risultati: percentuali di vittoria")
    parser.add_argument("comando", nargs="?", default="gioca",
                        choices=("gioca", "mcp", "config-mcp", "console", "guida", "controlla", "risultati"))
    parser.add_argument("--fase", default="", help="capitolo, notte o minigioco")
    parser.add_argument("--secondi", type=float, default=600)
    args = parser.parse_args(argv)
    if args.comando == "config-mcp":
        show({"mcpServers": {f"roblox-{profile.id.replace('_', '-')}": {
            "command": sys.executable, "args": [str(script), "mcp"]}}})
        return 0
    cfg = load_config(script.parent / "config.json")
    if args.comando == "controlla":
        return run_check(cfg)
    c = Commands(profile, cfg, script.parent / "dati" / profile.id)
    try:
        if args.comando == "guida":
            show(c.guide(args.fase))
        elif args.comando == "risultati":
            print_results(c)
        elif args.comando == "mcp":
            build_mcp(c).run()
        elif args.comando == "console":
            run_console(c)
        else:
            run_auto(c, args.fase, args.secondi)
    except KeyboardInterrupt:
        pass
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"Errore: {exc}", file=sys.stderr)
        return 1
    finally:
        c.close()
    return 0


# ==============================================================================
# Struttura di un profilo di gioco.
# ==============================================================================

DEFAULT_KEYS = {
    "jump": "space", "interact": "e", "run": "shift", "crouch": "c", "attack": "m1",
    "slot1": "1", "slot2": "2", "slot3": "3", "slot4": "4", "slot5": "5",
}


@dataclass
class Phase:
    """Un capitolo, un piano, una notte o un minigioco."""
    title: str
    tips: str = ""
    goal: dict | None = None          # obiettivo automatico all'inizio della fase
    rules: list = field(default_factory=list)
    learn: dict = field(default_factory=dict)   # nome -> cosa inquadrare per impararlo
    needs: str = ""                   # riflesso senza il quale l'obiettivo automatico sarebbe un suicidio


@dataclass
class Profile:
    id: str
    title: str
    guide: str
    phases: dict[str, Phase]
    default_phase: str
    keys: dict = field(default_factory=dict)
    macros: dict = field(default_factory=dict)
    rules: list = field(default_factory=list)
    learn: dict = field(default_factory=dict)
    camera_mode: str | None = None    # 'rmb' (tasto destro) o 'locked' (blocco maiusc / prima persona)
    run_style: str | None = "hold"    # 'hold' tiene il tasto run, 'double_w' doppio tocco di W
    private_reflexes: bool = False    # riflessi solo in partita privata (gioco che lo vieta apertamente)
    self_box: tuple | None = None     # zona del proprio personaggio in terza persona
    url: str = ""
    sources: list = field(default_factory=list)
    unverified: list = field(default_factory=list)   # cosa va controllato in gioco

    def __post_init__(self):
        self.keys = {**DEFAULT_KEYS, **self.keys}

    def explain(self, phase=None) -> dict:
        info = {"game": self.title, "url": self.url, "keys": self.keys, "macros": self.macros,
                "phases": {n: p.title for n, p in self.phases.items()}, "guide": self.guide.strip(),
                "check_in_game": self.unverified, "learn": self.learn}
        if phase:
            p = self.phases[phase]
            info["phase"] = {"name": phase, "title": p.title, "tips": p.tips.strip(),
                             "auto_goal": p.goal, "learn": p.learn,
                             "reflexes": [r["name"] for r in self.rules + p.rules]}
        return info


# ==============================================================================
# DOORS: Hotel, Miniere, Outdoors, piu' i piani segreti Rooms e Backdoor.
# ==============================================================================

HIDE = {"kind": "goto", "target": "hiding_spot", "stop_size": 0.45, "interact": "interact",
        "timeout": 6, "stay": 9}      # Hide caccia fuori dopo circa 12 s

# Riflessi validi in ogni piano
RUSH = {"name": "nasconditi_luci", "priority": 90, "cooldown": 9.0, "when": {"flicker": True},
        "do": {"goal": HIDE}}
EYES = {"name": "non_guardare_eyes", "priority": 96, "cooldown": 0.05, "when": {"visible": "eyes"},
        "do": {"pitch": -70, "hold": ["w"], "for": 2.0}}
SCREECH = {"name": "guarda_screech", "priority": 97, "cooldown": 0.05, "when": {"visible": "screech"},
           "do": {"face": "screech", "for": 0.4}}
HALT = {"name": "girati_halt", "priority": 95, "cooldown": 3.0, "when": {"visible": "halt_sign"},
        "do": {"look": [180, 0], "hold": ["w"], "for": 1.5}}
LOOKMAN = {**EYES, "name": "non_guardare_lookman", "when": {"visible": "lookman"}}
A90 = {"name": "fermo_a90", "priority": 99, "cooldown": 0.05, "when": {"visible": "a90"},
       "do": {"freeze": True, "for": 1.2}}
BRAMBLE = {"name": "fermo_bramble", "priority": 98, "cooldown": 0.05, "when": {"visible": "bramble_light"},
           "do": {"freeze": True, "for": 0.5}}
FIGURE = {"name": "accucciati_figure", "priority": 85, "cooldown": 0.2, "when": {"visible": "figure"},
          "do": {"hold": ["crouch"], "for": 1.5}}
SURGE = {"name": "riparo_surge", "priority": 90, "cooldown": 8.0, "when": {"approaching": "surge"},
         "do": {"goal": {**HIDE, "target": "shelter", "stay": 11}}}
GROUNDSKEEPER = {"name": "via_dal_giardiniere", "priority": 87, "cooldown": 4.0,
                 "when": {"approaching": "groundskeeper"},
                 "do": {"goal": {"kind": "flee", "target": "groundskeeper", "seconds": 4}}}
HEARTBEAT = [{"name": f"battito_{side}", "priority": 92, "cooldown": 0.35, "when": {"visible": f"battito_{side}"},
              "do": {"tap": [key]}} for side, key in (("sx", "q"), ("dx", "e"))]

NEXT_DOOR = {"kind": "collect", "target": "door", "count": 200, "stop_size": 0.75, "run": False}
COMMON_LEARN = {
    "door": "la porta con il NUMERO (non quella laterale), 3 esempi",
    "hiding_spot": "armadio o letto dove nascondersi, 3 esempi",
    "eyes": "Eyes, la massa di occhi luminosi", "screech": "Screech, il volto nero coi denti",
    "halt_sign": "la scritta/scena di Halt che dice di girarti", "key": "la chiave",
}

PROFILE = Profile(
    id="doors",
    title="DOORS (tutti i piani)",
    url="https://www.roblox.com/games/6516141723/DOORS",
    default_phase="hotel",
    camera_mode="locked",             # prima persona; il tasto destro ispeziona gli oggetti
    run_style=None,                   # Shift ha due usi possibili (corsa o accucciarsi): meglio non toccarlo
    keys={"crouch": "c", "interact": "e", "use_item": "m1", "inspect": "m2", "drop": "x", "slot6": "6"},
    macros={"open": "interact:80", "unlock": "interact:1200", "hide": "interact:80", "light": "slot1:60 wait:250 use_item:60",
            "ambush_cycle": "w:200 wait:900 interact:80", "crouch_toggle": "crouch:60"},
    guide="""
REGOLA NUMERO UNO: guarda il numero della prossima porta. Se una porta mostra un numero diverso da
quello successivo e' DUPE: non aprirla.

SEGNALE -> RISPOSTA
- Luci che tremano + rumore forte: RUSH. Il riflesso entra nell'armadio (E) e resta fermo 9 secondi.
  Mentre sei nascosto non dare comandi di movimento: camminare fa uscire. Dopo circa 12 s HIDE ti caccia.
- Urlo acuto, spesso SENZA luci che tremano: AMBUSH. Passa 2 o 3 volte: esci e rientra (macro ambush_cycle).
  Qui il riflesso delle luci puo' non bastare: se lo riconosci usa subito goal goto hiding_spot con stay 9.
- "Psst" in una stanza buia: SCREECH. Giralo e guardalo subito. Tieni una luce accesa.
- Bagliore con tanti occhi: EYES. Non guardarlo: camera a terra e vai avanti (il riflesso lo fa da solo).
- Corridoio blu e avviso di girarsi: HALT. Inverti direzione ogni volta che compare.
- Occhi sui muri: SEEK in arrivo. Nell'inseguimento segui le luci guida e non fermarti mai.
- FIGURE e' cieco e sente i rumori: accucciato sempre, lontano da lui.
- Porta chiusa: con la chiave tieni premuto E (macro unlock).
- Gioco del battito: Q per la meta' sinistra, E per la destra, quando toccano il cuore.
- Tappeti d'erba/trappole a terra: SNARE. Serve luce per vederle.
- Troppo tempo nella stessa stanza: DREAD o HIDE. Apri la porta successiva, non restare negli armadi.
- Crocifisso: conservalo per Rush, Ambush, Halt o Seek, non sprecarlo su Eyes.

RITMO: apri cassetti nelle prime stanze (torcia, grimaldelli, vitamine, monete), poi vai deciso.
""",
    learn=COMMON_LEARN,
    phases={
        "hotel": Phase("Piano 1, Hotel (porte 1-100)", goal=NEXT_DOOR,
                       rules=[SCREECH, EYES, HALT, RUSH], tips="""
Se una stanza e' chiusa a chiave cerca 'key' con collect e torna alla porta.
Alla porta 50 passa alla fase biblioteca, alla 100 alla fase quadro_elettrico."""),
        "biblioteca": Phase("Porta 50, biblioteca con Figure", goal={"kind": "still"}, rules=[*HEARTBEAT, FIGURE],
                            learn={"figure": "Figure, alto e rosso-marrone", "book": "i libri che brillano",
                                   "battito_sx": "kind=hud: la meta' BLU mentre tocca il cuore, riquadro stretto",
                                   "battito_dx": "kind=hud: la meta' ROSSA mentre tocca il cuore, riquadro stretto",
                                   "paper": "il foglio con i simboli"}, tips="""
1) Resta accucciato (tasto crouch) per tutta la stanza: Figure sente passi, libri e lucchetto.
2) Prendi il foglio sulla scrivania: mostra i simboli nell'ordine del codice.
3) Raccogli i libri: ognuno associa un simbolo a una cifra. Annotali leggendo gli screenshot.
4) Sostituisci i simboli con le cifre e scrivi il codice nel lucchetto della porta.
5) Se Figure si avvicina entra in un armadio. Se compare il gioco del battito, premi i tasti a tempo.
Muoviti solo quando Figure e' lontano: qui vince la calma, non la velocita'."""),
        "seek": Phase("Inseguimento di Seek", goal={"kind": "explore", "run": True},
                      learn={"guiding_light": "la luce azzurra che indica la strada"}, tips="""
Tieni w sempre premuto e punta alla luce guida: goal goto guiding_light. Accucciati sotto gli ostacoli
con press crouch e schiva le mani dai lati. Non girarti mai indietro."""),
        "quadro_elettrico": Phase("Porta 100, quadro elettrico", goal={"kind": "still"}, rules=[FIGURE],
                                  learn={"figure": "Figure", "breaker": "un interruttore (breaker) da raccogliere"},
                                  tips="""
1) Accucciato, raccogli i 10 interruttori (breaker).
2) Al quadro: il numero mostrato indica quale interruttore, il quadrato pieno = acceso, vuoto = spento.
   I numeri coperti si ricavano per esclusione.
3) Finito il quadro corri dritto all'ascensore: qui la velocita' conta piu' del silenzio."""),
        "miniere": Phase("Piano 2, Miniere (porte 100-200)", goal=NEXT_DOOR,
                         rules=[SCREECH, EYES, HALT, RUSH],
                         learn={"giggle": "Giggle attaccato al soffitto", "gloombat": "i pipistrelli Gloombat",
                                "fuse": "il fusibile del generatore"}, tips="""
- GIGGLE sta sul soffitto: guarda in alto prima di entrare, colpiscilo con un oggetto o aggiralo.
- GLOOMBAT e' attratto dalle luci elettriche: spegni la torcia, i bastoncini luminosi vanno bene.
- Stanze con avviso di gas: niente accendini ne' fiamme.
- Generatori: trova i fusibili, inseriscili, poi tira la leva."""),
        "grumble": Phase("Miniere, nido dei Grumble (circa porta 150)", goal={"kind": "still"},
                         learn={"grumble": "Grumble", "anchor": "l'ancora con la lettera"}, tips="""
Le ancore hanno una lettera e un codice da inserire. Resta nei cunicoli stretti, dove Grumble non entra,
aspetta che passi e poi spostati verso l'ancora successiva."""),
        "diga": Phase("Miniere, diga con Seek (porta 200)", goal={"kind": "explore", "run": True},
                      learn={"valve": "la valvola evidenziata"}, tips="""
Gira le valvole evidenziate (goto valve con interact) e continua a spostarti: fermarsi vuol dire essere presi."""),
        "outdoors": Phase("The Outdoors", goal={"kind": "explore", "run": False},
                          rules=[SCREECH, BRAMBLE, SURGE, GROUNDSKEEPER, RUSH],
                          learn={"bramble_light": "la luce di Bramble accesa", "surge": "Surge",
                                 "shelter": "una casetta o un armadio", "groundskeeper": "il giardiniere"},
                          tips="""
Si entra dalla serra dell'Hotel (porte 90-99): servono cesoie o multiuso e una chiave scheletro.
Qui l'avanzamento si misura in METRI, non in porte: segui il sentiero.
- GROUNDSKEEPER: attacca chi cammina sull'erba. Se ti insegue, uscire dall'erba lo ferma.
- MANDRAKE: raccoglilo e ripiantalo nella sua buca per calmarlo.
- SURGE: uno o due fulmini verdi lo annunciano. Stai al coperto circa 10 secondi.
- BRAMBLE: fermo immobile finche' la sua luce e' accesa (riflesso automatico).
- MONUMENT ed EYESTALK: poche fonti; osserva prima di avvicinarti."""),
        "rooms": Phase("The Rooms (A-1 -> A-1000)", goal=NEXT_DOOR,
                       rules=[A90, {**RUSH, "name": "nasconditi_a60"}],
                       learn={"a90": "il volto di A-90 a schermo intero", "hiding_spot": "l'armadietto"}, tips="""
- A-60: come Rush, veloce e da lontano. Armadietto appena senti il rumore.
- A-90: quando il volto appare, FERMO, senza muovere nemmeno la camera (riflesso automatico, priorita' massima).
- A-120: come Ambush ma basta restare nascosti.
Da A-200 compaiono stanze con un'uscita. Mille stanze richiedono ore: A-200 e' un buon obiettivo."""),
        "backdoor": Phase("The Backdoor", goal=NEXT_DOOR,
                          rules=[LOOKMAN, {**RUSH, "name": "nasconditi_blitz"}],
                          learn={"lookman": "Lookman, il volto con gli occhi", "lever": "la leva del tempo"}, tips="""
- Parti con UN minuto: ogni leva aggiunge 15, 30 o 60 secondi (goto lever con interact). A zero arriva HASTE.
- Le porte vanno da -50 a -01.
- BLITZ: come Rush ma puo' tornare e aspettarti fuori dall'armadio. Guarda prima di uscire.
- LOOKMAN: camera a terra (riflesso automatico).
- VACUUM: non aprire porte senza numero."""),
    },
    sources=["doors-game.fandom.com (comandi, nascondigli, entita', Outdoors, Rooms, Backdoor)",
             "doorsgame.wiki (Figure)", "destructoid.com e robloxden.com (entita')",
             "progameguides.com (Miniere)", "rblxguide.com e oofwiki.com (Outdoors)", "doorsatlas.com (Backdoor)"],
    unverified=["dettagli porte 150-200 delle Miniere", "Shift: la wiki lo indica sia per correre sia per accucciarsi",
                "riflesso del battito: provalo prima, dipende da quanto e' stretto il riquadro insegnato"],
)


if __name__ == "__main__":
    sys.exit(main(PROFILE, __file__))
