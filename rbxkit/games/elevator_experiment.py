"""The Elevator Experiment (L'esperimento dell'ascensore)."""

from .base import Phase, Profile

PROFILE = Profile(
    id="elevator_experiment",
    title="The Elevator Experiment (L'esperimento dell'ascensore)",
    url="https://www.roblox.com/games/110496171603090/The-Elevator-Experiment",
    default_phase="ascensore",
    self_box=(0.40, 0.35, 0.20, 0.50),
    macros={"jump_forward": "w+space:450", "use": "interact:80"},
    learn={"elevator": "l'interno o la porta dell'ascensore, per saperci tornare",
           "danger": "cio' che uccide in quel piano", "goal_item": "cio' che bisogna raggiungere"},
    guide="""
ONESTA': non esistono guide pubbliche con l'elenco dei piani. La pagina ufficiale dice solo che fino a 20
persone affrontano esperimenti imprevedibili, di abilita', di fortuna o di fiducia. Per questo il profilo non
finge di conoscere i piani: da' una fase per ogni TIPO di prova, e l'AI sceglie quella giusta all'apertura.

A OGNI PIANO
1. Appena si aprono le porte: screenshot, leggi l'obiettivo.
2. Scegli la fase: fermo, corri, schiva, cerca, salta, fiducia.
3. Impara 'danger' o 'goal_item' con un riquadro.
4. Dopo il piano scrivi una nota con bench_note: al prossimo giro saprai gia' cosa fare.
""",
    phases={
        "ascensore": Phase("Dentro l'ascensore", goal={"kind": "still"}, tips="Fermo tra un piano e l'altro."),
        "fermo": Phase("Prova: non muoverti", goal={"kind": "still"},
                       tips="Per semafori, statue e silenzio. Con una luce rosso/verde aggiungi una regola freeze."),
        "corri": Phase("Prova: corri o scappa", goal={"kind": "explore", "run": True}),
        "schiva": Phase("Prova: schiva il pericolo", goal={"kind": "explore", "run": True},
                        learn={"danger": "il pericolo"},
                        rules=[{"name": "via_dal_pericolo", "priority": 88, "cooldown": 2.5,
                                "when": {"approaching": "danger"},
                                "do": {"goal": {"kind": "flee", "target": "danger", "seconds": 2.5}}}]),
        "cerca": Phase("Prova: trova l'oggetto", goal={"kind": "collect", "target": "goal_item", "count": 1,
                                                       "interact": "interact"},
                       learn={"goal_item": "l'oggetto da trovare"}),
        "salta": Phase("Prova: piattaforme", goal={"kind": "still"},
                       tips="Un salto alla volta con macro jump_forward, screenshot dopo ognuno."),
        "fiducia": Phase("Prova: scelta o voto", goal={"kind": "still"}, tips="Decidi tu leggendo la chat."),
        "rientro": Phase("Torna all'ascensore", goal={"kind": "goto", "target": "elevator", "stop_size": 0.8},
                         learn={"elevator": "la porta dell'ascensore"}),
    },
    sources=["pagina Roblox del gioco (descrizione)"],
    unverified=["tutti i tasti: sono quelli standard di Roblox", "elenco dei piani: nessuna fonte trovata",
                "il link di condivisione non e' stato aperto da qui"],
)
