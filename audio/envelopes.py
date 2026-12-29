import numpy as np


def adsr(envelope, length, rate):
    t = np.arange(length) / rate
    attack = np.clip(t / envelope.attack, 0, 1) if envelope.attack else 1
    if envelope.decay:
        decay = np.clip((t - envelope.attack) / envelope.decay, 0, 1)
    else:
        decay = t >= envelope.attack
    release = np.clip(t[::-1] / envelope.release, 0, 1) if envelope.release else 1
    return np.broadcast_to(attack * (1 - decay * (1 - envelope.sustain)) * release, (length,))
