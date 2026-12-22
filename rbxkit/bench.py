"""Registro delle partite e percentuale di vittorie con margine di errore."""

import json
import math
import time
from pathlib import Path

RESULTS = ("win", "loss", "draw")


def wilson(wins: int, total: int, z=1.96):
    """Intervallo di confidenza al 95%: con poche partite e' largo, ed e' giusto che si veda."""
    if not total:
        return 0.0, 1.0
    p, z2 = wins / total, z * z
    centre = (p + z2 / (2 * total)) / (1 + z2 / total)
    margin = z * math.sqrt(p * (1 - p) / total + z2 / (4 * total * total)) / (1 + z2 / total)
    return max(0.0, centre - margin), min(1.0, centre + margin)


class Bench:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.current = None

    def start(self, game, phase, player, assist, private):
        self.current = {"game": game, "phase": phase, "player": player or "ai", "assist": assist,
                        "private": private, "started": time.time(), "notes": []}
        return self.current

    def note(self, text):
        if not self.current:
            raise ValueError("nessuna partita in corso: usa prima bench_start")
        self.current["notes"].append(str(text)[:500])

    def end(self, result, score=None):
        if not self.current:
            raise ValueError("nessuna partita in corso: usa prima bench_start")
        if result not in RESULTS:
            raise ValueError(f"risultato {result!r} non valido: usa {', '.join(RESULTS)}")
        run, self.current = self.current, None
        run.update(result=result, score=score, seconds=round(time.time() - run["started"], 1))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(run, ensure_ascii=False) + "\n")
        return run

    def runs(self):
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text("utf-8").splitlines() if line.strip()]

    def report(self):
        groups: dict[tuple, list] = {}
        for run in self.runs():
            groups.setdefault((run["game"], run["phase"], run["player"], run["assist"]), []).append(run)
        rows = []
        for (game, phase, player, assist), runs in sorted(groups.items()):
            wins = sum(r["result"] == "win" for r in runs)
            low, high = wilson(wins, len(runs))
            scores = [r["score"] for r in runs if r.get("score") is not None]
            rows.append({"game": game, "phase": phase, "player": player, "assist": assist,
                         "runs": len(runs), "wins": wins, "win_rate": round(wins / len(runs), 3),
                         "ci95": [round(low, 3), round(high, 3)],
                         "avg_seconds": round(sum(r["seconds"] for r in runs) / len(runs), 1),
                         "avg_score": round(sum(scores) / len(scores), 2) if scores else None})
        return rows
