"""Tutto cio' che l'AI puo' chiedere. Usato sia dal server MCP sia dalla console."""

import base64
import threading

import cv2

from .bench import Bench
from .config import load_calibration, save_calibration
from .engine import ASSIST, Engine
from .vision import TargetStore, Vision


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
        from .backend import open_backend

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
                from .openvocab import OpenVocab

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
