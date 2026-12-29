from models.processing import Effect


def rack_chain(rack):
    amount, tone, motion = rack.amount, rack.tone, rack.motion
    if rack.kind == "impact_rack":
        return [
            Effect(kind="saturation", amount=amount * 0.65, mix=0.45, oversample=2),
            Effect(kind="eq", frequency=1800 + 4200 * tone, amount=0.35 + 0.5 * tone, mix=1),
            Effect(kind="reverb", time=0.025 + 0.11 * motion, amount=0.7, mix=0.08 + 0.24 * motion),
        ]
    if rack.kind == "spectral_rack":
        return [
            Effect(kind="highpass", frequency=75 + 480 * tone, mix=1),
            Effect(kind="chorus", amount=0.18 + 0.7 * motion, rate=0.15 + 2 * motion, mix=0.36),
            Effect(kind="shimmer", amount=0.2 + 0.65 * amount, mix=0.12 + 0.62 * amount),
            Effect(kind="stereo_width", amount=0.58 + 0.35 * tone, mix=0.8),
        ]
    return [
        Effect(kind="saturation", amount=0.2 + 0.55 * amount, mix=0.5),
        Effect(kind="flanger", amount=0.12 + 0.75 * motion, rate=0.1 + 1.8 * motion, mix=0.32),
        Effect(kind="bitcrusher", amount=0.08 + 0.65 * amount, mix=0.25 + 0.4 * amount),
        Effect(kind="filtered_delay", time=0.07 + 0.26 * motion, amount=0.52, mix=0.34,
               frequency=1300 + 6800 * tone),
    ]
