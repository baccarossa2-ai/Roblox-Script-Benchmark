"""Visione veloce: trova bersagli nel fotogramma e misura i segnali utili ai riflessi.

Quattro modi di cercare, dal piu' veloce al piu' lento:
  @red @green ...   macchie di colore, sempre disponibili
  @moving           cio' che si muove rispetto allo sfondo
  <nome>            bersaglio imparato da uno screenshot (learn_target)
  <testo>           rilevatore a vocabolario aperto (YOLO-World, opzionale)
"""

import json
import re
import shutil
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

# Intervalli HSV di OpenCV (tinta 0-179)
COLORS = {
    "red": [((0, 130, 90), (8, 255, 255)), ((172, 130, 90), (179, 255, 255))],
    "orange": [((9, 140, 110), (20, 255, 255))],
    "yellow": [((21, 120, 120), (34, 255, 255))],
    "green": [((38, 90, 70), (82, 255, 255))],
    "cyan": [((83, 90, 90), (98, 255, 255))],
    "blue": [((99, 110, 70), (125, 255, 255))],
    "purple": [((126, 80, 70), (155, 255, 255))],
    "white": [((0, 0, 225), (179, 30, 255))],
}
_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


def clean_name(name: str) -> str:
    """Nome usabile come file; evita anche percorsi come '../x'."""
    name = str(name).strip().lower().replace(" ", "_")
    if not _NAME.match(name):
        raise ValueError(f"nome non valido: {name!r} (lettere minuscole, numeri, _ e -)")
    return name


@dataclass
class Detection:
    name: str
    x: float
    y: float
    w: float
    h: float
    score: float
    t: float            # istante di cattura del fotogramma in cui e' stato visto
    frame_h: int = 1
    frame_w: int = 1

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2

    @property
    def size(self):
        """Altezza come frazione dello schermo: cresce quando ci si avvicina."""
        return self.h / self.frame_h

    def as_dict(self):
        return {"name": self.name, "box": [round(v) for v in (self.x, self.y, self.w, self.h)],
                "size": round(self.size, 3), "score": round(float(self.score), 2)}


def _bins(hsv: np.ndarray) -> np.ndarray:
    """Indice 0-863 per pixel: 24 tinte x 6 saturazioni x 6 luminosita'."""
    h = (hsv[:, :, 0] * (24 / 180.0)).astype(np.int32)
    s = (hsv[:, :, 1] // 43).astype(np.int32)
    v = (hsv[:, :, 2] // 43).astype(np.int32)
    return (np.minimum(h, 23) * 6 + np.minimum(s, 5)) * 6 + np.minimum(v, 5)


def _signature(patch: np.ndarray) -> np.ndarray:
    hist = np.bincount(_bins(cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)).ravel(), minlength=864)
    return hist.astype(np.float32) / max(1, hist.sum())


def _similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Coefficiente di Bhattacharyya: 1 = stessi colori, 0 = nessun colore in comune."""
    return float(np.sqrt(a * b).sum())


def _boxes(mask: np.ndarray, min_area: float):
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    return [tuple(int(v) for v in stats[i]) for i in range(1, count) if stats[i, 4] >= min_area]


class TargetStore:
    """Bersagli, stati e barre imparati per un gioco, salvati su disco."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.targets: dict[str, dict] = {}
        self.regions: dict[str, dict] = {}
        self._load()

    # -- apprendimento
    def learn_target(self, name, frame, box, kind="object"):
        """kind 'object' = cosa nel mondo 3D; 'hud' = icona/scritta fissa dell'interfaccia."""
        if kind not in ("object", "hud"):
            raise ValueError("kind deve essere 'object' oppure 'hud'")
        name = clean_name(name)
        x, y, w, h = clip_box(box, frame)
        patch = frame[y:y + h, x:x + w].copy()
        inside = _signature(patch)
        outside_mask = np.ones(frame.shape[:2], bool)
        outside_mask[y:y + h, x:x + w] = False
        bins = _bins(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV))
        outside = np.bincount(bins[outside_mask], minlength=864).astype(np.float32)
        outside /= max(1.0, outside.sum())
        sample = {"patch": patch, "sig": inside, "out": outside}
        entry = self.targets.setdefault(name, {"kind": kind, "samples": []})
        entry["kind"] = kind
        entry["samples"] = (entry["samples"] + [sample])[-6:]  # piu' esempi = piu' angolazioni
        self._prepare(entry)
        self._save_target(name)
        return {"name": name, "kind": kind, "samples": len(entry["samples"])}

    @staticmethod
    def _prepare(entry):
        """Tabella colore -> probabilita' di appartenere al bersaglio e non allo sfondo."""
        inside = np.mean([s["sig"] for s in entry["samples"]], axis=0)
        outside = np.mean([s["out"] for s in entry["samples"]], axis=0)
        entry["lut"] = (inside / (inside + 2.0 * outside + 1e-4)).astype(np.float32)
        entry["sig"] = inside
        entry["aspect"] = float(np.median([s["patch"].shape[0] / s["patch"].shape[1]
                                           for s in entry["samples"]]))

    def learn_state(self, region, label, frame, box):
        region, label = clean_name(region), clean_name(label)
        x, y, w, h = clip_box(box, frame)
        fh, fw = frame.shape[:2]
        entry = self.regions.get(region)
        if entry is None or entry.get("type") != "state":
            entry = self.regions[region] = {"type": "state", "labels": {}}
            entry["rect"] = [x / fw, y / fh, w / fw, h / fh]
        rx, ry, rw, rh = self._rect(entry, frame)  # sempre la stessa zona per tutte le etichette
        entry["labels"][label] = _signature(frame[ry:ry + rh, rx:rx + rw]).tolist()
        self._save_regions()
        return {"region": region, "labels": sorted(entry["labels"])}

    def learn_bar(self, name, frame, box):
        """Barra (vita, stamina...) da imparare quando e' PIENA."""
        name = clean_name(name)
        x, y, w, h = clip_box(box, frame)
        fh, fw = frame.shape[:2]
        hsv = cv2.cvtColor(frame[y:y + h, x:x + w], cv2.COLOR_BGR2HSV).reshape(-1, 3)
        self.regions[name] = {"type": "bar", "rect": [x / fw, y / fh, w / fw, h / fh],
                              "hsv": np.median(hsv, axis=0).tolist()}
        self._save_regions()
        return {"bar": name, "fill": self.bar(name, frame)}

    # -- lettura
    @staticmethod
    def _rect(entry, frame):
        fh, fw = frame.shape[:2]
        rx, ry, rw, rh = entry["rect"]
        return round(rx * fw), round(ry * fh), max(1, round(rw * fw)), max(1, round(rh * fh))

    def state(self, region, frame):
        """Etichetta piu' somigliante, oppure None se nessuna convince."""
        entry = self.regions.get(region)
        if not entry or entry["type"] != "state":
            return None
        x, y, w, h = self._rect(entry, frame)
        sig = _signature(frame[y:y + h, x:x + w])
        ranked = sorted(((_similarity(sig, np.asarray(ref, np.float32)), label)
                         for label, ref in entry["labels"].items()), reverse=True)
        if not ranked or ranked[0][0] < 0.55:
            return None
        if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 0.05:
            return None
        return ranked[0][1]

    def bar(self, name, frame):
        entry = self.regions.get(name)
        if not entry or entry["type"] != "bar":
            return None
        x, y, w, h = self._rect(entry, frame)
        hsv = cv2.cvtColor(frame[y:y + h, x:x + w], cv2.COLOR_BGR2HSV).astype(np.int32)
        ref = np.asarray(entry["hsv"])
        dh = np.abs(hsv[:, :, 0] - ref[0])
        dh = np.minimum(dh, 180 - dh)
        colored = ref[1] > 60
        ok = (np.abs(hsv[:, :, 1] - ref[1]) < 70) & (np.abs(hsv[:, :, 2] - ref[2]) < 70)
        if colored:
            ok &= dh < 12
        return round(float((ok.mean(axis=0) > 0.4).mean()), 3)

    def names(self):
        return {"targets": {n: {"kind": e["kind"], "samples": len(e["samples"])}
                            for n, e in self.targets.items()},
                "regions": {n: (sorted(e["labels"]) if e["type"] == "state" else "bar")
                            for n, e in self.regions.items()}}

    def forget(self, name):
        name = clean_name(name)
        known = name in self.targets or name in self.regions
        self.targets.pop(name, None)
        if self.regions.pop(name, None):
            self._save_regions()
        shutil.rmtree(self.folder / name, ignore_errors=True)
        return known

    # -- disco
    def _save_target(self, name):
        folder = self.folder / name
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        entry = self.targets[name]
        for i, sample in enumerate(entry["samples"]):
            ok, data = cv2.imencode(".png", sample["patch"])  # imwrite fallisce con percorsi non ASCII
            if ok:
                (folder / f"{i}.png").write_bytes(data.tobytes())
            np.save(folder / f"{i}.npy", sample["out"])
        (folder / "info.json").write_text(json.dumps({"kind": entry["kind"]}), "utf-8")

    def _save_regions(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "regions.json").write_text(json.dumps(self.regions), "utf-8")

    def _load(self):
        regions = self.folder / "regions.json"
        if regions.exists():
            self.regions = json.loads(regions.read_text("utf-8"))
        for info in sorted(self.folder.glob("*/info.json")):
            samples = []
            for png in sorted(info.parent.glob("*.png")):
                patch = cv2.imdecode(np.frombuffer(png.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
                out = png.with_suffix(".npy")
                if patch is not None and out.exists():
                    samples.append({"patch": patch, "sig": _signature(patch),
                                    "out": np.load(out, allow_pickle=False)})
            if samples:
                entry = {"kind": json.loads(info.read_text("utf-8"))["kind"], "samples": samples}
                self._prepare(entry)
                self.targets[info.parent.name] = entry


def clip_box(box, frame):
    fh, fw = frame.shape[:2]
    x, y, w, h = (round(float(v)) for v in box)
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(fw, x + w), min(fh, y + h)
    if x1 - x0 < 4 or y1 - y0 < 4:
        raise ValueError(f"riquadro troppo piccolo o fuori dallo schermo: {box} (schermo {fw}x{fh})")
    return x0, y0, x1 - x0, y1 - y0


class Vision:
    """Tiene la storia recente dei fotogrammi e calcola le percezioni solo quando servono."""

    def __init__(self, store: TargetStore, work_width=800, self_box=None, openvocab=None):
        self.store = store
        self.work_width = work_width
        self.self_box = self_box          # zona del proprio personaggio (frazioni), o None
        self.openvocab = openvocab
        self.frame = None
        self.t = 0.0
        self._small = None
        self._prev_small = None
        self._luma = deque(maxlen=240)
        self._sizes: dict[str, deque] = {}
        self._cache: dict[str, list] = {}
        self._hsv = self._bin_map = None
        self.change = 255.0               # quanto e' cambiata l'immagine dall'ultimo fotogramma

    # -- ciclo
    def update(self, raw: np.ndarray, t: float):
        h, w = raw.shape[:2]
        if w > self.work_width:
            raw = cv2.resize(raw, (self.work_width, round(h * self.work_width / w)),
                             interpolation=cv2.INTER_AREA)
        self.frame, self.t = raw, t
        self._cache.clear()
        self._hsv = self._bin_map = None
        self._prev_small = self._small
        self._small = cv2.cvtColor(cv2.resize(raw, (160, 90), interpolation=cv2.INTER_AREA),
                                   cv2.COLOR_BGR2GRAY)
        self._luma.append((t, float(self._small.mean())))
        if self._prev_small is not None:
            diff = cv2.absdiff(self._small, self._prev_small)
            diff[25:80, 55:105] = 0       # ignora il proprio personaggio, che si anima da fermo
            self.change = float(diff.mean())
        if self.openvocab:
            self.openvocab.submit(raw, t)
        return self

    @property
    def size(self):
        return self.frame.shape[1], self.frame.shape[0]

    def hsv(self):
        if self._hsv is None:
            self._hsv = cv2.cvtColor(self.frame, cv2.COLOR_BGR2HSV)
        return self._hsv

    # -- ricerca
    def knows(self, name: str) -> bool:
        if name.startswith("@"):
            return name == "@moving" or name[1:] in COLORS
        return name.lower().replace(" ", "_") in self.store.targets or bool(self.openvocab)

    def find_all(self, name: str) -> list[Detection]:
        if name not in self._cache:
            self._cache[name] = self._search(name)
        return self._cache[name]

    def find(self, name: str) -> Detection | None:
        found = self.find_all(name)
        if not found:
            return None
        best = max(found, key=lambda d: d.score * (0.3 + d.size))
        history = self._sizes.setdefault(name, deque(maxlen=60))
        if not history or history[-1][0] != best.t:
            history.append((best.t, best.size))
        return best

    def _search(self, name):
        fw, fh = self.size
        if name == "@moving":
            raw = self._moving()
        elif name.startswith("@"):
            if name[1:] not in COLORS:
                raise ValueError(f"colore sconosciuto {name!r}; disponibili: {', '.join(COLORS)}")
            raw = self._color(name[1:])
        elif name.lower().replace(" ", "_") in self.store.targets:
            entry = self.store.targets[name.lower().replace(" ", "_")]
            raw = self._template(entry) if entry["kind"] == "hud" else self._learned(entry)
        elif self.openvocab:
            return [Detection(name, *box, score, t, fh, fw)
                    for box, score, t in self.openvocab.latest(name, self.t)]
        else:
            raise ValueError(f"bersaglio {name!r} non imparato: fai uno screenshot e usa learn_target")
        found = [Detection(name, *box, score, self.t, fh, fw) for box, score in raw]
        return [d for d in found if not self._is_self(d)]

    def _is_self(self, d):
        if not self.self_box or not d.name.startswith("@"):
            return False
        x, y, w, h = self.self_box
        return x <= d.cx / d.frame_w <= x + w and y <= d.cy / d.frame_h <= y + h

    def _color(self, color):
        mask = np.zeros(self.frame.shape[:2], np.uint8)
        for low, high in COLORS[color]:
            mask |= cv2.inRange(self.hsv(), np.array(low), np.array(high))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        area = mask.size
        return [((x, y, w, h), min(1.0, a / (w * h) * (0.5 + min(0.5, a / area * 50))))
                for x, y, w, h, a in _boxes(mask, area * 0.0003) if a / (w * h) > 0.3]

    def _learned(self, entry):
        """Colori caratteristici del bersaglio -> macchie -> verifica con l'istogramma."""
        if self._bin_map is None:
            self._bin_map = _bins(self.hsv())
        prob = entry["lut"][self._bin_map]
        mask = (cv2.blur(prob, (3, 3)) > 0.45).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        out = []
        candidates = sorted(_boxes(mask, 30), key=lambda b: -b[4])[:12]
        for x, y, w, h, area in candidates:
            fill = area / (w * h)
            ratio = (h / w) / entry["aspect"]
            shape = min(ratio, 1 / ratio)
            match = _similarity(_signature(self.frame[y:y + h, x:x + w]), entry["sig"])
            score = match * (0.6 + 0.4 * fill) * (0.7 + 0.3 * shape)
            if score > 0.45:
                out.append(((x, y, w, h), score))
        return out

    def _template(self, entry):
        """Elementi fissi dell'interfaccia: confronto diretto, con piccole variazioni di scala."""
        gray = cv2.cvtColor(self.frame, cv2.COLOR_BGR2GRAY)
        best = None
        for sample in entry["samples"]:
            patch = cv2.cvtColor(sample["patch"], cv2.COLOR_BGR2GRAY)
            for scale in (1.0, 0.9, 1.1):
                tpl = patch if scale == 1.0 else cv2.resize(patch, None, fx=scale, fy=scale)
                h, w = tpl.shape
                if h >= gray.shape[0] or w >= gray.shape[1] or tpl.std() < 2:
                    continue
                _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED))
                if score > 0.72 and (best is None or score > best[1]):
                    best = ((x, y, w, h), float(score))
                if score > 0.95:
                    return [best]
        return [best] if best else []

    def _moving(self):
        if self._prev_small is None:
            return []
        a, b = self._prev_small.astype(np.float32), self._small.astype(np.float32)
        (dx, dy), _ = cv2.phaseCorrelate(a, b)
        moved = cv2.warpAffine(a, np.float32([[1, 0, dx], [0, 1, dy]]), (160, 90),
                               borderMode=cv2.BORDER_REPLICATE)
        mask = (cv2.blur(np.abs(b - moved), (3, 3)) > 14).astype(np.uint8)
        mask = cv2.dilate(mask, np.ones((3, 3), np.uint8))
        if mask.mean() > 0.35:            # troppo movimento: non distinguibile dalla camera
            return []
        sx, sy = self.size[0] / 160, self.size[1] / 90
        return [((x * sx, y * sy, w * sx, h * sy), min(1.0, 0.4 + a_ / 300))
                for x, y, w, h, a_ in _boxes(mask, 12)]

    # -- segnali per i riflessi
    def flicker(self, window=1.2):
        """Luci che tremano (Rush/Ambush/Blitz in DOORS): almeno 4 inversioni ampie in ~1 s."""
        values = [v for t, v in self._luma if t >= self.t - window]
        if len(values) < 8:
            return False
        mean = max(8.0, sum(values) / len(values))
        turns, anchor, direction = 0, values[0], 0
        for v in values[1:]:
            if abs(v - anchor) > 0.12 * mean:
                new = 1 if v > anchor else -1
                if direction and new != direction:
                    turns += 1
                direction, anchor = new, v
            elif direction and (v - anchor) * direction > 0:
                anchor = v
        return turns >= 4

    def darkness(self):
        return self._luma[-1][1] / 255.0 if self._luma else 1.0

    def tint(self, color):
        """Frazione dello schermo coperta da un colore."""
        mask = np.zeros(self.frame.shape[:2], np.uint8)
        for low, high in COLORS[color]:
            mask |= cv2.inRange(self.hsv(), np.array(low), np.array(high))
        return float(mask.mean() / 255.0)

    def approaching(self, name, growth=1.25, window=0.5):
        if not self.find(name):
            return False
        sizes = [(t, s) for t, s in self._sizes[name] if t >= self.t - window]
        return len(sizes) >= 3 and sizes[-1][1] > sizes[0][1] * growth
