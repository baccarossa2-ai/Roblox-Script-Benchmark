"""Le "mani": tasti tenuti premuti, tocchi con rilascio automatico, macro non bloccanti."""

from .keys import MOUSE, check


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
