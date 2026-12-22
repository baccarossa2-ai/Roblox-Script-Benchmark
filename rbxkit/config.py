"""Impostazioni predefinite; un config.json accanto allo script puo' cambiarle."""

import json
from pathlib import Path

DEFAULTS = {
    "window_title": "Roblox", "region": None, "server_privato": False, "assist": 2,
    "sempre_in_movimento": True, "fps": 60, "work_width": 800, "soglia_bloccato": 0.8,
    "panic_key": "f8",
    "camera": {"mode": "rmb", "deg_per_count": 0.3, "latency": 0.05, "fov_v": 70},
    "openvocab": {"enabled": False, "model": "yolov8s-world.pt", "confidence": 0.15},
    "keys": {},
}


def load_config(path: Path) -> dict:
    data = {}
    if Path(path).exists():
        try:
            data = json.loads(Path(path).read_text("utf-8-sig"))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"config.json non valido, riga {exc.lineno}: {exc.msg}")
    cfg = {**DEFAULTS, **data}
    for group in ("camera", "openvocab"):
        cfg[group] = {**DEFAULTS[group], **data.get(group, {})}
    if cfg["assist"] not in (0, 1, 2):
        raise SystemExit("config.json: assist deve essere 0, 1 oppure 2")
    return cfg


def save_calibration(result: dict, mode: str, path: Path):
    """Un file a parte, cosi' config.json resta solo del proprietario."""
    data = json.loads(path.read_text("utf-8")) if path.exists() else {}
    path.parent.mkdir(parents=True, exist_ok=True)
    data[mode] = {k: result[k] for k in ("deg_per_count", "latency")}
    data["mode"] = mode
    path.write_text(json.dumps(data, indent=2), "utf-8")


def load_calibration(path: Path) -> dict:
    """Ultima misura riuscita, con la modalita' di camera che ha funzionato davvero."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text("utf-8"))
        return {**data[data["mode"]], "measured_mode": data["mode"]}
    except (json.JSONDecodeError, KeyError):
        return {}
