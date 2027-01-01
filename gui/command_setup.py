"""All commands with their Logic Pro keys (Ctrl for Command, Alt for Option) and the menus built from them."""

from functools import partial

from audio.generators.registry import GENERATORS
from audio.sound_instruments import INSTRUMENTS
from gui.audio_settings import configure_audio
from gui.commands import CommandTable
from gui.drum_designer import import_sfz
from gui.icons import icon
from gui.plugin_manager import PluginManager

# Commands that stay available while a take is recorded or a render is running.
TRANSPORT = {"play", "stop", "record"}


def build_commands(window):
    table = CommandTable(window, window.workstation.root / "key-commands.json")
    view = window.arrangement

    def editor(name, fallback=None):
        """Editing keys go to the piano roll while it has the focus, otherwise to the tracks area."""
        def run():
            target = view.piano if view.piano.canvas.hasFocus() and view.piano.canvas.isVisible() else None
            if target is not None:
                getattr(target, name)()
            elif fallback is not None:
                fallback()
        return run

    def tracks(name, label, callback, keys="", group="Regions"):
        table.add(name, group, label, callback, keys, "tracks")

    def designer(name, label, callback, keys=""):
        table.add(name, "Sound Designer", label, callback, keys, "designer")

    def common(name, label, callback, keys="", group="Project"):
        table.add(name, group, label, callback, keys)

    common("new", "New Project", window.new_sound, "Ctrl+N")
    common("open", "Open Project…", window.open_project, "Ctrl+O")
    common("save", "Save", window.save_project, "Ctrl+S")
    common("save_as", "Save As…", window.save_project_as, "Ctrl+Shift+S")
    common("pack", "Export Project with Audio…", window.export_pack)
    common("close", "Close Window", window.close, "Ctrl+W")
    tracks("import", "Import Audio or MIDI…", view.choose_files, "Ctrl+Shift+I", "Project")
    tracks("bounce", "Bounce Project…", view.bounce, "Ctrl+B", "Project")
    tracks("export_midi", "Export MIDI File…", view.export_midi, "", "Project")
    common("export", "Quick Export…", window.export_workspace, "Ctrl+E")
    tracks("export_settings", "Quick Export Settings…", view.edit_export_settings, "", "Project")
    common("undo", "Undo", window.undo, "Ctrl+Z", "Edit")
    common("redo", "Redo", window.redo, "Ctrl+Shift+Z | Ctrl+Y", "Edit")
    common("audio_settings", "Audio…", partial(configure_audio, window), "", "Settings")
    tracks("midi_controllers", "MIDI Controllers…", view.show_controllers, "Ctrl+L", "Settings")
    common("plugin_manager", "Plug-in Manager…", lambda: PluginManager(view).exec(), "", "Settings")
    common("sound_library", "Sound Library…", lambda: view.library.open_manager(), "", "Settings")
    common("find_command", "Find Command…", window.find_command, "Ctrl+Shift+P", "Help")
    common("manual", "Manual", window.open_manual, "", "Help")
    common("help_here", "Help for the Area under the Mouse", window.help_here, "F1", "Help")
    common("tour", "Take the Tour", window.start_tour, "", "Help")
    common("key_commands", "Key Commands…", window.edit_key_commands, "Alt+K", "Edit")

    common("play", "Play / Stop", window.toggle_play, "Space", "Transport")
    tracks("stop", "Stop / Go to Beginning", view.stop_or_rewind, "0", "Transport")
    tracks("rewind", "Go to Beginning", view.rewind, "Return", "Transport")
    tracks("bar_back", "Rewind One Bar", partial(view.step_bar, -1), ",", "Transport")
    tracks("bar_forward", "Forward One Bar", partial(view.step_bar, 1), ".", "Transport")
    tracks("record", "Record", view.record, "R", "Transport")
    tracks("capture", "Capture as Recording", view.capture_recording, "Shift+R", "Transport")
    tracks("step_input", "Step Input On/Off", view.toggle_step_input, "Ctrl+Alt+K", "Transport")
    tracks("step_rest", "Step Input Rest", view.step_rest, "Ctrl+Alt+Right", "Transport")
    tracks("note_repeat", "Note Repeat On/Off", view.toggle_note_repeat, "Shift+N", "Transport")
    tracks("go_to_position", "Go to Position…", view.ask_position, "/", "Transport")
    tracks("tap_tempo", "Tap Tempo", view.tap_tempo, "Shift+T", "Transport")
    tracks("cycle", "Cycle On/Off", view.toggle_cycle, "C", "Transport")
    tracks("cycle_selection", "Set Cycle to Selection", view.cycle_selection, "U", "Transport")
    tracks("autopunch", "Autopunch On/Off", view.toggle_autopunch, "Ctrl+Alt+P", "Transport")
    tracks("metronome", "Metronome Click", view.toggle_metronome, "K", "Transport")
    tracks("count_in", "Count-In", view.toggle_count_in, "Shift+K", "Transport")
    tracks("marker", "Create Marker…", view.create_marker, "Alt+'", "Transport")
    tracks("marker_previous", "Previous Marker", partial(view.step_marker, -1), "Alt+,", "Transport")
    tracks("marker_next", "Next Marker", partial(view.step_marker, 1), "Alt+.", "Transport")

    tracks("cut", "Cut", editor("cut", view.cut_clips), "Ctrl+X", "Edit")
    tracks("copy", "Copy", editor("copy", view.copy_clips), "Ctrl+C", "Edit")
    tracks("paste", "Paste", editor("paste", view.paste_clips), "Ctrl+V", "Edit")
    tracks("delete", "Delete", editor("delete", view.remove_clip), "Del | Backspace", "Edit")
    tracks("select_all", "Select All", editor("select_all", view.select_all), "Ctrl+A", "Edit")
    tracks("select_following", "Select All Following", view.select_following, "Shift+F", "Edit")
    tracks("select_on_track", "Select All on Track", view.select_on_track, "", "Edit")

    tracks("split", "Split at Playhead", view.split_at_cursor, "Ctrl+T")
    tracks("join", "Join", view.join_regions, "Ctrl+J")
    tracks("repeat", "Repeat Once", editor("repeat", view.duplicate_clip), "Ctrl+R")
    tracks("loop_region", "Loop Region On/Off", view.loop_regions, "L")
    tracks("mute_region", "Mute Region On/Off", view.mute_regions, "Ctrl+M")
    tracks("take_folder", "Open / Close Take Folder", view.toggle_take_lanes, "Alt+F")
    tracks("take_next", "Next Take", partial(view.step_take, 1), "")
    tracks("take_previous", "Previous Take", partial(view.step_take, -1), "")
    tracks("flatten_takes", "Flatten Takes", view.flatten_takes, "")
    tracks("convert_loops", "Convert Loops to Regions", view.convert_loops, "")
    tracks("trim_start", "Trim Start to Playhead", partial(view.trim_to_cursor, "start"), "Ctrl+[")
    tracks("trim_end", "Trim End to Playhead", partial(view.trim_to_cursor, "end"), "Ctrl+]")
    tracks("move_to_playhead", "Move to Playhead", view.move_to_playhead, ";")
    tracks("nudge_left", "Nudge Left", partial(view.nudge, -1), "Alt+Left")
    tracks("nudge_right", "Nudge Right", partial(view.nudge, 1), "Alt+Right")
    tracks("crossfade", "Crossfade", view.crossfade, "")
    tracks("normalize_gain", "Normalize Region Gain", view.normalize_gain, "")
    tracks("strip_silence", "Remove Silence", view.strip_silence, "Ctrl+Shift+X")
    tracks("bounce_in_place", "Bounce Regions in Place", view.bounce_in_place, "Ctrl+Shift+B")
    tracks("keep_loop", "Add to My Loops", view.keep_loop, "")
    tracks("automation_follows", "Move Automation with Regions On/Off", view.toggle_automation_follows, "")
    tracks("repeat_section", "Repeat Section", partial(view.edit_section, "repeat"), "Ctrl+Alt+D")
    tracks("insert_silence", "Insert Silence", partial(view.edit_section, "silence"), "Ctrl+Alt+Z")
    tracks("cut_section", "Cut Section", partial(view.edit_section, "cut"), "Ctrl+Alt+X")
    tracks("quantize", "Quantize Selected Notes", editor("quantize", view.flex_time), "Q")
    tracks("flex_time", "Flex Time…", view.flex_time, "Ctrl+F")
    tracks("tempo_from_region", "Adapt Project Tempo to Region", view.tempo_from_region, "")
    tracks("region_to_tempo", "Fit Region to Project Tempo", view.region_to_tempo, "")
    tracks("follow_tempo", "Follow Project Tempo On/Off", view.follow_tempo, "")
    tracks("separate_stems", "Separate into Stems", view.separate_stems, "")
    tracks("midi_transform", "MIDI Transform…", view.piano.transform, "Ctrl+4")
    tracks("analyze_chords", "Analyze Chords of MIDI Region", view.analyze_chords, "")

    tracks("new_tracks", "New Tracks…", view.new_tracks, "Ctrl+Alt+N", "Track")
    tracks("new_audio_track", "New Audio Track", view.add_track, "Ctrl+Alt+A", "Track")
    tracks("new_instrument_track", "New Software Instrument Track", view.add_instrument_track, "Ctrl+Alt+S", "Track")
    tracks("duplicate_track", "Duplicate Track", view.duplicate_track, "Ctrl+D", "Track")
    tracks("duplicate_track_regions", "Duplicate Track with Regions", partial(view.duplicate_track, True), "", "Track")
    tracks("delete_track", "Delete Track", view.remove_track, "Ctrl+Backspace", "Track")
    tracks("delete_unused_tracks", "Delete Unused Tracks", view.remove_unused_tracks, "", "Track")
    tracks("create_stack", "Create Track Stack…", view.create_stack, "Ctrl+Shift+D", "Track")
    tracks("hide_track", "Hide Track On/Off", view.hide_track, "Ctrl+H", "Track")
    tracks("show_hidden_tracks", "Show Hidden Tracks", view.toggle_hidden_tracks, "H", "Track")
    tracks("unhide_tracks", "Unhide All Tracks", view.unhide_tracks, "", "Track")
    tracks("flatten_track", "Bounce Track in Place", view.flatten_track, "", "Track")
    tracks("mute_track", "Mute Track", lambda: view.track() and view.toggle(view.selection[0], "mute"), "M", "Track")
    tracks("solo_track", "Solo Track", lambda: view.track() and view.toggle(view.selection[0], "solo"), "S", "Track")
    tracks("arm_track", "Record Enable Track", lambda: view.track() and view.toggle_arm(view.selection[0]), "Ctrl+Alt+R",
           "Track")
    tracks("group_clutch", "Group Clutch On/Off", view.toggle_group_clutch, "Shift+G", "Track")
    tracks("clear_solo", "Clear All Solo", view.clear_solo, "", "Track")
    tracks("clear_mute", "Clear All Mute", partial(view.clear_switches, "mute"), "", "Track")
    tracks("clear_midi_mappings", "Clear All MIDI Mappings", view.midi_learn.clear_all, "", "Mix")

    common("show_tracks", "Tracks", partial(window.workspaces.setCurrentIndex, 0), "Ctrl+1", "View")
    common("show_designer", "Sound Designer", partial(window.workspaces.setCurrentIndex, 1), "Ctrl+2", "View")
    common("library", "Library", partial(window.click_toggle, "library"), "Y", "View")
    common("inspector", "Inspector", partial(window.click_toggle, "inspector"), "I", "View")
    tracks("smart", "Smart Controls", partial(view.toggle_panel, "smart"), "B", "View")
    tracks("mixer", "Mixer", partial(view.toggle_panel, "mixer"), "X", "View")
    tracks("editors", "Editor", view.toggle_editor, "E", "View")
    tracks("piano", "Piano Roll", partial(view.toggle_editor, "piano"), "P", "View")
    tracks("steps", "Step Sequencer", partial(view.toggle_editor, "steps"), "Shift+P", "View")
    tracks("recording", "Recording Panel", view.toggle_recording_panel, "Alt+R", "View")
    tracks("perf_monitor", "Performance Monitor…", view.show_performance_monitor, "Ctrl+Shift+M", "View")
    tracks("browser", "Browser", view.browser_toggle.click, "O", "View")
    tracks("loops", "Loop Browser", view.browse_loops, "Shift+O", "View")
    tracks("automation", "Automation", view.automation_toggle.click, "A", "View")
    tracks("global_tracks", "Global Tracks (Markers, Tempo, Signature, Chords)", view.toggle_global_tracks, "G", "View")
    tracks("seconds_ruler", "Ruler in Seconds", view.toggle_seconds, "", "View")
    tracks("catch", "Catch Playhead", view.catch_button.click, "`", "View")
    tracks("zoom_fit", "Zoom to Fit Selection or Project", view.zoom_fit, "Z", "View")
    tracks("zoom_in", "Zoom In", partial(view.zoom, 1.4), "Ctrl+Right", "View")
    tracks("zoom_out", "Zoom Out", partial(view.zoom, 1 / 1.4), "Ctrl+Left", "View")
    tracks("tracks_taller", "Taller Tracks", partial(view.zoom_tracks, 12), "Ctrl+Down", "View")
    tracks("tracks_shorter", "Shorter Tracks", partial(view.zoom_tracks, -12), "Ctrl+Up", "View")
    tracks("tools", "Tool Menu", view.tool_menu, "T", "View")
    tracks("colors", "Colors…", view.color_menu, "Alt+C", "View")
    tracks("meters", "Level and Loudness Meter", view.toggle_meters, "Alt+L", "View")
    tracks("tuner", "Tuner", view.toggle_tuner, "Alt+U", "View")
    tracks("typing", "Musical Typing", view.toggle_typing, "Ctrl+K", "View")

    for number in range(1, 10):
        tracks(f"screenset_{number}", f"Screenset {number}", partial(view.recall_screenset, number), str(number), "View")

    designer("render", "Render", window.render, "Ctrl+R")
    designer("send_to_tracks", "Send Sound to Tracks", window.send_to_tracks, "Ctrl+Shift+T")
    designer("randomize", "Randomize Sound…", window.randomize)
    designer("capture_a", "Capture A for Comparison", window.capture_a)
    designer("play_a", "Play A", window.play_a)
    designer("save_preset", "Save Preset", window.save_preset, "Ctrl+Alt+P")
    designer("duplicate_preset", "Save as Independent Preset", window.duplicate_preset)
    designer("compare_versions", "Compare Preset Revisions…", window.compare_versions)
    for name in ("play", "stop", "record", "rewind", "cycle", "library", "inspector", "mixer",
                 "editors", "browser", "automation", "catch", "render"):
        table[name].setIcon(icon(name))
    for name, picture in (("bar_back", "back"), ("bar_forward", "forward"), ("smart", "controls"),
                          ("new_tracks", "new_track"), ("new_audio_track", "audio"),
                          ("new_instrument_track", "keyboard"), ("key_commands", "list")):
        table[name].setIcon(icon(picture))
    return table


def build_menus(window):
    bar, table = window.menuBar(), window.commands

    def fill(menu, names):
        for name in names:
            menu.addSeparator() if name is None else menu.addAction(table[name])

    def plain(menu, entries):
        for entry in entries:
            menu.addSeparator() if entry is None else menu.addAction(entry[0]).triggered.connect(
                lambda _=False, callback=entry[1]: callback())

    file = bar.addMenu("&File")
    fill(file, ("new",))
    window.fill_template_menu(file.addMenu("New from Template"))
    fill(file, ("open",))
    window.recent_menu = file.addMenu("Open Recent")
    window.recent_menu.aboutToShow.connect(window.fill_recent)
    fill(file, (None, "save", "save_as", "pack", None, "import", None, "bounce", "export", "export_midi", "export_settings",
                None))
    plain(file, (("Batch Export Sound Variants…", window.batch_export), ("Cancel Batch Export", window.cancel_batch),
                 ("Render Jobs…", window.view_jobs), None))
    fill(file, ("close",))

    fill(bar.addMenu("&Edit"), ("undo", "redo", None, "cut", "copy", "paste", "delete", None, "select_all",
                                "select_following", "select_on_track", None, "split", "join", "repeat", "loop_region",
                                "mute_region", "convert_loops", None, "take_folder", "take_next", "take_previous",
                                "flatten_takes", None, "trim_start", "trim_end", "move_to_playhead",
                                "crossfade", "strip_silence", "normalize_gain", "bounce_in_place", "keep_loop", None,
                                "repeat_section", "insert_silence", "cut_section", None,
                                "flex_time", "tempo_from_region", "region_to_tempo", "follow_tempo", "separate_stems", "midi_transform", "analyze_chords", None,
                                "key_commands"))
    fill(bar.addMenu("&Track"), ("new_tracks", "new_audio_track", "new_instrument_track", None, "duplicate_track",
                                 "duplicate_track_regions", "delete_track", "delete_unused_tracks", "create_stack", None,
                                 "hide_track", "show_hidden_tracks", "unhide_tracks", None,
                                 "mute_track", "solo_track", "arm_track", None, "flatten_track", "colors"))
    navigate = bar.addMenu("&Navigate")
    fill(navigate, ("play", "stop", "record", "capture", None, "step_input", "step_rest", "note_repeat"))
    rates = navigate.addMenu("Note Repeat Rate")
    rates.aboutToShow.connect(partial(window.arrangement.fill_repeat_rates, rates))
    fill(navigate, (None, "rewind", "bar_back", "bar_forward", "go_to_position", None, "tap_tempo", None, "cycle",
                                    "cycle_selection", "autopunch", None, "marker", "marker_previous", "marker_next"))
    fill(bar.addMenu("&Mix"), ("mixer", "automation", "automation_follows", None, "group_clutch", "clear_solo", "clear_mute",
                               None, "clear_midi_mappings"))

    sound = bar.addMenu("&Sound")
    fill(sound, ("render", "send_to_tracks", None))
    for key, name in INSTRUMENTS.items():
        action = sound.addAction(f"{name}…")
        action.setStatusTip(f"Create a software instrument track with {name} (VST3)")
        action.triggered.connect(lambda checked=False, key=key: window.open_sound_instrument(key))
    plain(sound.addMenu("Offline Recipes"), (
        ("Euclidean Drone…", window.open_euclidean_drone), ("Vault Resonance…", window.open_vault),
        ("Slice Sampler…", window.open_slice_sampler),
        ("Material Resonator…", lambda: window.configure_recipe(GENERATORS["material-resonator"]))))
    plain(sound, (("Import SFZ Instrument…", lambda: import_sfz(window.arrangement)), None))
    fill(sound, ("randomize", "capture_a", "play_a", None, "save_preset", "duplicate_preset", "compare_versions"))
    sound.addSeparator()
    layer = sound.addMenu("Sample Library")
    plain(layer, (("Add Layer from Library…", window.choose_sample), ("Preview Library Sample…", window.preview_sample),
                  ("Render Current Sound to Library", window.render_current_sample)))
    plain(sound.addMenu("Source of Selected Layer"), (
        ("From Sample Library…", window.set_sample_source), ("Import File…", window.import_sample_source),
        ("Import Call Bank Files…", window.import_call_bank), None,
        ("Rendered Preset…", window.choose_preset_source), ("Exported Asset…", window.choose_asset_source), None,
        ("Generator (Drone)…", window.choose_drone_generator), ("Synthesized Pad (Drone)", window.reset_drone_source)))

    view_menu = bar.addMenu("&View")
    fill(view_menu, ("show_tracks", "show_designer", None, "library", "inspector", "smart", "mixer",
                                "editors", "piano", "steps", "browser", "loops", "recording", "typing", "meters", "tuner",
                                "perf_monitor", None,
                                "global_tracks",
                                "seconds_ruler", "catch", None, "zoom_fit", "zoom_in", "zoom_out", "tracks_taller",
                                "tracks_shorter"))
    view_menu.addSeparator()
    fill(view_menu.addMenu("Screensets"), [f"screenset_{number}" for number in range(1, 10)])
    settings = bar.addMenu("Se&ttings")
    fill(settings, ("audio_settings", "midi_controllers", "plugin_manager", "sound_library", None, "metronome", "count_in", None, "key_commands"))
    plain(settings, (("MIDI Devices…", window.configure_midi), ("ElevenLabs API Key…", window.configure_elevenlabs)))
    window.build_help_menu(bar)
