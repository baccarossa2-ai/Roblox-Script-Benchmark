"""Server MCP: da' i comandi a qualunque AI compatibile (Claude, Gemini CLI, Cursor, Codex...)."""

import functools

from .commands import Commands

MCP_INSTRUCTIONS = """Kit per giocare a Roblox. Un motore locale a ~60 fps muove personaggio e camera; tu decidi la strategia.
1) guide 2) start(phase) 3) calibrate la prima volta 4) screenshot(grid=True)
5) learn_target sulle cose in still_to_learn 6) goal(...) 7) wait_event e reagisci agli eventi.
click(x, y) preme pulsanti e menu. Se learn_target risponde check=DEBOLE il riquadro era sbagliato: ripeti.
Quando il gioco cambia capitolo o minigioco chiama subito phase. Per cio' che richiede riflessi usa add_rule."""


def build_mcp(c: Commands):
    try:                               # SDK MCP 2.x
        from mcp.server import MCPServer
        from mcp.server.mcpserver import Image
    except ImportError:                # SDK MCP 1.x
        from mcp.server.fastmcp import FastMCP as MCPServer, Image

    server = MCPServer(f"roblox-{c.profile.id.replace('_', '-')}", instructions=MCP_INSTRUCTIONS)

    def tool(method, description):
        @functools.wraps(method)
        def call(*args, **kwargs):
            try:
                return method(*args, **kwargs)
            except (ValueError, PermissionError, RuntimeError, OSError) as exc:
                return {"error": str(exc)}     # testo utile all'AI invece di uno stack trace

        call.__annotations__ = {k: v for k, v in method.__annotations__.items() if k != "return"}
        server.tool(name=method.__name__, description=description)(call)

    tool(c.guide, "Strategia, tasti, macro, fasi e cose da imparare.")
    tool(c.start, "Avvia il motore sulla fase indicata. Da qui in poi il personaggio si muove da solo.")
    tool(c.stop, "Ferma tutto e rilascia ogni tasto.")
    tool(c.resume, "Riparte dopo stop o dopo il tasto di emergenza.")
    tool(c.phase, "Cambia capitolo/notte/minigioco: attiva obiettivo e riflessi giusti.")
    tool(c.status, "Stato del motore ed eventi nuovi.")
    tool(c.wait_event, "Aspetta il prossimo evento (massimo 30 s). Preferiscilo a screenshot ripetuti.")
    tool(c.look_for, "Dice se un bersaglio e' visibile adesso, senza muoversi. Accetta @red @green @blue @yellow "
                     "@orange @purple @cyan @white @moving o un nome imparato.")
    tool(c.learn_target, "Insegna un bersaglio da un riquadro dell'ultimo screenshot. kind: object (mondo 3D) o hud "
                         "(interfaccia). Ripeti 2-3 volte da distanze diverse e controlla la voce check.")
    tool(c.learn_state, "Insegna l'aspetto di una zona dello schermo in uno stato (es. region=light, label=red).")
    tool(c.learn_bar, "Insegna una barra (vita, energia) quando e' PIENA.")
    tool(c.forget, "Dimentica un bersaglio, uno stato o una barra.")
    tool(c.goal, "Cosa deve fare il corpo: explore, find, track, goto, collect, flee, walk, still, fight. "
                 "options: es. {\"interact\":\"e\",\"count\":5,\"stop_size\":0.4}.")
    tool(c.press, "Preme tasti insieme per ms millisecondi, es. keys='w+space'.")
    tool(c.click, "Clicca un pulsante o una voce di menu: x e y sono le coordinate dello screenshot.")
    tool(c.macro, "Sequenza: 'm1*3 wait:200 space+m1 q:80', oppure il nome di una macro della guida.")
    tool(c.look, "Gira la camera di gradi relativi: yaw positivo = destra, pitch positivo = su.")
    tool(c.add_rule, "Aggiunge un riflesso controllato a ogni fotogramma: {name, priority, cooldown, when:{...}, do:{...}}. "
                     "when: visible, not_visible, approaching, state, bar_below, bar_above, flicker, dark, tint, "
                     "stuck, every. do: freeze, hold, tap, macro, goal, look, pitch, face, face_away, for.")
    tool(c.remove_rule, "Toglie un riflesso aggiunto con add_rule.")
    tool(c.rules, "Elenca i riflessi, quante volte sono scattati e cosa manca a quelli inattivi.")
    tool(c.calibrate, "Misura la sensibilita' della camera. Da fare una volta, in gioco, all'aperto e da fermi.")
    tool(c.bench_start, "Inizia a registrare una partita per il benchmark.")
    tool(c.bench_note, "Aggiunge un appunto alla partita in corso.")
    tool(c.bench_end, "Chiude la partita: result = win, loss o draw; score facoltativo.")
    tool(c.bench_report, "Percentuale di vittorie con intervallo di confidenza al 95%.")

    @server.tool(description="Immagine attuale del gioco. grid=True disegna le coordinate; show='nome,@red' "
                             "evidenzia i bersagli riconosciuti.")
    def screenshot(grid: bool = False, show: str = "") -> Image:
        return Image(data=c.jpeg(grid, show), format="jpeg")

    return server

