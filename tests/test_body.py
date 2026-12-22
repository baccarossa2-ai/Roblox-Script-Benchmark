"""Camera, movimento, obiettivi e riflessi nel simulatore."""

import copy
import math

import pytest

from helpers import BLUE, GOLD, GREEN, ORANGE, PURPLE, RED, events, make, run, teach
from rbxkit.commands import Commands
from rbxkit.config import DEFAULTS
from rbxkit.games import get
from rbxkit.sim import SimBackend, Thing


@pytest.mark.parametrize("bearing", [20, 90, 149, 180, -120])
@pytest.mark.parametrize("latency", [0.03, 0.12])
def test_find_centres_target_fast_and_does_not_oscillate(tmp_path, bearing, latency):
    a = math.radians(bearing)
    key = Thing("key", 40 * math.sin(a), 40 * math.cos(a), GOLD)
    b, e = make(tmp_path, [key], latency=latency)
    teach(e, "key", key)
    e.set_goal({"kind": "find", "target": "key"})
    start = b.t
    assert run(e, 5, lambda: e.goals and e.goals[-1].kind == "track" and abs(b.bearing(key)) < 2)
    assert b.t - start < 2.0
    run(e, 0.5)
    worst = 0
    for _ in range(60):
        e.step()
        worst = max(worst, abs(b.bearing(key)))
    assert worst < 1.5


def test_track_follows_moving_target(tmp_path):
    ball = Thing("ball", -20, 30, RED, 4, 4, vx=14)
    b, e = make(tmp_path, [ball])
    teach(e, "ball", ball)
    e.set_goal({"kind": "track", "target": "ball"})
    run(e, 0.8)
    worst = 0
    for _ in range(90):
        e.step()
        worst = max(worst, abs(b.bearing(ball)))
    assert worst < 6


@pytest.mark.parametrize("dpc,latency", [(0.12, 0.03), (0.4, 0.05), (0.9, 0.1)])
def test_calibration_measures_real_sensitivity(tmp_path, dpc, latency):
    b, e = make(tmp_path, dpc=dpc, latency=latency)
    e.camera.deg_per_count, e.camera.latency = 0.3, 0.02
    result = e.camera.calibrate(b.grab, e.hands)
    assert result["deg_per_count"] == pytest.approx(dpc, rel=0.08)
    assert result["latency"] == pytest.approx(latency, abs=0.035)
    b.sleep(0.3)
    assert b.pitch == pytest.approx(-10, abs=6)
    assert not e.hands.down


def test_calibration_fails_clearly_when_camera_does_not_turn(tmp_path):
    b, e = make(tmp_path, dpc=0.0)
    e.camera.deg_per_count = 0.3
    with pytest.raises(RuntimeError, match="calibrazione fallita"):
        e.camera.calibrate(b.grab, e.hands)
    assert not e.hands.down


def test_explore_never_stands_still(tmp_path):
    pillars = [Thing("p", x, z, (90, 90, 90), 8, 14, solid=True) for x in (-30, 0, 30) for z in (20, -25, 50)]
    b, e = make(tmp_path, pillars, half=60)
    e.set_goal({"kind": "explore"})
    longest = still = 0.0
    x, z = b.x, b.z
    cells = set()
    for _ in range(60 * 40):
        t = b.t
        e.step()
        moved = math.hypot(b.x - x, b.z - z)
        still = still + (b.t - t) if moved < 0.01 else 0.0
        longest, x, z = max(longest, still), b.x, b.z
        cells.add((int(b.x // 20), int(b.z // 20)))
    assert longest < 2.5                 # si libera sempre dai muri
    assert b.moved > 40 * 10
    assert len(cells) >= 8               # non gira in tondo


def test_collects_everything(tmp_path):
    spots = [(20, 20), (-30, 10), (5, -35), (40, -20), (-25, -40), (10, 45)]
    coins = [Thing("coin", x, z, GOLD, 2.5, 2.5, 1.5, collectible=True) for x, z in spots]
    b, e = make(tmp_path, coins)
    teach(e, "coin", coins[0])
    e.set_goal({"kind": "collect", "target": "coin", "count": 6, "stop_size": 0.5})
    assert run(e, 75, lambda: b.collected >= 6)


def test_goto_goes_around_obstacle_and_interacts(tmp_path):
    door = Thing("door", 0, 45, BLUE, 5, 8)
    wall = Thing("wall", 0, 22, (90, 90, 90), 7, 3, solid=True)
    b, e = make(tmp_path, [door, wall])
    teach(e, "door", door)
    e.set_goal({"kind": "goto", "target": "door", "interact": "e", "stop_size": 0.5})
    assert run(e, 25, lambda: events(e, "arrived"))
    assert b.distance(door) < 14
    assert "e" in [k for _, k in b.presses]


def test_goto_gives_up_at_the_deadline(tmp_path):
    closet = Thing("closet", 0, 20, BLUE, alive=False)
    b, e = make(tmp_path, [closet])
    teach(e, "closet", closet)
    e.set_goal({"kind": "goto", "target": "closet", "timeout": 6})
    run(e, 8)
    assert [ev["result"] for ev in events(e, "goal_done")][-1] == "timeout"
    assert e.goals[-1].kind == "explore"


def test_flee_runs_away(tmp_path):
    monster = Thing("monster", 0, 15, RED, 5, 8)
    b, e = make(tmp_path, [monster])
    teach(e, "monster", monster, distance=20)
    e.set_goal({"kind": "flee", "target": "monster", "seconds": 3})
    run(e, 3)
    assert b.distance(monster) > 50


# ------------------------------------------------------------------ riflessi dei giochi


def red_light_hud(frame, sim):
    red = (sim.t % 5) > 2.8
    sim.is_red = red
    frame[10:50, 295:345] = (0, 0, 230) if red else (0, 210, 0)


def test_red_light_green_light_never_moves_on_red(tmp_path):
    b, e = make(tmp_path, game="ink_game", private=True, latency=0.05, half=2000)
    b.hud = red_light_hud
    learned = set()
    while len(learned) < 2:
        frame = b.grab()
        label = "red" if b.is_red else "green"
        if label not in learned:
            e.vision.store.learn_state("light", label, frame, (290, 5, 60, 50))
            learned.add(label)
    e.set_phase("rlgl")
    e.b.keys.clear()
    violations = 0
    red_since = None
    for _ in range(60 * 30):
        x, z, yaw = b.x, b.z, b.yaw
        e.step()
        red_since = (red_since if red_since is not None else b.t) if b.is_red else None
        # 200 ms di tolleranza: ritardo dell'input piu' due fotogrammi, molto sotto il tempo umano
        if red_since is not None and b.t - red_since > 0.2:
            violations += (x, z, yaw) != (b.x, b.z, b.yaw)
    assert violations == 0
    assert b.moved > 200                 # e nel verde corre davvero


def test_doors_hides_when_lights_flicker(tmp_path):
    closet = Thing("hiding_spot", 18, -6, (40, 90, 160), 6, 9)
    b, e = make(tmp_path, [closet], game="doors")
    teach(e, "hiding_spot", closet)
    e.set_goal({"kind": "explore"})
    run(e, 1.5)
    assert not events(e, "rule")         # camminare e girarsi non e' uno sfarfallio
    b.on_step.append(lambda s, dt: setattr(s, "brightness", 0.45 if int(s.t * 9) % 2 else 1.0))
    start = b.t
    assert run(e, 6, lambda: any(k == "e" for _, k in b.presses))
    assert b.t - start < 5
    assert b.distance(closet) < 16
    hidden = b.t
    b.on_step.clear()                    # Rush e' passato: le luci tornano normali
    b.brightness = 1.0
    b.presses.clear()
    run(e, 0.3)
    x, z = b.x, b.z
    run(e, 8)
    assert (x, z) == (b.x, b.z)          # un passo farebbe uscire dall'armadio
    assert not {k for _, k in b.presses} & set("wasd")
    run(e, 3.5)
    assert (x, z) != (b.x, b.z) and b.t - hidden < 12.5   # e se ne va prima che Hide lo cacci


def test_doors_looks_away_from_eyes(tmp_path):
    eyes = Thing("eyes", 0, 30, PURPLE, 7, 7, 2)
    b, e = make(tmp_path, [eyes], game="doors")
    teach(e, "eyes", eyes, distance=20)
    e.set_goal({"kind": "walk", "keys": "w"})
    run(e, 0.6)
    assert b.pitch < -50
    assert "w" in b.keys


def test_doors_turns_to_screech(tmp_path):
    screech = Thing("screech", 9, 14, (25, 25, 25), 4, 4, 3)
    b, e = make(tmp_path, [screech], game="doors")
    teach(e, "screech", screech)
    e.set_goal({"kind": "walk", "keys": "w"})
    run(e, 0.5)
    assert abs(b.bearing(screech)) < 4


def test_a90_freezes_everything(tmp_path):
    b, e = make(tmp_path, game="doors")

    def face(frame, sim):
        if sim.t > 102:
            frame[100:260, 240:400] = (235, 235, 235)
            frame[140:170, 270:300] = frame[140:170, 340:370] = (0, 0, 0)
            frame[200:225, 280:360] = (0, 0, 200)

    b.hud = face
    b.t = 103
    e.vision.store.learn_target("a90", b.grab(), (240, 100, 160, 160), "hud")
    b.t = 100
    e.set_phase("rooms")
    run(e, 1.7)
    assert b.keys                         # prima si muoveva
    run(e, 0.6)
    x, z, yaw, pitch = b.x, b.z, b.yaw, b.pitch
    run(e, 1.0)
    assert (x, z, yaw, pitch) == (b.x, b.z, b.yaw, b.pitch)
    assert not b.keys


def test_rainbow_box_goes_on_and_off_once(tmp_path):
    blue = Thing("blue", 0, 60, BLUE, 5, 9, vz=-14)
    b, e = make(tmp_path, [blue], game="rainbow_friends")
    teach(e, "blue", blue, distance=20)
    e.set_goal({"kind": "still"})
    run(e, 2.5)
    assert [k for _, k in b.presses].count("b") == 1
    x, z = b.x, b.z
    run(e, 2.0)
    assert (x, z) == (b.x, b.z)           # dentro la scatola resta fermo
    blue.alive = False
    run(e, 4)
    assert [k for _, k in b.presses].count("b") == 2


def test_rainbow_flees_orange(tmp_path):
    orange = Thing("orange", 0, 60, ORANGE, 5, 9, vz=-18)
    b, e = make(tmp_path, [orange], game="rainbow_friends", run_key="shift")
    teach(e, "orange", orange, distance=20)
    e.set_phase("cap1_notte3")
    e.set_goal({"kind": "still"})
    closest = [99.0]
    b.on_step.append(lambda s, dt: closest.append(min(closest[-1], s.distance(orange))))
    run(e, 6)
    assert closest[-1] > 6


def test_tug_of_war_presses_only_inside_zone(tmp_path):
    b, e = make(tmp_path, game="ink_game", private=True)

    def ring(frame, sim):
        phase = (sim.t * 0.8) % 1.0
        sim.inside = 0.44 < phase < 0.56
        frame[300:330, 120:520] = (60, 60, 60)
        frame[300:330, 290:350] = (40, 170, 40)
        x = int(120 + phase * 400)
        frame[296:334, max(120, x - 4):x + 4] = (255, 255, 255)

    b.hud = ring
    while True:
        frame = b.grab()
        if 0.49 < (b.t - b.frame_time) * 0.8 % 1.0 < 0.51:
            e.vision.store.learn_state("tug", "ok", frame, (290, 296, 60, 38))
            break
    while True:
        frame = b.grab()
        if (b.t * 0.8) % 1.0 < 0.2:
            e.vision.store.learn_state("tug", "no", frame, (290, 296, 60, 38))
            break
    e.set_phase("tiro_fune")
    hits = []
    e.add_rule({"name": "tempo", "priority": 95, "cooldown": 0.5, "versus": True,
                "when": {"state": ["tug", "ok"]}, "do": {"tap": ["space"]}})
    b.on_step.append(lambda s, dt: hits.append(getattr(s, "inside", False))
                     if s.t - s.jump_t < dt * 0.5 else None)
    run(e, 12)
    assert len(hits) >= 7
    assert sum(hits) / len(hits) > 0.8


def test_cursor_never_leaves_the_game_during_calibration_and_turns(tmp_path):
    """Regressione: muovere il mouse prima che il gioco blocchi il cursore lo portava fuori dalla finestra."""
    b, e = make(tmp_path, latency=0.03)
    e.set_goal({"kind": "still"})
    e.camera.calibrate(b.grab, e.hands)
    assert b.pitch == pytest.approx(-10, abs=3)
    before = b.yaw
    e.turn(50)
    run(e, 1.2)
    assert (b.yaw - before) % 360 == pytest.approx(50, abs=3)
    assert b.is_focused and b.at == pytest.approx([0.5, 0.5], abs=0.05)


def test_mouse_buttons_bring_a_stray_cursor_back_to_the_game(tmp_path):
    b, e = make(tmp_path)
    b.at = [1.4, -0.2]
    e.hands.tap("m1")
    assert b.is_focused and b.clicks == [("m1", 0.5, 0.5)]


def test_collect_delivers_every_few_items(tmp_path):
    blocks = [Thing("block", x, z, GOLD, 3, 3, collectible=True) for x, z in ((0, 20), (8, 34), (-6, 46), (6, 60))]
    drop = Thing("drop", 30, 10, BLUE, 6, 6)
    b, e = make(tmp_path, [*blocks, drop], game="rainbow_friends")
    teach(e, "block", blocks[0])
    teach(e, "drop", drop)
    e.set_goal({"kind": "collect", "target": "block", "count": 4, "deliver": "drop", "every": 2})
    delivered = []                       # quanti ne aveva raccolti a ogni consegna

    def all_delivered():
        trips = sum(ev["target"] == "drop" for ev in events(e, "arrived"))
        if trips > len(delivered):
            delivered.append(b.collected)
        return delivered and delivered[-1] == 4

    assert run(e, 60, all_delivered) and len(delivered) >= 2


@pytest.mark.parametrize("game, phase, really", [("strongest_battlegrounds", "", "rmb"),
                                                 ("universal", "fermo", "locked")])
def test_calibration_finds_the_camera_mode_that_works(tmp_path, game, phase, really):
    """Shift Lock dimenticato spento, oppure gioco in prima persona: la camera deve girare lo stesso."""
    sim = SimBackend(mode=really)
    c = Commands(get(game), copy.deepcopy(DEFAULTS), tmp_path, lambda: sim)
    c.start(phase, autorun=False)
    result = c.calibrate()
    assert result["deg_per_count"] == pytest.approx(0.4, rel=0.08)
    if really == "rmb":
        assert result["mode"] == "rmb" and "Shift Lock" in result["note"]
        c.start(phase, autorun=False)
        assert c.engine.camera.mode == "rmb"    # se lo ricorda alla partita dopo
    c.engine.set_goal({"kind": "still"})
    before = sim.yaw
    c.look(40)
    run(c.engine, 1)
    assert (sim.yaw - before) % 360 == pytest.approx(40, abs=4)
    c.close()
