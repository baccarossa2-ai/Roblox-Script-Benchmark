"""The Strongest Battlegrounds: duelli 1 contro 1."""

from .base import Phase, Profile

FIGHT = {"kind": "fight", "target": "enemy", "close": 0.42,
         "combos": ["combo_base", "combo_uppercut", "combo_short"]}

PROFILE = Profile(
    id="strongest_battlegrounds",
    title="The Strongest Battlegrounds",
    url="https://www.roblox.com/games/10449761463/The-Strongest-Battlegrounds",
    default_phase="allenamento",
    camera_mode="locked",
    run_style="double_w",
    self_box=(0.36, 0.40, 0.20, 0.50),
    keys={"block": "f", "dash": "q", "evasive": "q", "ultimate": "g",
          "move1": "1", "move2": "2", "move3": "3", "move4": "4"},
    macros={
        # Saitama (The Strongest Hero): 1 Normal Punch, 2 Consecutive, 3 Shove, 4 Uppercut
        "combo_base": "m1*3 space:80 m1 wait:250 move2:80 wait:900 w+dash:80 wait:150 m1*4",
        "combo_uppercut": "m1*3 move4:80 wait:450 d+dash:80 wait:150 m1*3 move1:80",
        "combo_short": "m1*3 move3:80 wait:300",
        "wall": "m1*4 w+dash:80",
        "dash_in": "w+dash:80",
        "dash_left": "a+dash:80", "dash_right": "d+dash:80", "dash_back": "s+dash:80",
        "guard": "block:420", "evade": "evasive:60",
        "ult": "ultimate:80",
    },
    learn={"enemy": "l'avversario intero, 3 esempi: vicino, medio, lontano",
           "health": "learn_bar sulla TUA barra della vita quando e' piena (serve per parare)"},
    guide="""
PRIMA DI INIZIARE: Esc > Impostazioni > Shift Lock Switch = Attivo, poi premi il tasto Shift Lock.
La camera del kit lavora in modalita' bloccata, quindi senza Shift Lock non gira.

COME SI VINCE
- I colpi base (M1) a catena sono la base di tutto; dopo il terzo si concatena una mossa.
- F blocca solo i colpi FRONTALI: chi scatta di lato (A/D + Q) ti colpisce lo stesso, e viceversa.
- Il colpo dall'alto (salto, poi M1) supera la parata e atterra l'avversario.
- Quarto M1 vicino a un muro e subito scatto in avanti = wall combo (circa 12% di danno).
- Q mentre sei a terra = evasione. Ricarica lunga: tienila per le combo pericolose.
- Dopo che l'avversario ha usato la sua evasione, attacca senza paura: non puo' piu' scappare.
- G con la barra piena = ultimate: usala da vicino, quando l'avversario non puo' scattare.

CAMBIO PERSONAGGIO: le macro valgono per Saitama. Con altri personaggi leggi le 4 mosse a schermo
e usa macro con testo tuo, per esempio "m1*3 move1 wait:400 move2".
""",
    phases={
        "allenamento": Phase("Manichino", goal={"kind": "explore"}, tips="""
Il server privato ha i manichini. Impara 'enemy' sul manichino, poi prova le combo con macro e
controlla quali vanno a segno: i tempi dipendono da ping e aggiornamenti."""),
        "duello": Phase("Duello (solo partita privata)", goal=FIGHT, tips="""
Impara 'enemy' e 'health' prima di cominciare. Il corpo insegue, attacca e para da solo; tu
guarda gli eventi e decidi quando usare macro ult o cambiare combo."""),
    },
    sources=["primagames.com (comandi)", "games.gg (guida combattimento)", "gamezebo.com (combo)",
             "the-strongest-battlegrounds.wiki (combo iniziali)"],
    unverified=["scatto: Q secondo Prima Games e AllRoblox, Shift secondo Deltia's Gaming",
                "blocco: F secondo Prima Games e games.gg, tasto destro secondo Deltia's Gaming",
                "pause delle combo: da regolare sul manichino"],
)
