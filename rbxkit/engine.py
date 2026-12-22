"""Il motore: un ciclo a ~60 Hz che vede, decide e agisce tra una risposta dell'AI e l'altra."""

import threading
import traceback
from collections import deque

from .camera import Camera
from .goals import Command, Explore, Still, make_goal
from .hands import Hands, parse_macro
from .rules import Rule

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

