"""Mani, macro, visione, comandi, benchmark, server MCP e strutture Windows."""

import asyncio
import ctypes
import json
import time

import cv2
import numpy as np
import pytest

from helpers import BLUE, GOLD, make, run, teach
from rbxkit import backend
from rbxkit.bench import Bench, wilson
from rbxkit.commands import Commands
from rbxkit.config import DEFAULTS, load_config
from rbxkit.games import GAMES, get
from rbxkit.goals import make_goal
from rbxkit.hands import Hands, parse_macro
from rbxkit.rules import Rule
from rbxkit.sim import SimBackend, Thing
from rbxkit.vision import TargetStore, Vision


# ---------------------------------------------------------------- profili


@pytest.mark.parametrize("profile", GAMES.values(), ids=lambda p: p.id)
def test_every_profile_is_coherent(profile):
    for text in profile.macros.values():
        assert parse_macro(text, profile.keys)
    for key in profile.keys.values():
        assert parse_macro(key)
    learnable = set(profile.learn)
    for name, phase in profile.phases.items():
        known = learnable | set(phase.learn)
        assert profile.explain(name)["phase"]["title"]
        if phase.goal:
            goal = make_goal(phase.goal)
            assert not getattr(goal, "target", "") or goal.target in known, (name, goal.target)
        for spec in profile.rules + phase.rules:
            rule = Rule(spec)
            if "goal" in rule.do:
                target = getattr(make_goal(rule.do["goal"]), "target", "")
                assert not target or target in known, (name, rule.name, target)
            if "macro" in rule.do:
                assert rule.do["macro"] in profile.macros
            for kind in ("visible", "approaching", "state"):
                if kind in rule.when:
                    value = rule.when[kind]
                    what = value[0] if isinstance(value, list) else value
                    assert what in known, (name, rule.name, what)


def test_requested_games_are_all_there():
    assert set(GAMES) == {"universal", "strongest_battlegrounds", "hyper_ragdoll", "rainbow_friends", "doors",
                          "ink_game", "bloody_playground", "death_penalty", "elevator_experiment"}


# ---------------------------------------------------------------- mani


def test_macro_syntax():
    events = parse_macro("m1*2 wait:100 space+m1:80 wheel:-2 block", {"block": "f"})
    assert [k for _, kind, k in events if kind == "down"] == ["m1", "m1", "space", "m1", "f"]
    assert [e[0] for e in events] == sorted(e[0] for e in events)
    for bad in ("wait", "m1:abc", "pippo", "m1*0", "m1*999", "w:99999", "wait:9000*9"):
        with pytest.raises(ValueError):
            parse_macro(bad)


def test_no_key_is_ever_left_pressed():
    b = SimBackend(latency=0)
    h = Hands(b)
    h.hold({"w"})
    h.run_macro(parse_macro("shift+q:300 m1*3"))
    h.tap("e")
    for _ in range(5):
        h.update()
        b.sleep(0.02)
    h.release_all()
    b.sleep(0.05)
    assert not h.down and not b.keys


def test_double_tap_run():
    b = SimBackend(latency=0)
    h = Hands(b)
    h.double_tap_hold("w")
    for _ in range(20):
        h.hold({"w"})
        h.update()
        b.sleep(0.016)
    assert [k for _, k in b.presses] == ["w", "w"] and "w" in b.keys


# ---------------------------------------------------------------- sicurezza


def test_focus_loss_and_panic_release_everything(tmp_path):
    b, e = make(tmp_path)
    e.set_goal({"kind": "walk", "keys": "w", "run": True})
    run(e, 0.5)
    assert "w" in b.keys
    b.is_focused = False
    run(e, 0.3)
    assert not b.keys and e.status()["blocked"]
    pressed = len(b.presses)
    run(e, 0.5)
    assert len(b.presses) == pressed      # niente tasti in altre finestre
    b.is_focused = True
    run(e, 0.3)
    assert "w" in b.keys
    e._running = b.is_panic = True
    e.step()
    b.sleep(0.2)
    assert not b.keys and not e.running


def test_assist_levels(tmp_path):
    b, e = make(tmp_path, assist=0)
    with pytest.raises(PermissionError):
        e.set_goal({"kind": "explore"})
    run(e, 0.5)
    assert not b.presses
    b, e = make(tmp_path, assist=1)
    e.add_rule({"name": "r", "when": {"every": 0.1}, "do": {"tap": ["e"]}})
    run(e, 0.5)
    assert "e" not in [k for _, k in b.presses]


def test_crash_releases_keys(tmp_path):
    b, e = make(tmp_path)
    b.sleep = lambda s: b._advance(max(0.0, s))
    e.set_goal({"kind": "walk", "keys": "w"})
    calls = [0]
    real = b.grab

    def grab():
        calls[0] += 1
        if calls[0] > 20:
            raise RuntimeError("schermo perso")
        return real()

    b.grab = grab
    e.start()
    e._thread.join(10)
    assert "schermo perso" in e.failure and not e.hands.down


# ---------------------------------------------------------------- visione


def test_targets_survive_restart_and_bad_names(tmp_path):
    key = Thing("key", 0, 30, GOLD)
    b, e = make(tmp_path, [key])
    teach(e, "chiave d'oro".replace("'", ""), key)
    again = Vision(TargetStore(e.vision.store.folder))
    again.update(b._render(), 0)
    found = again.find("chiave doro")
    assert found and abs(found.cx - 320) < 6
    for bad in ("../fuori", "", "a/b", "x" * 80):
        with pytest.raises(ValueError):
            e.vision.store.learn_target(bad, b._render(), (10, 10, 30, 30))
    with pytest.raises(ValueError, match="riquadro"):
        e.vision.store.learn_target("ok", b._render(), (5000, 5000, 10, 10))


def test_absent_target_is_not_hallucinated(tmp_path):
    key = Thing("key", 0, 30, GOLD)
    b, e = make(tmp_path, [key, Thing("box", 10, 25, BLUE)])
    teach(e, "key", key)
    key.alive = False
    seen = 0
    for yaw in range(0, 360, 5):
        b.yaw = yaw
        e.vision.update(b._render(), yaw)
        seen += bool(e.vision.find("key"))
    assert seen == 0


def test_bar_and_hud(tmp_path):
    store = TargetStore(tmp_path)
    frame = np.random.default_rng(1).integers(60, 90, (360, 640, 3), np.uint8)
    frame[20:32, 100:300] = (50, 210, 60)
    assert store.learn_bar("health", frame, (100, 20, 200, 12))["fill"] > 0.97
    frame[20:32, 180:300] = (30, 30, 30)
    assert store.bar("health", frame) == pytest.approx(0.4, abs=0.03)
    cv2.putText(frame, "PREMI E", (400, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    store.learn_target("prompt", frame, (395, 175, 125, 32), "hud")
    v = Vision(store)
    v.update(frame, 0)
    assert abs(v.find("prompt").cx - 457) < 4
    v.update(np.full_like(frame, 70), 1)
    assert v.find("prompt") is None


# ---------------------------------------------------------------- comandi e benchmark


def make_commands(folder, game, **cfg):
    sim = SimBackend([Thing("key", 0, 30, GOLD)], mode=get(game).camera_mode or "rmb")
    cfg = {**DEFAULTS, "camera": {**DEFAULTS["camera"], "deg_per_count": 0.4}, **cfg}
    c = Commands(get(game), cfg, folder, lambda: sim)
    c.sim = sim
    return c


def key_box(sim):
    size = sim._focal / 30
    return 320 - 1.5 * size, 180, 3 * size, 5 * size


def test_command_flow(tmp_path):
    c = make_commands(tmp_path, "doors")
    with pytest.raises(ValueError, match="start"):
        c.status()
    with pytest.raises(ValueError, match="disponibili"):
        c.start("piano99", autorun=False)
    started = c.start("rooms", autorun=False)
    assert "a90" in started["still_to_learn"]["targets"]
    assert "fermo_a90" in started["still_to_learn"]["sleeping_reflexes"]
    assert c.frame(grid=True).shape == (360, 640, 3)
    assert c.learn_target("door", *key_box(c.sim))["samples"] == 1
    assert c.look_for("door")["found"][0]["name"] == "door"
    assert c.goal("goto", "door", {"interact": "e"})["goal"]["target"] == "door"
    assert c.phase("hotel")["title"].startswith("Piano 1")
    assert c.add_rule({"name": "r", "when": {"visible": "boh"}, "do": {"tap": ["e"]}})["missing"] == ["boh"]
    c.bench_start("claude")
    c.bench_note("primo tentativo")
    assert c.bench_end("win", 12)["result"] == "win"
    assert c.bench_report()[0]["win_rate"] == 1.0
    assert c.calibrate()["deg_per_count"] == pytest.approx(0.4, rel=0.08)
    assert c.start(autorun=False)["calibrated"]
    c.close()


def test_owner_can_change_keys_per_game(tmp_path):
    c = make_commands(tmp_path, "doors", keys={"doors": {"crouch": "ctrl"}, "ink_game": {"dash": "x"}})
    c.start(autorun=False)
    assert c.engine.key("crouch") == "ctrl" and c.guide()["keys"]["crouch"] == "ctrl"
    assert "dash" not in c.engine.keys


def test_ai_cannot_unlock_versus_by_itself(tmp_path):
    c = make_commands(tmp_path, "strongest_battlegrounds")
    c.start(autorun=False)
    c.learn_target("enemy", *key_box(c.sim))
    with pytest.raises(PermissionError):
        c.goal("fight", "enemy")
    with pytest.raises(ValueError):
        c.goal("fight", "enemy", {"private": True})


def test_click_hits_the_menu_point_and_then_camera_recenters(tmp_path):
    c = make_commands(tmp_path, "universal")
    c.start("fermo", autorun=False)
    c.click(64, 324)
    assert c.sim.clicks == [("m1", pytest.approx(0.1), pytest.approx(0.9))]
    assert not c.engine.hands.down
    with pytest.raises(ValueError, match="fuori dallo schermo"):
        c.click(5000, 10)
    before = c.sim.yaw
    c.look(30)
    for _ in range(60):
        c.engine.step()
    assert (c.sim.yaw - before) % 360 == pytest.approx(30, abs=3) and c.sim.is_focused
    c.close()


def test_boxes_refer_to_the_screenshot_even_if_the_camera_moved_since(tmp_path):
    c = make_commands(tmp_path, "doors")
    c.start("rooms", autorun=False)
    c.frame(grid=True)
    box = key_box(c.sim)
    c.sim.yaw += 70                          # mentre l'AI pensa il personaggio si gira
    c.engine.step()
    assert c.learn_target("door", *box)["check"].startswith("ok")
    c.close()


def test_phase_goal_starts_by_itself_once_its_target_is_taught(tmp_path):
    c = make_commands(tmp_path, "doors")
    c.start("hotel", autorun=False)
    c.engine.step()
    assert [ev["target"] for ev in c.engine.events if ev["event"] == "waiting_target"] == ["door"]
    assert c.engine.goals[-1].kind == "explore"
    c.learn_target("door", *key_box(c.sim))
    c.engine.step()
    assert c.engine.goals[0].kind == c.profile.phases["hotel"].goal["kind"]
    assert not [ev for ev in c.engine.events if ev["event"] == "goal_error"]
    c.close()


def test_learning_warns_about_a_wrong_box(tmp_path):
    c = make_commands(tmp_path, "doors")
    c.start("rooms", autorun=False)
    assert c.learn_target("door", *key_box(c.sim))["check"].startswith("ok")
    assert c.learn_target("cielo", 20, 40, 30, 30)["check"].startswith("DEBOLE")
    c.close()


def test_ink_game_reflexes_need_a_private_match(tmp_path):
    c = make_commands(tmp_path, "ink_game")
    c.start("rlgl", autorun=False)
    assert not any(r["allowed"] for r in c.rules())
    with pytest.raises(PermissionError):
        c.add_rule({"name": "mio", "when": {"tint": ["red", 0.2]}, "do": {"freeze": True}})
    c.engine.step()
    assert c.engine.goals[-1].kind == "still"      # senza riflesso non deve correre col rosso
    c.close()


def test_benchmark_statistics(tmp_path):
    assert wilson(0, 0) == (0.0, 1.0)
    low, high = wilson(8, 10)
    assert low == pytest.approx(0.490, abs=0.002) and high == pytest.approx(0.943, abs=0.002)
    bench = Bench(tmp_path / "r.jsonl")
    with pytest.raises(ValueError):
        bench.end("win")
    bench.start("doors", "hotel", "ai", 2, False)
    with pytest.raises(ValueError):
        bench.end("vinto")


def test_mcp_server_end_to_end(tmp_path):
    from rbxkit.mcp_server import build_mcp

    commands = make_commands(tmp_path, "ink_game")
    server = build_mcp(commands)

    async def session():
        tools = await server.list_tools()
        names = {t.name for t in getattr(tools, "tools", tools)}
        start = await server.call_tool("start", {"phase": "dalgona"})
        shot = await server.call_tool("screenshot", {"grid": True})
        wrong = await server.call_tool("goal", {"kind": "find", "target": "niente"})
        return names, repr(start), repr(shot)[:400], repr(wrong)

    names, start, shot, wrong = asyncio.run(session())
    commands.close()
    assert {"start", "screenshot", "learn_target", "goal", "add_rule", "phase", "bench_report"} <= names
    assert "ink_game" in start and "image" in shot.lower() and "learn_target" in wrong


def test_console_speaks_json(tmp_path):
    from rbxkit.app import run_console

    c = make_commands(tmp_path, "universal")
    replies = []
    run_console(c, ['{"cmd": "start", "args": {"phase": "fermo"}}', "", '{"cmd": "screenshot"}', "non json",
                    '{"cmd": "_engine"}', '{"cmd": "stop"}'], lambda text, flush: replies.append(json.loads(text)))
    c.close()
    assert [r["ok"] for r in replies] == [True, True, False, False, True]
    assert (tmp_path / "screenshot.jpg").stat().st_size > 1000


# ---------------------------------------------------------------- Windows (strutture, verificabili ovunque)


def test_windows_input_layout():
    pointer = ctypes.sizeof(ctypes.c_void_p)
    assert ctypes.sizeof(backend._INPUT) == (40 if pointer == 8 else 28)
    assert backend._INPUT.u.offset == (8 if pointer == 8 else 4)
    down, up = backend.make_key_input("w", True), backend.make_key_input("w", False)
    assert (down.type, down.u.ki.wScan, down.u.ki.dwFlags, up.u.ki.dwFlags) == (1, 0x11, 0x8, 0xA)
    assert backend.make_key_input("left", True).u.ki.dwFlags == 0x9
    assert backend.make_key_input("m2", True).u.mi.dwFlags == 0x8
    move = backend.make_mouse_input(-5, 7)
    assert (move.u.mi.dx, move.u.mi.dy, move.u.mi.dwFlags) == (-5, 7, 1)
    assert backend.make_mouse_input(wheel=-1).u.mi.mouseData == 0xFFFFFF88


def test_config_errors_are_readable(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"assist": 2,,}', "utf-8")
    with pytest.raises(SystemExit, match="riga 1"):
        load_config(path)
    path.write_text(json.dumps({"camera": {"mode": "locked"}}), "utf-8")
    cfg = load_config(path)
    assert cfg["camera"]["mode"] == "locked" and cfg["camera"]["fov_v"] == 70


def test_openvocab_worker_with_fake_model():
    from rbxkit.openvocab import OpenVocab

    class Values(list):
        def tolist(self):
            return list(self)

    class Model:
        def set_classes(self, names):
            self.names = names

        def predict(self, frame, conf, verbose):
            class Result:
                class boxes:
                    xyxy, conf, cls = Values([[10, 20, 50, 100]]), Values([0.9]), Values([0.0])
            return [Result]

    detector = OpenVocab(model=Model())
    vision = Vision(TargetStore("/nonexistent-folder"), openvocab=detector)
    found, frame, end = [], np.zeros((360, 640, 3), np.uint8), time.time() + 5
    while not found and time.time() < end:
        vision.update(frame, time.time())
        found = vision.find_all("porta rossa")
        time.sleep(0.02)
    detector.close()
    assert found and (found[0].w, found[0].h) == (40, 80)
