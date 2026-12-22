"""Bloody Playground (Parco giochi sanguinoso): risse fisiche con ragdoll."""

from .base import Phase, Profile

PROFILE = Profile(
    id="bloody_playground",
    title="Bloody Playground (Parco giochi sanguinoso)",
    url="https://www.roblox.com/games/18879239467/Bloody-playground",
    default_phase="parco",
    camera_mode="locked",
    self_box=(0.36, 0.40, 0.20, 0.50),
    keys={"stomp": "f", "kick": "q", "grab": "g", "drag": "v", "reload": "r", "shift_lock": "ctrl"},
    macros={
        "combo": "m1*3 kick:80 wait:200 m1*2 grab:200",
        "stun": "kick:80 wait:350 stomp:80",
        "dropkick": "w+shift:350 space+kick:90",
        "dash_in": "w+shift:350 space+kick:90",
        "backkick": "s+kick:90",
        "air_stomp": "space:60 wait:180 stomp:80",
        "finish": "stomp:80 wait:350 stomp:80",
        "guard": "s+kick:90", "evade": "s+space:200",
        "throw": "grab:600 wait:150 grab:80",
    },
    learn={"enemy": "una persona in piedi, 3 esempi", "downed": "una persona a terra",
           "health": "learn_bar sulla tua vita, se c'e'", "weapon": "un'arma a terra"},
    guide="""
PRIMA DI INIZIARE premi Ctrl sinistro: attiva lo Shift Lock, necessario alla camera del kit.

COMANDI (pagina ufficiale del gioco): F calpesta, salto + F calpestata aerea, Q calcio,
indietro + Q calcio all'indietro, corsa + salto + Q dropkick, G afferra e lancia, V trascina,
R ricarica, Shift corre.

COME SI VINCE
- Apri con un dropkick, poi calcio per stordire e calpestata su chi e' a terra.
- La presa funziona sui giocatori A TERRA: chi e' in piedi si libera camminando.
- La parata si rompe da dietro, di lato, oppure con calcio o presa.
- La calpestata sulla testa contrasta il dropkick avversario.
- Con le armi: mentre ricarichi non puoi correre ne' saltare, quindi ricarica solo al riparo.
""",
    phases={
        "parco": Phase("Esplora il parco", goal={"kind": "explore"}),
        "armi": Phase("Prendi un'arma", goal={"kind": "goto", "target": "weapon", "interact": "interact"},
                      learn={"weapon": "l'arma a terra"}),
        "rissa": Phase("Rissa (solo partita privata)",
                       goal={"kind": "fight", "target": "enemy", "close": 0.45, "combos": ["combo", "stun"]},
                       rules=[{"name": "finisci_a_terra", "priority": 70, "cooldown": 1.5, "versus": True,
                               "when": {"visible": ["downed", 0.2]}, "do": {"macro": "finish"}}],
                       tips="Impara enemy, downed e health prima di iniziare."),
    },
    sources=["pagina Roblox del gioco (comandi)", "official-bloody-playground-version2.fandom.com (Moves, Guns)",
             "the-official-lore-of-bloody-playground.fandom.com (Combat tips)"],
    unverified=["esiste una versione 'Strix' con tasti diversi (R contrasta, Q/E calci): controlla quale hai aperto",
                "il link di condivisione non e' stato aperto da qui"],
)
