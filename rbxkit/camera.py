"""Camera: porta un bersaglio al centro compensando il ritardo tra mouse e immagine."""

import math
from collections import deque

import cv2
import numpy as np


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
