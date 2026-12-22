"""Death Penalty: 19 esperimenti estratti a caso, sopravvive l'ultimo."""

from .base import Phase, Profile

STILL = {"kind": "still"}
EXPLORE = {"kind": "explore", "run": True}
AVOID_KILLER = {"name": "via_dal_killer", "priority": 88, "cooldown": 4.0, "when": {"approaching": "killer"},
                "do": {"goal": {"kind": "flee", "target": "killer", "seconds": 4}}}

PROFILE = Profile(
    id="death_penalty",
    title="Death Penalty",
    url="https://www.roblox.com/games/15654981113/",
    default_phase="attesa",
    self_box=(0.40, 0.35, 0.20, 0.50),
    keys={"emote": "f", "block": "q", "crouch": "c", "reload": "r", "shoot": "m1"},
    macros={"guard": "block:300", "evade": "a+space:250", "combo": "m1*3 wait:200", "shoot": "m1:60"},
    guide="""
Servono circa 18 giocatori per iniziare. La ruota sceglie l'esperimento: leggi il nome e chiama phase.
Meta' degli esperimenti dipende dal caso o dalla fiducia: nessuno script puo' vincerli sempre.

PRINCIPI: leggi le istruzioni prima di muoverti; se vieni nominato e c'e' un timer, scegli SEMPRE qualcosa
(chi non sceglie spesso muore); stai vicino al gruppo ma non al centro; risparmia munizioni per il finale.
""",
    phases={
        "attesa": Phase("Attesa e ruota", goal={"kind": "explore", "run": False}),
        "random_execution": Phase("Random Execution", goal=STILL, tips="Puro caso: nessuna azione utile."),
        "split_or_steal": Phase("Split Or Steal", goal=STILL, tips="""
Dilemma di fiducia: leggi la chat e scegli tu. Nessun automatismo."""),
        "murderer": Phase("Murderer", goal=EXPLORE, rules=[AVOID_KILLER],
                          learn={"killer": "chi ha il machete"}, tips="""
Tieni le distanze da chi si muove in modo sospetto, non chiuderti in stanze con una sola uscita."""),
        "duel": Phase("Duel", goal=STILL,
                      rules=[{"name": "spara_verde", "priority": 95, "cooldown": 1.0, "versus": True,
                              "when": {"state": ["duel_light", "green"]}, "do": {"tap": ["shoot"]}}],
                      learn={"duel_light": "learn_state zona 'duel_light', etichette 'wait' e 'green'"}, tips="""
Vince chi spara per primo DOPO il verde. Sparare prima ti mette in ricarica: mai anticipare.
Il riflesso automatico vale solo in partita privata; altrove reagisci tu con macro shoot."""),
        "water_tank": Phase("Water Tank", goal=STILL, tips="""
Se la vasca non si riempie entro il tempo vivono tutti. Non toccare per sbaglio le pedane di riempimento."""),
        "revive": Phase("Revive", goal=STILL, tips="Scelta sociale: decidi tu chi far tornare."),
        "favorites": Phase("Favorites", goal=STILL, tips="Voto e simpatie: essere gentili in chat aiuta davvero."),
        "showdown": Phase("Showdown (ultimi due)", goal=EXPLORE,
                          learn={"enemy": "l'avversario", "health": "la tua barra della vita"}, tips="""
Usa le coperture, mira alla testa, ricarica solo al riparo. In partita privata: goal track enemy + macro shoot."""),
        "handout": Phase("Handout", goal=STILL, tips="Leggi cosa ti viene dato e a chi conviene darlo."),
        "simon_says": Phase("Simon Says", goal=STILL, tips="""
Esegui SOLO gli ordini che iniziano con 'Simon'. Tutto il resto, compreso l'ordine finale di uccidere, si ignora.
Tieni goal still e usa press o macro solo quando l'ordine e' valido."""),
        "dropper": Phase("Dropper", goal=STILL, tips="""
Se scegli tu, nomina qualcuno entro 30 secondi: se il tempo scade muori tu."""),
        "massacre": Phase("Massacre", goal=EXPLORE, rules=[AVOID_KILLER], learn={"killer": "chi attacca"},
                          tips="Muoviti sempre e cambia direzione: chi sta fermo e' il primo bersaglio."),
        "timebomb": Phase("Timebomb", goal=EXPLORE, learn={"player": "un giocatore qualsiasi"}, tips="""
La bomba esplode dopo circa 30 secondi. Se ce l'hai: goal goto player verso il gruppo piu' vicino, subito.
Se non ce l'hai: allontanati da chi ce l'ha."""),
        "linked": Phase("Linked", goal=STILL, tips="Il tuo destino e' legato a un altro: proteggilo e restagli vicino."),
        "five_buttons": Phase("Five Buttons", goal=STILL, learn={"button": "un pulsante"}, tips="""
Cinque pulsanti, uno uccide. E' caso puro (4 su 5 per la prima scelta)."""),
        "finders_keepers": Phase("Finders Keepers", goal=EXPLORE, learn={"weapon": "l'arma"}, tips="""
Un'arma appare nelle stanze: cerca prima in quelle laterali (goal collect weapon) e conserva i colpi."""),
        "chaos": Phase("Chaos", goal=EXPLORE, rules=[AVOID_KILLER], learn={"killer": "chi spara"},
                       tips="Copertura prima di tutto, poi mira alla testa."),
        "last_pick": Phase("Last Pick", goal=STILL, tips="Regole non trovate: leggi le istruzioni a schermo."),
        "challenge": Phase("Challenge", goal=STILL, tips="Regole non trovate: leggi le istruzioni a schermo."),
    },
    sources=["albertsstuff.fandom.com (elenco dei 19 esperimenti)", "deathpenalty.wiki (comandi, checklist)",
             "namu.wiki (comandi, duello)", "sportskeeda.com"],
    unverified=["regole di Last Pick, Challenge, Handout, Revive, Linked: poche o nessuna fonte",
                "munizioni, stanze e tempi possono cambiare con gli aggiornamenti"],
)
