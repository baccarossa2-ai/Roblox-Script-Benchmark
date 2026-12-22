"""Regole-riflesso: "quando vedi X, fai subito Y", controllate a ogni fotogramma.

    {"name": "stop_rosso", "priority": 90,
     "when": {"state": ["semaforo", "rosso"]},
     "do":   {"freeze": true}}

`when` (tutte le condizioni devono essere vere):
  visible: nome | [nome, dimensione_minima]     not_visible: nome
  approaching: nome                              state: [zona, etichetta]
  bar_below: [barra, 0.4]   bar_above: [barra, 0.9]
  flicker: true   dark: 0.1   tint: [colore, frazione]   stuck: true   every: secondi
`do`:
  freeze: true          immobile, nemmeno la camera      hold: [tasti]
  tap: [tasti]          macro: "testo o nome"            goal: {...}
  look: [yaw, pitch]    pitch: gradi assoluti            face: bersaglio    face_away: bersaglio
  for: secondi di durata minima
"""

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
