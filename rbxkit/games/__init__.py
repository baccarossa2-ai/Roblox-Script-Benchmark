"""Registro dei giochi."""

from . import (bloody_playground, death_penalty, doors, elevator_experiment, hyper_ragdoll, ink_game,
               rainbow_friends, strongest_battlegrounds, universal)

GAMES = {m.PROFILE.id: m.PROFILE for m in (
    universal, strongest_battlegrounds, hyper_ragdoll, rainbow_friends, doors, ink_game,
    bloody_playground, death_penalty, elevator_experiment)}


def get(name: str):
    key = str(name).strip().lower().replace(" ", "_").replace("-", "_")
    if key not in GAMES:
        raise ValueError(f"gioco {name!r} sconosciuto; disponibili: {', '.join(GAMES)}")
    return GAMES[key]
