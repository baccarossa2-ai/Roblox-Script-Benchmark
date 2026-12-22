"""Rainbow Friends: capitoli 1 e 2."""

from .base import Phase, Profile

# B e' un interruttore: la macro mette la scatola, aspetta fermo e la toglie, senza ripetersi nel mezzo
HIDE_BLUE = {"name": "scatola_blu", "priority": 90, "cooldown": 7.0, "when": {"approaching": "blue"},
             "do": {"macro": "box_hide", "hold": [], "for": 5.4}}
FLEE_GREEN = {"name": "via_da_verde", "priority": 85, "cooldown": 4.0, "when": {"approaching": "green"},
              "do": {"goal": {"kind": "flee", "target": "green", "seconds": 3}}}
FLEE_ORANGE = {"name": "via_da_arancione", "priority": 88, "cooldown": 4.0, "when": {"approaching": "orange"},
               "do": {"goal": {"kind": "flee", "target": "orange", "seconds": 4}}}
CROUCH_PURPLE = {"name": "accucciati_viola", "priority": 80, "cooldown": 0.2,
                 "when": {"visible": ["purple", 0.08]}, "do": {"hold": ["crouch", "w"], "for": 0.8}}
FLEE_YELLOW = {"name": "via_da_giallo", "priority": 86, "cooldown": 4.0, "when": {"approaching": "yellow"},
               "do": {"goal": {"kind": "flee", "target": "yellow", "seconds": 4}}}
RUN_CYAN = {"name": "via_da_ciano", "priority": 92, "cooldown": 4.0, "when": {"approaching": "cyan"},
            "do": {"goal": {"kind": "flee", "target": "cyan", "seconds": 5}}}

MONSTERS = {"blue": "Blu", "green": "Verde", "orange": "Arancione", "purple": "le mani viola nel condotto",
            "yellow": "Giallo", "cyan": "Ciano"}


def _pick(*names):
    return {n: f"{MONSTERS[n]}: due esempi, da vicino e da lontano" for n in names}


def _night(title, item, what, count, rules, monsters, tips):
    return Phase(title, tips=tips, rules=rules, goal={"kind": "collect", "target": item, "count": count,
                                                       "deliver": "drop"},
                 learn={item: what, **_pick(*monsters)})


PROFILE = Profile(
    id="rainbow_friends",
    title="Rainbow Friends (capitoli 1 e 2)",
    url="https://www.roblox.com/games/7991339063/Rainbow-Friends",
    default_phase="cap1_notte1",
    keys={"box": "b", "crouch": "c", "interact": "e"},
    macros={"box": "box:80", "box_hide": "box:80 wait:5000 box:80"},
    self_box=(0.42, 0.40, 0.16, 0.45),
    guide="""
REGOLE D'ORO
- B mette e toglie la scatola: dentro sei lento, ma Blu non ti prende se ci entri PRIMA che ti veda.
- C accuccia: serve per Viola e per i passaggi bassi.
- Porta gli oggetti alla zona di consegna spesso: se muori con 5 oggetti addosso li perdi.
- Blu insegue a vista. Verde e' cieco: la scatola non serve, conta non toccarlo ne' fare rumore vicino.
- Arancione corre sempre sullo stesso percorso: allontanati dalla sua linea.
- Viola sta nei condotti e nell'acqua: passa accucciato e lontano dalle grate.
- La scatola si toglie col secondo tocco di B: controlla con uno screenshot di non essere rimasto dentro.

CONSEGNA: impara 'drop' appena vedi la zona. Da quel momento il corpo consegna da solo ogni 4 oggetti
(cambia con l'opzione every di collect). Senza 'drop' devi portarli tu con goto.
""",
    learn={"drop": "la zona o il cerchio dove si consegnano gli oggetti"},
    phases={
        "cap1_notte1": _night("Cap. 1, notte 1: 24 blocchi", "block", "un blocco colorato da raccogliere", 24,
                              [HIDE_BLUE], ["blue"], "Solo Blu e' attivo. Impara la mappa: serve per le notti dopo."),
        "cap1_notte2": _night("Cap. 1, notte 2: 15 sacchi di cibo", "food", "un sacco di cibo", 15,
                              [HIDE_BLUE, FLEE_GREEN], ["blue", "green"], "Si aggiunge Verde: tieni le distanze."),
        "cap1_notte3": _night("Cap. 1, notte 3: 14 fusibili", "fuse", "un fusibile", 14,
                              [HIDE_BLUE, FLEE_ORANGE, FLEE_GREEN, CROUCH_PURPLE],
                              ["blue", "green", "orange", "purple"],
                              "Arrivano Arancione e Viola. Non restare in mezzo ai corridoi lunghi."),
        "cap1_notte4": _night("Cap. 1, notte 4: 9 batterie al buio", "battery", "una batteria", 9,
                              [HIDE_BLUE, FLEE_ORANGE, FLEE_GREEN, CROUCH_PURPLE],
                              ["blue", "green", "orange", "purple"],
                              "Al buio i colori cambiano: impara di nuovo batterie e mostri in questa notte."),
        "cap1_finale": Phase("Cap. 1, fuga finale", goal={"kind": "explore", "run": True}, rules=[HIDE_BLUE],
                             learn=_pick("blue"),
                             tips="Corri sempre avanti e segui gli altri. Non fermarti a guardare indietro."),
        "cap2_lampadine": _night("Cap. 2: 25 lampadine", "bulb", "una lampadina", 25, [HIDE_BLUE, FLEE_GREEN],
                                 ["blue", "green"], "Mappa grande: raccogli per zone, una alla volta."),
        "cap2_gas": _night("Cap. 2: 15 taniche di gas", "gas", "una tanica di gas", 15,
                           [FLEE_YELLOW, HIDE_BLUE, FLEE_GREEN], ["yellow", "blue", "green"],
                           "Compare Giallo, che vola: guarda in alto e resta vicino ai ripari."),
        "cap2_looky": _night("Cap. 2: 10 Looky", "looky", "un Looky", 10,
                             [RUN_CYAN, HIDE_BLUE, CROUCH_PURPLE], ["cyan", "blue", "purple"],
                             "Se vedi Ciano da lontano nasconditi SUBITO: dopo il segnale '!' la scatola non basta."),
        "cap2_zucchero": _night("Cap. 2: 9 pacchi di zucchero", "sugar", "un pacco di zucchero", 9,
                                [RUN_CYAN, FLEE_YELLOW, HIDE_BLUE, CROUCH_PURPLE],
                                ["cyan", "yellow", "blue", "purple"], "Tutti i mostri attivi: consegna a ogni oggetto."),
        "cap2_finale": Phase("Cap. 2, carrello e fuga da Ciano", goal={"kind": "explore", "run": True},
                             tips="Dopo il carrello Ciano insegue: corri senza fermarti e passa tra le sbarre."),
    },
    sources=["rainbowfriends.fandom.com (scatola B)", "namu.wiki", "op.gg (quantita')",
             "destructoid.com (capitolo 2)"],
    unverified=["accucciarsi: C secondo NamuWiki, Ctrl/Shift nella pagina di un altro gioco Rainbow Friends",
                "corsa: non confermata; se Shift non corre non succede nulla",
                "capitolo 3: nessuna uscita ufficiale confermata trovata"],
)
