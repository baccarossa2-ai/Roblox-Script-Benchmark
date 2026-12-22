"""Obiettivi: cosa fa il corpo tra una decisione dell'AI e la successiva.

Ogni obiettivo riceve il motore a ogni ciclo (~60 volte al secondo) e compila un Command.
Ritorna True quando ha finito.
"""

import math
from dataclasses import dataclass, field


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
