from pydantic import Field

from models.base import Model


MAX_VAULT_SECONDS = 300
MIN_VAULT_BPM = 40


class VaultNote(Model):
    note: int = Field(ge=0, le=127)
    start: float = Field(0, ge=0, lt=MAX_VAULT_SECONDS,
                         description="Start from the beginning of the performance, in seconds")
    duration: float = Field(gt=0, le=MAX_VAULT_SECONDS, description="Time the note is held, in seconds")
    velocity: int = Field(96, ge=1, le=127)


class VaultParameters(Model):
    duration: float = Field(16, ge=2, le=MAX_VAULT_SECONDS, description="Seconds")
    note: int = Field(38, ge=36, le=72, description="MIDI note number, from C2 to C5")
    movement: float = Field(0.48, ge=0, le=1, description="Depth of detune, filter motion and slow stereo movement")
    overtone: float = Field(0.45, ge=0, le=1, description="Amount of the diffuse upper voice")
    texture: float = Field(0.62, ge=0, le=1, description="Density and movement of the granular bed")
    activity: float = Field(0.40, ge=0, le=1, description="Rate of independently triggered background calls")
    distance: float = Field(0.50, ge=0, le=1, description="Distance and damping of background calls")
    call_length: float = Field(2, ge=0.1, le=5, description="Maximum call duration in seconds")
    call_detune: float = Field(2.4, ge=0, le=12, description="Random event transposition in semitones")
    granular_calls: bool = Field(False, description="Disperse each call into grains")
    grain_size: float = Field(0.115, ge=0.005, le=0.3, description="Duration of a call grain in seconds")
    grain_density: float = Field(28, ge=1, le=160, description="Call grains per second")
    grain_spray: float = Field(0.33, ge=0, le=1, description="Position variation across the source recording")
    space: float = Field(0.55, ge=0, le=1, description="Depth and mix of reflections on the tonal layers")
    bpm: float = Field(72, ge=MIN_VAULT_BPM, le=240, description="Tempo of the dotted-eighth echo")
    attack: float = Field(0.38, ge=0.005, le=5, description="Key attack in seconds")
    hold: float = Field(0.22, ge=0, le=2, description="Time at peak sustain before decay")
    decay: float = Field(1.55, ge=0.01, le=5, description="Decay to sustain in seconds")
    sustain: float = Field(0.78, ge=0, le=1)
    release: float = Field(1.6, ge=0.02, le=5, description="Time after releasing a key")
    call_probability: float = Field(0.65, ge=0, le=1, description="Probability of a call at a gate check while keys are held")
    call_min_gap: float = Field(0.65, ge=0.08, le=5, description="Minimum seconds between call checks")
    shimmer: float = Field(0, ge=0, le=1, description="Wet level of the octave feedback return")
    call_lfo_rate: float = Field(0.23, ge=0.02, le=5, description="Independent call modulation in Hz")
    call_filter_lfo: float = Field(0, ge=0, le=3, description="Call cutoff movement in octaves")
    call_grain_lfo: float = Field(0, ge=0, le=1, description="Call grain source position movement")
    call_pan_lfo: float = Field(0, ge=0, le=1, description="Call panorama movement")
