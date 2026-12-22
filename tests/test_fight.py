"""Duello contro un avversario simulato, e blocco del combattimento nelle partite pubbliche."""

import random

import pytest

from helpers import RED, events, make, run, teach
from rbxkit.goals import make_goal
from rbxkit.sim import Thing


class Brawler:
    """Avversario che insegue, colpisce ogni 0,6-1,1 s e a volte si sposta di lato."""

    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.body = Thing("enemy", 0, 40, RED, 4, 6)
        self.hp = self.mine = 1.0
        self.next_hit, self.next_side, self.side = 0.0, 0.0, 0
        self.seen = 0

    def hud(self, frame, sim):
        frame[335:350, 200:440] = (40, 40, 40)
        frame[335:350, 200:200 + int(240 * max(0, self.mine))] = (60, 220, 60)

    def step(self, sim, dt):
        import math

        d = sim.distance(self.body)
        if sim.t > self.next_side:
            self.next_side, self.side = sim.t + self.rng.uniform(0.5, 1.2), self.rng.choice((-1, 0, 1))
        ux, uz = (sim.x - self.body.x) / max(d, 0.1), (sim.z - self.body.z) / max(d, 0.1)
        speed = 13 if d > 5 else 0
        self.body.vx = ux * speed - uz * 8 * self.side
        self.body.vz = uz * speed + ux * 8 * self.side
        for t, key in sim.presses[self.seen:]:
            if key == "m1" and d < 9 and abs(sim.bearing(self.body)) < 35:
                self.hp -= 0.03
        self.seen = len(sim.presses)
        if d < 7 and sim.t > self.next_hit:
            self.next_hit = sim.t + self.rng.uniform(0.6, 1.1)
            self.mine -= 0.0 if "f" in sim.keys else 0.05


@pytest.mark.parametrize("seed", range(5))
def test_wins_duel_in_private_match(tmp_path, seed):
    foe = Brawler(seed)
    b, e = make(tmp_path, [foe.body], game="strongest_battlegrounds", private=True)
    teach(e, "enemy", foe.body, distance=9)
    b.hud = foe.hud
    e.vision.store.learn_bar("health", b._render(), (200, 335, 240, 15))
    b.on_step.append(foe.step)
    b.keys.add("shift")
    b.run_key = "w"                       # qui si corre col doppio W, non con Shift
    e.set_phase("duello")
    run(e, 45, lambda: foe.hp <= 0 or foe.mine <= 0)
    assert foe.hp <= 0 < foe.mine


def test_fight_is_refused_in_public_matches(tmp_path):
    foe = Thing("enemy", 0, 20, RED)
    b, e = make(tmp_path, [foe], game="strongest_battlegrounds")
    teach(e, "enemy", foe)
    with pytest.raises(PermissionError, match="server_privato"):
        e.set_goal({"kind": "fight", "target": "enemy"})
    with pytest.raises(PermissionError):
        e.add_rule({"name": "x", "when": {"every": 1}, "do": {"goal": {"kind": "fight", "target": "enemy"}}})
    e.set_phase("duello")
    run(e, 3)
    assert all(g.kind != "fight" for g in e.goals)
    assert not [k for _, k in b.presses if k == "m1"]


def test_versus_reflexes_sleep_in_public_matches(tmp_path):
    for private in (False, True):
        b, e = make(tmp_path / str(private), game="death_penalty", private=private)
        green = [False]

        def light(frame, sim):
            frame[20:60, 300:340] = (0, 220, 0) if green[0] else (0, 0, 220)

        b.hud = light
        e.vision.store.learn_state("duel_light", "wait", b._render(), (300, 20, 40, 40))
        green[0] = True
        e.vision.store.learn_state("duel_light", "green", b._render(), (300, 20, 40, 40))
        green[0] = False
        e.set_phase("duel")
        run(e, 1)
        assert not b.presses              # mai prima del verde
        green[0] = True
        start = b.t
        run(e, 0.5)
        shots = [t for t, k in b.presses if k == "m1"]
        assert bool(shots) is private
        if private:
            assert shots[0] - start < 0.05


def test_make_goal_rejects_garbage():
    for bad in ({"kind": "volare"}, {"kind": "find"}, {"kind": "goto", "target": "x", "boh": 1}, {}):
        with pytest.raises(ValueError):
            make_goal(bad)


def test_unlearned_target_explains_what_to_do(tmp_path):
    _, e = make(tmp_path)
    with pytest.raises(ValueError, match="learn_target"):
        e.set_goal({"kind": "find", "target": "tesoro"})
    assert not events(e, "goal_error")
