"""Struttura di un profilo di gioco."""

from dataclasses import dataclass, field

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
