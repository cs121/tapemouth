import numpy as np

from models.preset import SoundSpecification


def vary(sound, seed, amount):
    rng = np.random.default_rng(seed)
    payload = sound.model_dump()
    payload["seed"] = seed
    if not amount:
        return SoundSpecification.model_validate(payload)

    config = sound.randomization
    if not config.rules:
        for index, layer in enumerate(payload["layers"]):
            if not locked(f"layers.{index}.pitch", config.locks):
                layer["pitch"] = float(np.clip(layer["pitch"] + rng.uniform(-4, 4) * amount, -24, 24))
    for rule in config.rules:
        if locked(rule.path, config.locks):
            continue
        keys = rule.path.split(".")
        destination = payload
        for key in keys[:-1]:
            destination = destination[int(key)] if isinstance(destination, list) else destination[key]
        key = keys[-1]
        current = destination[key]
        low, high = rule.minimum, rule.maximum
        modes = {"low": low, "center": (low + high) / 2, "high": high}
        if low == high:
            target = low
        elif rule.weight in modes:
            target = rng.triangular(low, modes[rule.weight], high)
        else:
            target = rng.uniform(low, high)
        value = float(np.clip(current + (target - current) * amount, low, high))
        destination[key] = round(value) if type(current) is int else value
    for index, layer in enumerate(payload["layers"]):
        for name, rhythm in layer.get("rhythms", {}).items():
            path = f"layers.{index}.rhythms.{name}"
            if locked(f"{path}.hits", config.locks):
                rhythm["steps"] = max(rhythm["steps"], rhythm["hits"])
            if locked(f"{path}.rotation", config.locks):
                rhythm["steps"] = max(rhythm["steps"], rhythm["rotation"] + 1)
            rhythm["hits"] = min(rhythm["hits"], rhythm["steps"])
            rhythm["rotation"] %= rhythm["steps"]
    return SoundSpecification.model_validate(payload)


def locked(path, locks):
    return any(path == lock or path.startswith(lock + ".") for lock in locks)
