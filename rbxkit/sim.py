"""Simulatore 3D minimo: stesso Backend del gioco vero, orologio virtuale, risultati ripetibili.

Serve a verificare camera, movimento e riflessi senza Roblox. Include il ritardo tra input e
immagine, che e' cio' che fa oscillare le camere automatiche scritte male.
"""

import math
from collections import deque
from dataclasses import dataclass, field

import cv2
import numpy as np

from .backend import Backend
from .keys import MOUSE, check


@dataclass
class Thing:
    name: str
    x: float
    z: float
    color: tuple            # BGR
    w: float = 3.0
    h: float = 5.0
    base: float = 0.0       # altezza da terra
    collectible: bool = False
    solid: bool = False
    vx: float = 0.0
    vz: float = 0.0
    hp: float = 1.0
    shape: str = "box"
    alive: bool = True
    data: dict = field(default_factory=dict)


class SimBackend(Backend):
    WALK, RUN, EYE = 16.0, 28.0, 5.0

    def __init__(self, things=(), size=(640, 360), latency=0.05, dpc=0.4, mode="rmb",
                 half=80.0, seed=7, frame_time=1 / 60, run_key="shift",
                 lock_delay=0.035):
        self.w, self.h = size
        self.things = list(things)
        self.latency, self.dpc, self.mode, self.half = latency, dpc, mode, half
        self.frame_time, self.run_key = frame_time, run_key
        self.t = 100.0
        self.x = self.z = self.yaw = self.pitch = 0.0
        self.jump_t = -9.0
        self.keys: set[str] = set()
        self.queue = deque()
        self.lock_delay, self.lock_t = lock_delay, 0.0   # il gioco blocca il cursore poco dopo il tasto destro
        self.at = [0.5, 0.5]             # cursore, in frazioni della finestra
        self.clicks: list[tuple] = []    # (tasto, x, y)
        self.hud = None                  # funzione(frame, sim) che disegna l'interfaccia
        self.on_step = []                # funzioni(sim, dt) con le regole del minigioco
        self.presses: list[tuple] = []   # (istante, tasto)
        self.collected = 0
        self.moved = 0.0
        self.is_focused, self.is_panic = True, False
        self.brightness = 1.0
        rng = np.random.default_rng(seed)
        self.sky = _texture(rng, 256, 1024, (150, 120, 95), 45)
        self.ground = _texture(rng, 512, 512, (92, 100, 96), 38)
        self._focal = (self.h / 2) / math.tan(math.radians(35))
        # sfondo a meta' risoluzione: nitidezza sufficiente e test 4 volte piu' rapidi
        u, v = np.meshgrid(np.arange(1, self.w, 2) - self.w / 2, self.h / 2 - np.arange(1, self.h, 2))
        self._rx, self._ry = (u / self._focal).astype(np.float32), (v / self._focal).astype(np.float32)

    # -- Backend
    def now(self):
        return self.t

    def sleep(self, seconds):
        self._advance(max(0.0, seconds))

    def key(self, name, down):
        name = check(name)
        self.queue.append((self.t + self.latency, "key", name, down))
        if down:
            self.presses.append((self.t, name))
        if down and name in ("m1", "m2"):
            self.clicks.append((name, *self.at))
            if not all(0 <= v < 1 for v in self.at):
                self.is_focused = False   # clic su un'altra finestra

    def mouse_move(self, dx, dy):
        self.queue.append((self.t + self.latency, "mouse", dx, dy))

    def wheel(self, notches):
        self.presses.append((self.t, f"wheel{notches}"))

    def cursor(self):
        return tuple(self.at)

    def point(self, fx, fy):
        self.at = [fx, fy]

    def focused(self):
        return self.is_focused

    def panic(self):
        return self.is_panic

    def grab(self):
        frame = self._render()
        self._advance(self.frame_time)
        return frame

    # -- fisica
    def _advance(self, dt):
        while dt > 1e-9:
            step = min(dt, 1 / 120)
            self.t += step
            dt -= step
            while self.queue and self.queue[0][0] <= self.t:
                _, kind, a, b = self.queue.popleft()
                if kind == "key":
                    (self.keys.add if b else self.keys.discard)(a)
                    if a == "space" and b and self.t - self.jump_t > 0.8:
                        self.jump_t = self.t
                    elif a == "m2" and b:
                        self.lock_t = self.t + self.lock_delay
                elif self.mode != "locked" and ("m2" not in self.keys or self.t < self.lock_t):
                    self.at = [self.at[0] + a / self.w, self.at[1] + b / self.h]   # cursore libero
                else:
                    self.yaw = (self.yaw + a * self.dpc) % 360
                    self.pitch = max(-80, min(80, self.pitch - b * self.dpc))
            self._move(step)
            for rule in self.on_step:
                rule(self, step)

    def _move(self, dt):
        forward = ("w" in self.keys) - ("s" in self.keys)
        side = ("d" in self.keys) - ("a" in self.keys)
        if forward or side:
            speed = (self.RUN if self.run_key in self.keys else self.WALK) * dt / math.hypot(forward, side)
            yaw = math.radians(self.yaw)
            nx = self.x + (forward * math.sin(yaw) + side * math.cos(yaw)) * speed
            nz = self.z + (forward * math.cos(yaw) - side * math.sin(yaw)) * speed
            nx, nz = (max(-self.half, min(self.half, v)) for v in (nx, nz))
            if not any(t.solid and t.alive and math.hypot(nx - t.x, nz - t.z) < t.w / 2 + 1.5
                       for t in self.things):
                self.moved += math.hypot(nx - self.x, nz - self.z)
                self.x, self.z = nx, nz
        for thing in self.things:
            thing.x += thing.vx * dt
            thing.z += thing.vz * dt
            if thing.collectible and thing.alive and math.hypot(thing.x - self.x, thing.z - self.z) < 3:
                thing.alive = False
                self.collected += 1

    @property
    def eye(self):
        a = self.t - self.jump_t
        return self.EYE + (max(0.0, 4 * 7 * a / 0.7 * (1 - a / 0.7)) if 0 <= a < 0.7 else 0.0)

    def bearing(self, thing):
        """Angolo tra dove guardo e la cosa: 0 = esattamente al centro."""
        a = math.degrees(math.atan2(thing.x - self.x, thing.z - self.z)) - self.yaw
        return (a + 180) % 360 - 180

    def distance(self, thing):
        return math.hypot(thing.x - self.x, thing.z - self.z)

    # -- grafica
    def _render(self):
        cp, sp = math.cos(math.radians(self.pitch)), math.sin(math.radians(self.pitch))
        cy, sy = math.cos(math.radians(self.yaw)), math.sin(math.radians(self.yaw))
        up, fwd = self._ry * cp + sp, cp - self._ry * sp
        dx, dz = self._rx * cy + fwd * sy, fwd * cy - self._rx * sy
        flat = np.hypot(dx, dz)
        az = (np.degrees(np.arctan2(dx, dz)) % 360) * (1024 / 360)
        el = 128 - np.degrees(np.arctan2(up, flat)) * (128 / 90)
        sky = cv2.remap(self.sky, az.astype(np.float32), el.astype(np.float32), cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_WRAP)
        t = self.eye / np.maximum(1e-3, -up)
        gx, gz = (self.x + dx * t) * 6 % 512, (self.z + dz * t) * 6 % 512
        ground = cv2.remap(self.ground, gx.astype(np.float32), gz.astype(np.float32), cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_WRAP)
        is_ground = (up < -0.02) & (t * flat < 200)
        frame = cv2.resize(np.where(is_ground[:, :, None], ground, sky), (self.w, self.h))
        for thing in sorted((t for t in self.things if t.alive), key=self.distance, reverse=True):
            self._draw(frame, thing, cp, sp, cy, sy)
        if self.brightness != 1.0:
            frame = np.clip(frame * self.brightness, 0, 255).astype(np.uint8)
        if self.hud:
            self.hud(frame, self)
        return frame

    def _project(self, x, y, z, cp, sp, cy, sy):
        rx, rz, ry = x - self.x, z - self.z, y - self.eye
        right, ahead = rx * cy - rz * sy, rx * sy + rz * cy
        depth, up = ahead * cp + ry * sp, ry * cp - ahead * sp
        if depth < 0.4:
            return None
        return self.w / 2 + right / depth * self._focal, self.h / 2 - up / depth * self._focal, depth

    def _draw(self, frame, thing, cp, sp, cy, sy):
        top = self._project(thing.x, thing.base + thing.h, thing.z, cp, sp, cy, sy)
        bottom = self._project(thing.x, thing.base, thing.z, cp, sp, cy, sy)
        if not top or not bottom:
            return
        half = max(1.0, thing.w / 2 / bottom[2] * self._focal)
        limit = 4000                       # coordinate enormi mandano in crisi OpenCV
        x0, x1 = (int(max(-limit, min(limit, bottom[0] + s * half))) for s in (-1, 1))
        y0, y1 = (int(max(-limit, min(limit, v))) for v in (top[1], bottom[1]))
        if x1 < 0 or x0 > self.w or y1 < 0 or y0 > self.h:
            return
        dark = tuple(int(c * 0.6) for c in thing.color)
        if thing.shape == "ball":
            cv2.ellipse(frame, ((x0 + x1) // 2, (y0 + y1) // 2),
                        (max(1, (x1 - x0) // 2), max(1, (y1 - y0) // 2)), 0, 0, 360, thing.color, -1)
        else:
            cv2.rectangle(frame, (x0, y0), (x1, y1), thing.color, -1)
        cv2.rectangle(frame, (x0 + (x1 - x0) // 4, y0 + (y1 - y0) // 4),
                      (x1 - (x1 - x0) // 4, y0 + (y1 - y0) // 2), dark, -1)


def _texture(rng, h, w, base, amount):
    """Rumore a piu' scale, ripetibile sui bordi: da' alla camera qualcosa da misurare."""
    out = np.zeros((h, w), np.float32)
    for cells in (8, 24, 64):
        small = rng.random((cells, cells * w // h)).astype(np.float32) - 0.5
        padded = np.pad(small, 2, mode="wrap")
        scale = h / cells
        big = cv2.resize(padded, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        off = int(2 * scale)
        out += big[off:off + h, off:off + w] / 1.5
    image = np.asarray(base, np.float32)[None, None] + out[:, :, None] * amount * 2
    return np.clip(image, 0, 255).astype(np.uint8)
