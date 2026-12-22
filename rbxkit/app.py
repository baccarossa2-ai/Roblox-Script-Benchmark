"""Riga di comando comune a tutti gli script."""

import argparse
import json
import sys
import time
from pathlib import Path

from .backend import open_backend
from .commands import Commands
from .config import load_config
from .mcp_server import build_mcp

CONSOLE = {"guide", "start", "stop", "resume", "phase", "status", "wait_event", "screenshot",
           "look_for", "learn_target", "learn_state", "learn_bar", "forget", "goal", "press", "click", "macro", "look",
           "add_rule", "remove_rule", "rules", "calibrate", "bench_start", "bench_note", "bench_end",
           "bench_report"}


def show(data):
    print(json.dumps(data, ensure_ascii=False, indent=2), flush=True)


def run_auto(c: Commands, phase: str, seconds: float):
    """Gioca senza AI: obiettivi e riflessi della fase, per il tempo indicato."""
    print("Porto il gioco in primo piano. F8 ferma tutto.")
    started = c.start(phase)
    if not started["calibrated"]:
        print("Prima volta: misuro la sensibilita' della camera...")
        show(c.calibrate())
    if started["still_to_learn"]["targets"]:
        print("Bersagli ancora da insegnare (senza, i riflessi collegati dormono):")
        show(started["still_to_learn"])
    end = time.time() + seconds
    while time.time() < end and c.engine.running:
        for event in c.wait_event(1.0)["events"]:
            print(json.dumps(event, ensure_ascii=False), flush=True)
    if c.engine.failure:
        raise RuntimeError(c.engine.failure)


def run_console(c: Commands, lines=None, out=print):
    """Una riga = un comando JSON: {"cmd": "goal", "args": {"kind": "explore"}}"""
    for line in lines if lines is not None else sys.stdin:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            name = request["cmd"]
            if name not in CONSOLE:
                raise ValueError(f"comando {name!r} sconosciuto; disponibili: {', '.join(sorted(CONSOLE))}")
            if name == "screenshot":           # un file e' piu' comodo di un'immagine in base64
                path = c.folder / "screenshot.jpg"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(c.jpeg(**request.get("args", {})))
                result = {"file": str(path)}
            else:
                result = getattr(c, name)(**request.get("args", {}))
            reply = {"ok": True, "result": result}
        except Exception as exc:
            reply = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        out(json.dumps(reply, ensure_ascii=False), flush=True)


def run_check(cfg):
    ok = sys.version_info >= (3, 10)
    print(f"{'OK' if ok else 'NO'}  Python {sys.version.split()[0]} (serve 3.10 o superiore)")
    try:
        backend = open_backend(cfg)
        frame = backend.grab()
        backend.close()
        if frame.std() < 1:
            raise RuntimeError("immagine vuota: usa la finestra normale, non lo schermo intero esclusivo")
        print(f"OK  finestra '{cfg['window_title']}' vista, {frame.shape[1]}x{frame.shape[0]}")
    except Exception as exc:
        ok = False
        print(f"NO  finestra '{cfg['window_title']}': {exc}")
    return 0 if ok else 1


def print_results(c: Commands):
    rows = c.bench_report()
    if not rows:
        print("Nessuna partita registrata.")
    for r in rows:
        low, high = r["ci95"]
        print(f"{r['phase']:<20} {r['player']:<14} aiuto {r['assist']}  partite {r['runs']:<4} "
              f"vittorie {r['win_rate']:.0%} (intervallo 95%: {low:.0%}-{high:.0%})")


def main(profile, script: str, argv=None) -> int:
    script = Path(script).resolve()
    for stream in (sys.stdin, sys.stdout, sys.stderr):    # accenti corretti anche nella console Windows
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description=f"{profile.title}. Fasi: {', '.join(profile.phases)}",
        epilog="gioca: da solo | mcp: collega l'AI | config-mcp: testo per collegare l'AI | console: comandi JSON | "
               "guida: strategia | controlla: verifica il PC | risultati: percentuali di vittoria")
    parser.add_argument("comando", nargs="?", default="gioca",
                        choices=("gioca", "mcp", "config-mcp", "console", "guida", "controlla", "risultati"))
    parser.add_argument("--fase", default="", help="capitolo, notte o minigioco")
    parser.add_argument("--secondi", type=float, default=600)
    args = parser.parse_args(argv)
    if args.comando == "config-mcp":
        show({"mcpServers": {f"roblox-{profile.id.replace('_', '-')}": {
            "command": sys.executable, "args": [str(script), "mcp"]}}})
        return 0
    cfg = load_config(script.parent / "config.json")
    if args.comando == "controlla":
        return run_check(cfg)
    c = Commands(profile, cfg, script.parent / "dati" / profile.id)
    try:
        if args.comando == "guida":
            show(c.guide(args.fase))
        elif args.comando == "risultati":
            print_results(c)
        elif args.comando == "mcp":
            build_mcp(c).run()
        elif args.comando == "console":
            run_console(c)
        else:
            run_auto(c, args.fase, args.secondi)
    except KeyboardInterrupt:
        pass
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"Errore: {exc}", file=sys.stderr)
        return 1
    finally:
        c.close()
    return 0
