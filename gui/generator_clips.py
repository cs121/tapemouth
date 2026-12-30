"""Regions rendered by the Sound Designer or the slice sampler, and the modal effect chain editor."""

import numpy as np
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QLabel, QPushButton, QVBoxLayout

from audio.effects import apply_effects
from audio.generators.registry import GENERATORS
from audio.flex_time import source_audio, warp_peaks
from audio.samples.waveform_edit import apply_sample_edits
from gui.arrangement_timeline import clip_peaks
from gui.list_editor import ListEditor, edit_model
from models.arrangement import MAX_INSERTS, AudioClip
from models.preset import ExportSettings, with_vault_notes
from models.processing import Effect, RACK_MACROS, RackMixPoint


def button(label, callback):
    control = QPushButton(label)
    control.clicked.connect(callback)
    return control


class GeneratorClips:
    """Mixin for ArrangementView."""

    def open_generator_clip(self):
        clip = self.clip()
        if clip is None or clip.frozen:
            return
        if clip.sampler_kit is not None:
            self.window.open_slice_sampler(clip.sampler_kit, target=self.selection)
        elif clip.generator is not None:
            if self.playback is not None:
                self.edit_playing_generator(clip)
                return
            self.window.replace_sound(clip.generator.model_copy(deep=True))
            self.window.workspaces.setCurrentIndex(1)
            self.window.statusBar().showMessage("Edit the sound, then use Update from Sound Designer on the region.")

    def toggle_generator_freeze(self):
        clip = self.clip()
        if clip is not None and clip.generated:
            self.edit_clip(*self.selection, clip.model_copy(update={"frozen": not clip.frozen}))

    def edit_playing_generator(self, clip):
        sound = clip.generator
        row, index = self.selection
        generator = GENERATORS.get(sound.generator_type)
        if generator is not None and hasattr(generator, "parameters"):
            if sound.vault_parameters is not None:
                parameters = sound.vault_parameters
            else:
                try:
                    parameters = generator.parameters.model_validate(sound.recipe_parameters)
                except ValueError as exc:
                    self.window.fail(str(exc))
                    return

            def make_sound(edited):
                if edited == parameters:
                    return sound
                updated = generator.create(edited.model_dump())
                updated.name, updated.seed = sound.name, sound.seed
                if sound.vault_parameters is not None:
                    calls = next((layer for layer in sound.layers if layer.kind == "ambient_calls"), None)
                    if calls is not None:
                        updated.layers[-1].sample_id = calls.sample_id
                        updated.layers[-1].sample_pool = calls.sample_pool
                updated.effects = sound.effects
                return with_vault_notes(updated, sound.vault_notes) if sound.vault_notes else updated

            target, excluded = parameters, ()
        else:
            labels = ["Sound", *(f"{number}. {layer.name}" for number, layer in enumerate(sound.layers, 1))]
            label, ok = QInputDialog.getItem(self, clip.name, "Edit", labels, editable=False)
            if not ok:
                return
            layer_index = labels.index(label) - 1
            target = sound if layer_index == -1 else sound.layers[layer_index]
            excluded = (("layers", "generator_type", "vault_notes", "vault_parameters", "recipe_parameters")
                        if layer_index == -1 else ("kind",))

            def make_sound(edited):
                if layer_index == -1:
                    return edited
                updated = sound.model_copy(deep=True)
                updated.layers[layer_index] = edited
                return updated

        def audition(edited):
            self.preview_generator_draft(row, index, make_sound(edited))

        edited = edit_model(self, target, f"Generator Clip / {clip.name}", excluded, on_change=audition)
        if edited is not None and (updated := make_sound(edited)) != sound:
            self.render_generator_clip(clip, updated, row, index)
        else:
            self.update_playing_effects()

    def preview_generator_draft(self, row, index, sound):
        if self.playback is None:
            return
        model = self.model.model_copy(deep=True)
        settings = self.project_sound.settings
        workstation = self.window.workstation
        source_settings = ExportSettings(bit_depth=32)

        def prepare(cancelled):
            audio = workstation.engine.render(sound, source_settings, cancelled)
            self.project_sound.sync(model, settings, cancelled, {(row, index): (audio, source_settings.sample_rate)})

        self.live_render.request(prepare, lambda _: None)

    def update_generator_clip(self):
        clip = self.clip()
        if clip is None or clip.generator is None or clip.frozen:
            return
        try:
            sound, _ = self.window.current()
        except ValueError as exc:
            self.window.fail(str(exc))
            return
        self.render_generator_clip(clip, sound, *self.selection)

    def render_generator_clip(self, clip, sound, row, index):
        workstation = self.window.workstation

        def render():
            sample_id = workstation.render_sample(sound)
            return self.replace_generated_audio(clip, sample_id, sound.name, generator=sound)

        self.live_render.cancel()
        self.update_playing_effects()
        self.window.start("Updating generator clip…", render,
                          lambda result: self.edit_clip(row, index, *result, rerender=True))

    def replace_generated_audio(self, clip, sample_id, name, **source):
        samples = self.window.workstation.samples
        duration, peaks = samples.arrangement_overview(sample_id)
        updated = AudioClip.model_validate(clip.model_dump() | {
            "sample_id": sample_id, "name": name, "duration": duration, **source,
        })
        if updated.sample_edits:
            data, _ = samples.load_arrangement(sample_id)
            if any(max(edit.end, edit.profile_end or 0) > len(data) for edit in updated.sample_edits):
                raise ValueError("The new render is too short for this region's waveform edits.")
            peaks = clip_peaks(apply_sample_edits(data, updated.sample_edits))
        return updated, warp_peaks(peaks, updated.flex_time, duration)

    def add_designer_sound(self):
        try:
            sound, _ = self.window.current()
        except ValueError as exc:
            self.window.fail(str(exc))
            return
        beat = self.timeline.cursor
        def render():
            sample_id = self.window.workstation.render_sample(sound)
            clip, peaks = self.load_clip(sample_id, sound.name, beat)
            return [(clip.model_copy(update={"generator": sound}), peaks)]
        self.import_clips(render, self.selection[0], 1)

    def add_slice_pattern(self, wav, kit, target=None):
        beat = self.timeline.cursor
        samples = self.window.workstation.samples
        if target is not None:
            row, index = target
            clip = self.model.tracks[row].clips[index]

            def update():
                sample_id = samples.import_bytes(wav, kit.name)
                return self.replace_generated_audio(clip, sample_id, kit.name, sampler_kit=kit)

            self.window.start("Updating sampler clip…", update, lambda result: self.edit_clip(row, index, *result))
            return

        def load():
            sample_id = samples.import_bytes(wav, kit.name)
            clip, peaks = self.load_clip(sample_id, kit.name, beat)
            return [(clip.model_copy(update={"sampler_kit": kit}), peaks)]

        self.import_clips(load, self.selection[0], 1)

    def edit_effects(self, row=None):
        row = self.selection[0] if row is None else row
        track = self.model.tracks[row] if 0 <= row < len(self.model.tracks) else None
        if track is None:
            return
        source = self.clip() if row == self.selection[0] else None
        source = source or (track.clips[0] if track.clips else None)
        preview = lambda effects: self.update_playing_effects((row, None, effects))
        effects = self.edit_effect_chain(f"Track effects / {track.name}", track.effects, source,
                                         automation=True, preview=preview)
        if effects is not None and effects != track.effects:
            self.change(lambda: setattr(track, "effects", effects), rerender=True)

    def edit_clip_effects(self):
        clip = self.clip()
        row, index = self.selection
        preview = lambda effects: self.update_playing_effects((row, index, effects))
        if clip is not None and (effects := self.edit_effect_chain(f"Region effects / {clip.name}",
                                                                   clip.effects, clip, preview=preview)) is not None:
            self.edit_clip(*self.selection, clip.model_copy(update={"effects": effects}), rerender=True)

    def edit_effect_chain(self, title, effects, source, automation=False, preview=None):
        live = self.playback is not None and preview is not None
        if not live:
            self.window.stop()
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.setMinimumWidth(350)
        layout = QVBoxLayout(dialog)
        editor = ListEditor(effects, Effect, 0, MAX_INSERTS if automation else 8)
        if live:
            editor.preview_changed.connect(preview)
        layout.addWidget(editor)
        status = QLabel()
        status.setWordWrap(True)
        if automation:
            layout.addWidget(button("Automate Selected Rack…",
                                    lambda: self.edit_rack_automation(dialog, editor, status)))
        if source is not None:
            def compare(wet):
                if live:
                    preview(editor.items if wet else [])
                    return
                try:
                    samples = self.window.workstation.samples
                    data, rate = source_audio(samples, source)
                    first = round(source.source_start * rate)
                    dry = data[first:min(round(source.end * rate), first + 4 * rate)]
                    compared = apply_effects(dry, editor.items, rate, np.random.default_rng(0), samples=samples)
                    level = np.linalg.norm(compared)
                    if level > 1e-5:
                        compared = compared * min(8, np.linalg.norm(dry) / level)
                    self.window.play_audio(compared if wet else dry, rate)
                except Exception as exc:
                    status.setText(str(exc))

            audition = QHBoxLayout()
            audition.addWidget(button("A · Dry", lambda: compare(False)))
            audition.addWidget(button("B · Effects", lambda: compare(True)))
            layout.addLayout(audition)
        layout.addWidget(status)
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        actions.accepted.connect(dialog.accept)
        actions.rejected.connect(dialog.reject)
        layout.addWidget(actions)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if live:
            self.update_playing_effects()
        else:
            self.window.stop()
        dialog.deleteLater()
        return editor.items if accepted else None

    @staticmethod
    def edit_rack_automation(dialog, editor, status):
        index = editor.listing.currentRow()
        if index < 0 or editor.items[index].kind not in RACK_MACROS:
            status.setText("Select an effect rack to automate.")
            return
        effect = editor.items[index]
        labels = ("Dry / Wet", *RACK_MACROS[effect.kind])
        label, selected = QInputDialog.getItem(dialog, "Rack Automation", "Parameter", labels, editable=False)
        if not selected:
            return
        key = ("mix", "amount", "tone", "motion")[labels.index(label)]
        current = effect.automation if key == "mix" else effect.macro_automation.get(key, ())
        text, ok = QInputDialog.getMultiLineText(
            dialog, f"Automate {label}", "One point per line: arrangement beat (starting at 1), value (0–100%).",
            "\n".join(f"{point.beat + 1:g}, {point.mix * 100:g}" for point in current))
        if ok:
            try:
                points = []
                for line in text.splitlines():
                    if line.strip():
                        beat, amount = map(float, line.split(","))
                        points.append(RackMixPoint(beat=beat - 1, mix=amount / 100))
                update = {"automation": points} if key == "mix" else {
                    "macro_automation": effect.macro_automation | {key: points},
                }
                editor.items[index] = Effect.model_validate(effect.model_dump() | update)
            except ValueError as exc:
                status.setText(str(exc))
            else:
                status.setText(f"{label} · {len(points)} automation points")
                editor.publish()
