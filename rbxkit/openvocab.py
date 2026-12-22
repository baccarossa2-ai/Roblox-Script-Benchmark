"""Rilevatore a vocabolario aperto (opzionale): cerca oggetti descritti a parole.

Richiede `pip install ultralytics`. Gira in un thread separato: il ciclo veloce non aspetta mai.
"""

import threading
import time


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
