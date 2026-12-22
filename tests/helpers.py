import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2

from rbxkit.config import DEFAULTS
from rbxkit.engine import Engine
from rbxkit.games import get
from rbxkit.sim import SimBackend, Thing
from rbxkit.vision import TargetStore, Vision

cv2.setNumThreads(1)      # i test girano gia' in parallelo: piu' thread per processo li rallentano

RED, GREEN, BLUE = (30, 30, 220), (40, 200, 40), (220, 90, 30)
ORANGE, PURPLE, GOLD = (20, 130, 240), (190, 40, 150), (40, 210, 235)


def make(tmp_path, things=(), game="universal", private=False, assist=2, **sim):
    profile = get(game)
    sim.setdefault("mode", profile.camera_mode or "rmb")
    b = SimBackend(things, **sim)
    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(server_privato=private, assist=assist)
    cfg["camera"].update(deg_per_count=b.dpc, latency=b.latency)
    vision = Vision(TargetStore(tmp_path / "targets"), cfg["work_width"], profile.self_box)
    return b, Engine(b, profile, vision, cfg)


def run(engine, seconds, until=None):
    b = engine.b
    end = b.t + seconds
    while b.t < end:
        engine.step()
        if until and until():
            return True
    return False if until else None


def teach(engine, name, thing, distance=14, kind="object"):
    """Come farebbe l'AI: guarda la cosa, ne prende il riquadro dallo screenshot, la insegna."""
    b = engine.b
    saved = b.x, b.z, b.yaw, b.pitch, thing.alive
    thing.alive = True
    for d in (distance, distance * 2):
        b.x, b.z, b.yaw, b.pitch = thing.x, thing.z - d, 0.0, 0.0
        frame = b._render()
        f = b._focal
        size = f / d
        x = b.w / 2 - thing.w / 2 * size
        y = b.h / 2 - (thing.base + thing.h - b.EYE) * size
        engine.vision.store.learn_target(name, frame, (x, y, thing.w * size, thing.h * size), kind)
    b.x, b.z, b.yaw, b.pitch, thing.alive = saved


def events(engine, kind):
    return [ev for ev in engine.events if ev["event"] == kind]
