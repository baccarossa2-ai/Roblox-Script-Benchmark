"""Script universale: funziona in qualunque gioco Roblox con i comandi standard."""

from .base import Phase, Profile

PROFILE = Profile(
    id="universal",
    title="Qualunque gioco Roblox",
    default_phase="gioca",
    self_box=(0.40, 0.35, 0.20, 0.50),
    guide="""
METODO PER UN GIOCO MAI VISTO
1. screenshot: leggi titolo, istruzioni a schermo e tasti indicati dal gioco.
2. Se un tasto e' diverso dal solito, usalo subito con `press`; chiedi al proprietario di fissarlo in config.json, alla voce keys.
3. learn_target su cio' che conta: l'obiettivo, il pericolo, la porta, la moneta. Due o tre esempi
   da distanze diverse rendono il riconoscimento molto piu' solido.
4. goal: collect per raccogliere, goto per raggiungere, find per cercare, flee per scappare.
5. add_rule per ogni cosa che richiede riflessi: tu decidi UNA volta, la regola reagisce a ogni fotogramma.
6. wait_event invece di fare screenshot a ripetizione: ti sveglia solo quando succede qualcosa.

REGOLE PRONTE DA ADATTARE
- Semaforo (fermo col rosso): learn_state su zona+etichetta, poi
  {"name":"stop","priority":95,"when":{"state":["luce","rosso"]},"do":{"freeze":true}}
- Barra a tempo: learn_target kind=hud del cursore dentro la zona giusta, poi
  {"name":"ritmo","when":{"visible":"centro_ok"},"do":{"tap":["space"]},"cooldown":0.25}
- Pericolo che si avvicina: {"name":"via","priority":80,"when":{"approaching":"mostro"},
  "do":{"goal":{"kind":"flee","target":"mostro"}},"cooldown":4}
- Lava o vuoto rosso: {"name":"salta","when":{"tint":["red",0.35]},"do":{"tap":["jump"]}}
""",
    phases={
        "gioca": Phase("Esplora e gioca", goal={"kind": "explore"},
                       tips="Parte esplorando, cosi' il personaggio si muove mentre studi il gioco."),
        "fermo": Phase("Fermo", goal={"kind": "still"}, tips="Per menu, negozi e dialoghi."),
        "percorso": Phase("Obby / parkour", goal={"kind": "still"}, tips="""
Un obby punisce i movimenti automatici: usa look per allinearti e macro brevi, un salto alla volta,
per esempio "w:250 space+w:450". Fai uno screenshot dopo ogni salto."""),
    },
    unverified=["i tasti specifici di ogni gioco: leggili a schermo"],
)
