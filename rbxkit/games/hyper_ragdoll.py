"""Hyper Realistic Ragdoll: sandbox con manichini, senza una vera vittoria."""

from .base import Phase, Profile

PROFILE = Profile(
    id="hyper_ragdoll",
    title="Hyper Realistic Ragdoll",
    url="https://www.roblox.com/games/101277003916102/",
    default_phase="libero",
    camera_mode="locked",             # il tasto destro lancia i manichini: non usarlo per la camera
    keys={"grab": "m1", "throw": "m2", "spawn": "g", "scan": "v", "revive": "r", "interact": "e",
          "free_cam": "l", "drop": "backspace", "slot6": "6", "slot7": "7"},
    macros={
        "grab_throw": "grab:120 wait:250 wheel:3 wait:100 throw:80",
        "far_throw": "grab:120 wait:200 w+space:300 throw:80",
        "spawn_five": "spawn wait:350 spawn wait:350 spawn wait:350 spawn wait:350 spawn",
        "push": "throw:80", "use_tool": "m1:80", "check_damage": "scan:80 wait:600",
    },
    learn={"dummy": "un manichino intero, in piedi e a terra", "machine": "la macchina da usare"},
    guide="""
ATTENZIONE: secondo piu' fonti il gioco e' stato RIMOSSO da Roblox all'inizio di dicembre 2026.
Se la pagina non si apre non e' colpa del kit. "Realistic Ragdoll Engine" e' un gioco simile.

E' una sandbox: non esiste "vincere". Per un benchmark misurabile usa obiettivi numerici, ad esempio
manichini lanciati in 3 minuti, oppure macchine attivate in 5 minuti.

COMANDI: sinistro afferra, destro lancia (a mani vuote spinge), rotella avvicina/allontana,
1-7 strumenti, E interagisce con macchine e veicoli, R rianima, Backspace lascia lo strumento.
La camera del kit richiede la prima persona o lo Shift Lock.
""",
    phases={
        "libero": Phase("Esplorazione", goal={"kind": "explore"}),
        "lanci": Phase("Afferra e lancia", goal={"kind": "goto", "target": "dummy", "stop_size": 0.4},
                       learn={"dummy": "un manichino intero"},
                       tips="Quando arriva l'evento 'arrived' usa macro grab_throw, poi di nuovo goto dummy."),
        "macchine": Phase("Macchine e veicoli",
                          goal={"kind": "goto", "target": "machine", "interact": "interact"},
                          learn={"machine": "la macchina o il pulsante da attivare"}),
    },
    sources=["games.gg", "bloxgg.org", "allthings.how", "ofzenandcomputing.com (rimozione)"],
    unverified=["scansione: V in una guida, Z in un'altra", "G per creare manichini: cambiato con Update 3",
                "tasti personalizzabili dalle impostazioni del gioco"],
)
