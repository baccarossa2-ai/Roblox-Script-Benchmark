#!/usr/bin/env python3
"""Unisce il motore e un profilo di gioco in un solo file .py per gioco, poi crea lo zip.

    python build.py        -> dist/<gioco>.py  e  dist/script-roblox.zip
"""

import ast
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
SRC, DIST = ROOT / "rbxkit", ROOT / "dist"
ENGINE = ["keys", "config", "backend", "hands", "vision", "openvocab", "camera", "goals", "rules", "engine",
          "bench", "commands", "mcp_server", "app"]
GAMES = {  # modulo -> nome del file consegnato
    "universal": "universale", "strongest_battlegrounds": "the_strongest_battlegrounds",
    "hyper_ragdoll": "hyper_realistic_ragdoll", "rainbow_friends": "rainbow_friends", "doors": "doors",
    "ink_game": "ink_game", "bloody_playground": "parco_giochi_sanguinoso", "death_penalty": "death_penalty",
    "elevator_experiment": "esperimento_ascensore",
}

HEADER = '''"""{title}
{line}
Script per far giocare un'AI. Usa solo schermo, tastiera e mouse: non modifica Roblox.

PER LA PERSONA
  1. Installa Python 3.10+ e poi:  python -m pip install numpy opencv-python mss mcp pynput
  2. Estrai tutto lo zip, apri il gioco in finestra, poi:  python {file} controlla
  3. Collega l'AI:  python {file} config-mcp   (incolla il testo nelle impostazioni MCP dell'AI)
     Senza MCP l'AI puo' usare:  python {file} console   (un comando JSON per riga)
  F8 ferma tutto. Con un'altra finestra in primo piano lo script non preme nulla.

PER L'AI CHE RICEVE QUESTO FILE
  Lo script e' il tuo corpo: ~60 volte al secondo muove il personaggio, punta la camera e reagisce.
  Tu fai la strategia. Deve girare sul computer dove e' aperto Roblox: se hai ricevuto solo il testo,
  salvalo come {file} e avvialo li'. Se non puoi eseguire programmi su quel computer, dillo.
    1. guide            leggi strategia, tasti e fasi
    2. start            scegli la fase giusta: il personaggio parte da solo
    3. calibrate        solo la prima volta, da fermo e con sfondo visibile
    4. screenshot       con grid=true vedi le coordinate
    5. learn_target     insegna ogni voce di still_to_learn, 2-3 esempi da distanze diverse:
                        senza bersagli i riflessi collegati restano spenti. Leggi la voce check:
                        se dice DEBOLE il riquadro era sbagliato, usa forget e riprova
    6. bench_start      inizia a registrare la partita
    7. goal, macro, add_rule, phase   gioca; cambia phase appena cambia capitolo o minigioco.
                        click(x, y) serve per menu, voti e pulsanti
    8. wait_event       aspetta il prossimo evento invece di fare screenshot a ripetizione
    9. bench_end        win, loss o draw: scrivi il risultato VERO, serve per il benchmark

FASI: {phases}
"""
'''


def split(path: Path):
    """Ritorna (import esterni, corpo senza import interni ne' docstring, nomi definiti)."""
    source = path.read_text("utf-8")
    tree, lines = ast.parse(source), source.splitlines()
    drop, external, names = set(), [], set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level:
            if any(alias.asname for alias in node.names):
                raise SystemExit(f"{path.name}: import interno con 'as' non supportato")
            drop.update(range(node.lineno, node.end_lineno + 1))
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if not getattr(node, "level", 0):
                external.append(ast.unparse(node))
            drop.update(range(node.lineno, node.end_lineno + 1))
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    first = tree.body[0]
    title = path.stem
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
        title = str(first.value.value).strip().splitlines()[0]
        drop.update(range(first.lineno, first.end_lineno + 1))
    body = "\n".join(l for i, l in enumerate(lines, 1) if i not in drop).strip("\n")
    return external, title, body, names


def bundle(game: str) -> str:
    from rbxkit.games import get

    profile = get(game)
    imports, sections, owner = set(), [], {}
    for path in [SRC / f"{m}.py" for m in ENGINE] + [SRC / "games" / "base.py", SRC / "games" / f"{game}.py"]:
        external, title, body, names = split(path)
        for name in names:
            if name in owner:
                raise SystemExit(f"nome {name!r} definito sia in {owner[name]} sia in {path.name}")
            owner[name] = path.name
        imports.update(external)
        sections.append(f"# {'=' * 78}\n# {title}\n# {'=' * 78}\n\n{body}\n")
    third_party = {i for i in imports if i.split()[1].split(".")[0] in ("cv2", "numpy")}
    file = f"{GAMES[game]}.py"
    head = HEADER.format(title=profile.title, line="=" * len(profile.title), file=file,
                         phases=", ".join(profile.phases))
    body = "\n\n".join(sections)
    return (head + "\n" + "\n".join(sorted(imports - third_party, key=lambda i: (i.startswith("from"), i)))
            + "\n\ntry:\n" + "\n".join(f"    {i}" for i in sorted(third_party))
            + "\nexcept ImportError:\n    sys.exit(\"Mancano le librerie. Esegui: "
              "python -m pip install numpy opencv-python mss mcp pynput\")\n\n\n"
            + body + "\n\nif __name__ == \"__main__\":\n    sys.exit(main(PROFILE, __file__))\n")


def main():
    DIST.mkdir(exist_ok=True)
    files = {}
    for game, name in GAMES.items():
        text = bundle(game)
        compile(text, f"{name}.py", "exec")
        files[f"{name}.py"] = text
        (DIST / f"{name}.py").write_text(text, "utf-8", newline="\n")
    files["LEGGIMI.txt"] = (ROOT / "LEGGIMI.txt").read_text("utf-8").replace("\n", "\r\n")
    files["config.json"] = (ROOT / "config.json").read_text("utf-8")
    with zipfile.ZipFile(DIST / "script-roblox.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in files.items():
            info = zipfile.ZipInfo(f"script-roblox/{name}", (2026, 1, 1, 0, 0, 0))  # zip riproducibile
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, text.encode("utf-8"))
    print(f"{len(GAMES)} script e {DIST / 'script-roblox.zip'}")


if __name__ == "__main__":
    main()
