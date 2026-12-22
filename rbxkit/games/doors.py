"""DOORS: Hotel, Miniere, Outdoors, piu' i piani segreti Rooms e Backdoor."""

from .base import Phase, Profile

HIDE = {"kind": "goto", "target": "hiding_spot", "stop_size": 0.45, "interact": "interact",
        "timeout": 6, "stay": 9}      # Hide caccia fuori dopo circa 12 s

# Riflessi validi in ogni piano
RUSH = {"name": "nasconditi_luci", "priority": 90, "cooldown": 9.0, "when": {"flicker": True},
        "do": {"goal": HIDE}}
EYES = {"name": "non_guardare_eyes", "priority": 96, "cooldown": 0.05, "when": {"visible": "eyes"},
        "do": {"pitch": -70, "hold": ["w"], "for": 2.0}}
SCREECH = {"name": "guarda_screech", "priority": 97, "cooldown": 0.05, "when": {"visible": "screech"},
           "do": {"face": "screech", "for": 0.4}}
HALT = {"name": "girati_halt", "priority": 95, "cooldown": 3.0, "when": {"visible": "halt_sign"},
        "do": {"look": [180, 0], "hold": ["w"], "for": 1.5}}
LOOKMAN = {**EYES, "name": "non_guardare_lookman", "when": {"visible": "lookman"}}
A90 = {"name": "fermo_a90", "priority": 99, "cooldown": 0.05, "when": {"visible": "a90"},
       "do": {"freeze": True, "for": 1.2}}
BRAMBLE = {"name": "fermo_bramble", "priority": 98, "cooldown": 0.05, "when": {"visible": "bramble_light"},
           "do": {"freeze": True, "for": 0.5}}
FIGURE = {"name": "accucciati_figure", "priority": 85, "cooldown": 0.2, "when": {"visible": "figure"},
          "do": {"hold": ["crouch"], "for": 1.5}}
SURGE = {"name": "riparo_surge", "priority": 90, "cooldown": 8.0, "when": {"approaching": "surge"},
         "do": {"goal": {**HIDE, "target": "shelter", "stay": 11}}}
GROUNDSKEEPER = {"name": "via_dal_giardiniere", "priority": 87, "cooldown": 4.0,
                 "when": {"approaching": "groundskeeper"},
                 "do": {"goal": {"kind": "flee", "target": "groundskeeper", "seconds": 4}}}
HEARTBEAT = [{"name": f"battito_{side}", "priority": 92, "cooldown": 0.35, "when": {"visible": f"battito_{side}"},
              "do": {"tap": [key]}} for side, key in (("sx", "q"), ("dx", "e"))]

NEXT_DOOR = {"kind": "collect", "target": "door", "count": 200, "stop_size": 0.75, "run": False}
COMMON_LEARN = {
    "door": "la porta con il NUMERO (non quella laterale), 3 esempi",
    "hiding_spot": "armadio o letto dove nascondersi, 3 esempi",
    "eyes": "Eyes, la massa di occhi luminosi", "screech": "Screech, il volto nero coi denti",
    "halt_sign": "la scritta/scena di Halt che dice di girarti", "key": "la chiave",
}

PROFILE = Profile(
    id="doors",
    title="DOORS (tutti i piani)",
    url="https://www.roblox.com/games/6516141723/DOORS",
    default_phase="hotel",
    camera_mode="locked",             # prima persona; il tasto destro ispeziona gli oggetti
    run_style=None,                   # Shift ha due usi possibili (corsa o accucciarsi): meglio non toccarlo
    keys={"crouch": "c", "interact": "e", "use_item": "m1", "inspect": "m2", "drop": "x", "slot6": "6"},
    macros={"open": "interact:80", "unlock": "interact:1200", "hide": "interact:80", "light": "slot1:60 wait:250 use_item:60",
            "ambush_cycle": "w:200 wait:900 interact:80", "crouch_toggle": "crouch:60"},
    guide="""
REGOLA NUMERO UNO: guarda il numero della prossima porta. Se una porta mostra un numero diverso da
quello successivo e' DUPE: non aprirla.

SEGNALE -> RISPOSTA
- Luci che tremano + rumore forte: RUSH. Il riflesso entra nell'armadio (E) e resta fermo 9 secondi.
  Mentre sei nascosto non dare comandi di movimento: camminare fa uscire. Dopo circa 12 s HIDE ti caccia.
- Urlo acuto, spesso SENZA luci che tremano: AMBUSH. Passa 2 o 3 volte: esci e rientra (macro ambush_cycle).
  Qui il riflesso delle luci puo' non bastare: se lo riconosci usa subito goal goto hiding_spot con stay 9.
- "Psst" in una stanza buia: SCREECH. Giralo e guardalo subito. Tieni una luce accesa.
- Bagliore con tanti occhi: EYES. Non guardarlo: camera a terra e vai avanti (il riflesso lo fa da solo).
- Corridoio blu e avviso di girarsi: HALT. Inverti direzione ogni volta che compare.
- Occhi sui muri: SEEK in arrivo. Nell'inseguimento segui le luci guida e non fermarti mai.
- FIGURE e' cieco e sente i rumori: accucciato sempre, lontano da lui.
- Porta chiusa: con la chiave tieni premuto E (macro unlock).
- Gioco del battito: Q per la meta' sinistra, E per la destra, quando toccano il cuore.
- Tappeti d'erba/trappole a terra: SNARE. Serve luce per vederle.
- Troppo tempo nella stessa stanza: DREAD o HIDE. Apri la porta successiva, non restare negli armadi.
- Crocifisso: conservalo per Rush, Ambush, Halt o Seek, non sprecarlo su Eyes.

RITMO: apri cassetti nelle prime stanze (torcia, grimaldelli, vitamine, monete), poi vai deciso.
""",
    learn=COMMON_LEARN,
    phases={
        "hotel": Phase("Piano 1, Hotel (porte 1-100)", goal=NEXT_DOOR,
                       rules=[SCREECH, EYES, HALT, RUSH], tips="""
Se una stanza e' chiusa a chiave cerca 'key' con collect e torna alla porta.
Alla porta 50 passa alla fase biblioteca, alla 100 alla fase quadro_elettrico."""),
        "biblioteca": Phase("Porta 50, biblioteca con Figure", goal={"kind": "still"}, rules=[*HEARTBEAT, FIGURE],
                            learn={"figure": "Figure, alto e rosso-marrone", "book": "i libri che brillano",
                                   "battito_sx": "kind=hud: la meta' BLU mentre tocca il cuore, riquadro stretto",
                                   "battito_dx": "kind=hud: la meta' ROSSA mentre tocca il cuore, riquadro stretto",
                                   "paper": "il foglio con i simboli"}, tips="""
1) Resta accucciato (tasto crouch) per tutta la stanza: Figure sente passi, libri e lucchetto.
2) Prendi il foglio sulla scrivania: mostra i simboli nell'ordine del codice.
3) Raccogli i libri: ognuno associa un simbolo a una cifra. Annotali leggendo gli screenshot.
4) Sostituisci i simboli con le cifre e scrivi il codice nel lucchetto della porta.
5) Se Figure si avvicina entra in un armadio. Se compare il gioco del battito, premi i tasti a tempo.
Muoviti solo quando Figure e' lontano: qui vince la calma, non la velocita'."""),
        "seek": Phase("Inseguimento di Seek", goal={"kind": "explore", "run": True},
                      learn={"guiding_light": "la luce azzurra che indica la strada"}, tips="""
Tieni w sempre premuto e punta alla luce guida: goal goto guiding_light. Accucciati sotto gli ostacoli
con press crouch e schiva le mani dai lati. Non girarti mai indietro."""),
        "quadro_elettrico": Phase("Porta 100, quadro elettrico", goal={"kind": "still"}, rules=[FIGURE],
                                  learn={"figure": "Figure", "breaker": "un interruttore (breaker) da raccogliere"},
                                  tips="""
1) Accucciato, raccogli i 10 interruttori (breaker).
2) Al quadro: il numero mostrato indica quale interruttore, il quadrato pieno = acceso, vuoto = spento.
   I numeri coperti si ricavano per esclusione.
3) Finito il quadro corri dritto all'ascensore: qui la velocita' conta piu' del silenzio."""),
        "miniere": Phase("Piano 2, Miniere (porte 100-200)", goal=NEXT_DOOR,
                         rules=[SCREECH, EYES, HALT, RUSH],
                         learn={"giggle": "Giggle attaccato al soffitto", "gloombat": "i pipistrelli Gloombat",
                                "fuse": "il fusibile del generatore"}, tips="""
- GIGGLE sta sul soffitto: guarda in alto prima di entrare, colpiscilo con un oggetto o aggiralo.
- GLOOMBAT e' attratto dalle luci elettriche: spegni la torcia, i bastoncini luminosi vanno bene.
- Stanze con avviso di gas: niente accendini ne' fiamme.
- Generatori: trova i fusibili, inseriscili, poi tira la leva."""),
        "grumble": Phase("Miniere, nido dei Grumble (circa porta 150)", goal={"kind": "still"},
                         learn={"grumble": "Grumble", "anchor": "l'ancora con la lettera"}, tips="""
Le ancore hanno una lettera e un codice da inserire. Resta nei cunicoli stretti, dove Grumble non entra,
aspetta che passi e poi spostati verso l'ancora successiva."""),
        "diga": Phase("Miniere, diga con Seek (porta 200)", goal={"kind": "explore", "run": True},
                      learn={"valve": "la valvola evidenziata"}, tips="""
Gira le valvole evidenziate (goto valve con interact) e continua a spostarti: fermarsi vuol dire essere presi."""),
        "outdoors": Phase("The Outdoors", goal={"kind": "explore", "run": False},
                          rules=[SCREECH, BRAMBLE, SURGE, GROUNDSKEEPER, RUSH],
                          learn={"bramble_light": "la luce di Bramble accesa", "surge": "Surge",
                                 "shelter": "una casetta o un armadio", "groundskeeper": "il giardiniere"},
                          tips="""
Si entra dalla serra dell'Hotel (porte 90-99): servono cesoie o multiuso e una chiave scheletro.
Qui l'avanzamento si misura in METRI, non in porte: segui il sentiero.
- GROUNDSKEEPER: attacca chi cammina sull'erba. Se ti insegue, uscire dall'erba lo ferma.
- MANDRAKE: raccoglilo e ripiantalo nella sua buca per calmarlo.
- SURGE: uno o due fulmini verdi lo annunciano. Stai al coperto circa 10 secondi.
- BRAMBLE: fermo immobile finche' la sua luce e' accesa (riflesso automatico).
- MONUMENT ed EYESTALK: poche fonti; osserva prima di avvicinarti."""),
        "rooms": Phase("The Rooms (A-1 -> A-1000)", goal=NEXT_DOOR,
                       rules=[A90, {**RUSH, "name": "nasconditi_a60"}],
                       learn={"a90": "il volto di A-90 a schermo intero", "hiding_spot": "l'armadietto"}, tips="""
- A-60: come Rush, veloce e da lontano. Armadietto appena senti il rumore.
- A-90: quando il volto appare, FERMO, senza muovere nemmeno la camera (riflesso automatico, priorita' massima).
- A-120: come Ambush ma basta restare nascosti.
Da A-200 compaiono stanze con un'uscita. Mille stanze richiedono ore: A-200 e' un buon obiettivo."""),
        "backdoor": Phase("The Backdoor", goal=NEXT_DOOR,
                          rules=[LOOKMAN, {**RUSH, "name": "nasconditi_blitz"}],
                          learn={"lookman": "Lookman, il volto con gli occhi", "lever": "la leva del tempo"}, tips="""
- Parti con UN minuto: ogni leva aggiunge 15, 30 o 60 secondi (goto lever con interact). A zero arriva HASTE.
- Le porte vanno da -50 a -01.
- BLITZ: come Rush ma puo' tornare e aspettarti fuori dall'armadio. Guarda prima di uscire.
- LOOKMAN: camera a terra (riflesso automatico).
- VACUUM: non aprire porte senza numero."""),
    },
    sources=["doors-game.fandom.com (comandi, nascondigli, entita', Outdoors, Rooms, Backdoor)",
             "doorsgame.wiki (Figure)", "destructoid.com e robloxden.com (entita')",
             "progameguides.com (Miniere)", "rblxguide.com e oofwiki.com (Outdoors)", "doorsatlas.com (Backdoor)"],
    unverified=["dettagli porte 150-200 delle Miniere", "Shift: la wiki lo indica sia per correre sia per accucciarsi",
                "riflesso del battito: provalo prima, dipende da quanto e' stretto il riquadro insegnato"],
)
