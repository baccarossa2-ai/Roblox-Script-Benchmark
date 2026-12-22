"""Ink Game: tutti i minigiochi, ognuno e' una fase."""

from .base import Phase, Profile

PROFILE = Profile(
    id="ink_game",
    title="Ink Game (tutti i minigiochi)",
    url="https://www.roblox.com/games/99567941238278/Ink-Game",
    default_phase="attesa",
    self_box=(0.40, 0.35, 0.20, 0.50),
    private_reflexes=True,            # la pagina del gioco promette il ban permanente a chi bara
    keys={"dash": "q", "use_item": "m1", "shift_lock": "ctrl", "balance_left": "a", "balance_right": "d"},
    macros={"dash_in": "w+dash:80", "dash_back": "s+dash:80", "hit": "m1*3", "combo": "m1*4 wait:250",
            "evade": "s+dash:80", "jump": "space:80", "equip1": "slot1:60"},
    guide="""
ATTENZIONE: la pagina ufficiale dice che chi bara viene bannato PER SEMPRE, e uno script che reagisce al
posto tuo puo' contare come barare. Per questo qui i riflessi funzionano solo con "server_privato": true.
Senza, il corpo cammina e cerca, ma semafori, corde e cercatori li gestisci tu.

Fra un gioco e l'altro leggi l'annuncio a schermo e chiama SUBITO phase con il minigioco giusto:
ogni fase attiva riflessi diversi. Shift corre, Q scatta (se sbloccato), 1-5 oggetti, sinistro li usa.
L'ordine dei giochi puo' cambiare con gli aggiornamenti: fidati dell'annuncio, non della memoria.
""",
    phases={
        "attesa": Phase("Attesa e dormitorio", goal={"kind": "explore", "run": False}),
        "rlgl": Phase("Semaforo rosso, semaforo verde", needs="stop_rosso", goal={"kind": "walk", "keys": "w", "run": True},
                      rules=[{"name": "stop_rosso", "priority": 99, "cooldown": 0.02,
                              "when": {"state": ["light", "red"]}, "do": {"freeze": True, "for": 0.15}}],
                      learn={"light": "learn_state zona 'light' con etichette 'red' e 'green' (icona o scritta a schermo)"},
                      tips="""
PRIMA della partenza punta la camera verso il traguardo con look. Impara la zona 'light' in entrambi gli
stati: finche' manca, o senza server privato, il corpo resta FERMO e avanzi tu con macro brevi, es. "w:600".
Le regole dicono di muoversi solo col verde: con il rosso il kit lascia ogni tasto e la camera in un fotogramma."""),
        "dalgona": Phase("Dalgona", goal={"kind": "still"}, tips="""
Serve precisione, non velocita': segui il contorno con piccoli look (1-2 gradi) e press m1.
Hai pochi errori a disposizione. L'ombrello e' la forma piu' difficile: qui i potenziamenti aiutano."""),
        "lights_out": Phase("Luci spente", goal={"kind": "explore", "run": True},
                            learn={"enemy": "un giocatore (solo in partita privata)"}, tips="""
Si sopravvive stando lontano dalla mischia: angoli alti e lontani dal centro.
In partita privata puoi usare goal fight enemy."""),
        "tiro_fune": Phase("Tiro alla fune", goal={"kind": "still"},
                           rules=[{"name": "tira", "priority": 90, "cooldown": 0.18, "versus": True,
                                   "when": {"visible": "marker_ok"}, "do": {"tap": ["space"]}}],
                           learn={"marker_ok": "kind=hud: l'indicatore quando e' DENTRO la zona giusta, riquadro stretto"},
                           tips="""
Spazio quando l'indicatore e' dentro la zona. A tempo, non a raffica: gli errori aiutano gli avversari.
E' una gara fra squadre: il riflesso automatico vale solo in partita privata; altrove usa press space."""),
        "nascondino": Phase("Nascondino", goal={"kind": "explore", "run": True},
                            learn={"exit_door": "la porta di uscita", "key": "la chiave", "seeker": "chi cerca, col coltello"},
                            rules=[{"name": "via_dal_cercatore", "priority": 88, "cooldown": 4.0,
                                    "when": {"approaching": "seeker"},
                                    "do": {"goal": {"kind": "flee", "target": "seeker", "seconds": 4}}}],
                            tips="""
Chi si nasconde: con la chiave apri le porte e raggiungi l'uscita, oppure resisti fino allo scadere del tempo.
Chi cerca: devi eliminare almeno una persona prima della fine."""),
        "salto_corda": Phase("Salto della corda", goal={"kind": "still"},
                             rules=[{"name": "salta_corda", "priority": 90, "cooldown": 0.6,
                                     "when": {"approaching": "rope"}, "do": {"tap": ["jump"]}}],
                             learn={"rope": "la corda quando sta arrivando ai piedi"}, tips="""
Un suono 'swoosh' annuncia la corda: salta subito dopo. Dopo ogni salto rimetti l'indicatore di equilibrio
al centro (di solito A/D: controlla i tasti a schermo) e solo dopo avanza di un passo."""),
        "ponte_vetro": Phase("Ponte di vetro", goal={"kind": "still"}, tips="""
Un vetro per fila regge, l'altro no. Non esiste un modo onesto di saperlo in anticipo: resta indietro,
fai uno screenshot dopo ogni salto altrui e ricorda la sequenza (sinistra/destra).
Allinea con look e salta con macro "w+space:420". Con il potere Glass Manufacturer's Vision i vetri si vedono."""),
        "mingle": Phase("Mingle", goal={"kind": "still"}, learn={"room": "la porta di una stanza aperta"}, tips="""
Quando la musica si ferma leggi il NUMERO: in ogni stanza deve entrare esattamente quel numero di persone.
Durante la musica girati gia' verso una stanza vicina, poi goal goto room. Se la stanza e' piena cambia subito."""),
        "squid_game": Phase("Squid Game finale", goal={"kind": "explore", "run": True},
                            learn={"enemy": "l'avversario", "health": "learn_bar sulla tua vita"}, tips="""
Duello finale. In partita privata: goal fight enemy con combos ["combo"]. Altrove combatti tu con macro e look."""),
        "sky_squid": Phase("Sky Squid Game", goal={"kind": "still"}, learn={"enemy": "un avversario"}, tips="""
Piattaforme sospese: il pericolo principale e' cadere. Resta al centro, dai le spalle alla parte sicura,
niente scatti verso il bordo. Per questo la fase parte da ferma."""),
        "ribelli": Phase("Finale dei ribelli", goal={"kind": "explore", "run": True}, tips="""
Procedi con la squadra, usa i ripari e ricarica solo al coperto. Poche fonti: leggi gli obiettivi a schermo."""),
    },
    sources=["pagina Roblox del gioco (Shift Lock: Ctrl o Alt sinistro, Q scatto)", "deltiasgaming.com", "gamerant.com", "sportskeeda.com (salto della corda)", "propelrc.com",
             "robloxdatabase.com (nascondino)"],
    unverified=["tasti dell'equilibrio nel salto della corda", "forma dell'indicatore nel tiro alla fune: le fonti non concordano",
                "Sky Squid e ribelli: pochi dettagli trovati"],
)
