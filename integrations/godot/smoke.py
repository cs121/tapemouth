"""Verify exported WAV imports against a local Godot 4 console binary."""

import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from audio.generators.registry import GENERATORS
from models.preset import ExportSettings
from services.generation import Workstation


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("godot", type=Path)
    godot = parser.parse_args().godot.resolve(strict=True)
    with TemporaryDirectory(prefix="aetherforge-godot-") as directory:
        root = Path(directory)
        game = root / "game"
        game.mkdir()
        (game / "project.godot").write_text('config_version=5\n[application]\nconfig/name="AetherForge Smoke"\n')
        workstation = Workstation(root / "data")
        sound = GENERATORS["sword-swing"].create()
        audio_paths = []
        for channels in (1, 2):
            _, asset = workstation.export(sound, ExportSettings(godot=True, channels=channels), target=game)
            managed = Path(asset.file_path)
            audio_paths.append(f"res://{managed.parent.name}/{managed.name}")

        (game / "verify.gd").write_text(
            'extends SceneTree\n'
            'func _initialize() -> void:\n'
            f'\tvar paths := ["{audio_paths[0]}", "{audio_paths[1]}"]\n'
            '\tfor i in range(paths.size()):\n'
            '\t\tvar stream = load(paths[i])\n'
            '\t\tif not stream is AudioStreamWAV or stream.stereo != (i == 1) or stream.mix_rate != 48000:\n'
            '\t\t\tprinterr("Unexpected imported audio: ", paths[i])\n'
            '\t\t\tquit(1)\n'
            '\t\t\treturn\n'
            '\tprint("Verified mono and stereo AudioStreamWAV imports at 48 kHz")\n'
            '\tquit(0)\n',
            encoding="utf-8",
        )
        args = [str(godot), "--headless", "--path", str(game)]
        subprocess.run(args + ["--editor", "--import"], check=True, timeout=90)
        subprocess.run(args + ["--script", "res://verify.gd"], check=True, timeout=30)


if __name__ == "__main__":
    main()
