"""The guided lessons: steps that wait until they were done in the real window.

A step is (title, text, place, state). `place` returns the widget that gets a frame. The step is done when `state` returns
True, or anything but False that differs from the beginning of the step."""

from gui.starters import DEMOS, TEMPLATES

DESIGNER = 1  # the workspace of the Sound Designer


def regions(view):
    return [clip for track in view.model.tracks for clip in track.clips]


def mix(view):
    return [(track.gain_db, track.pan) for track in view.model.tracks]


def panel(view, name):
    """The open panel, or the tracks while it is closed."""
    return lambda: view.panels[name] if view.current_panel() == name else view.timeline


def first_steps(view):
    return (
        ("Open a song", "Click a demo song or a template on this page.", lambda: view.start_page, lambda: bool(view.model.tracks)),
        ("Listen", "Press Space to play and again to stop. A click in the lower part of the ruler moves the playhead.",
         lambda: view.play_button, lambda: view.playback is not None),
        ("Change a sound", "Click a track, then press Y for the Library. Every patch you click replaces the sound of the track.",
         lambda: view.library if view.library.isVisible() else view.library_toggle,
         lambda: [track.instrument and track.instrument.patch for track in view.model.tracks]),
        ("Mix", "Press X for the mixer and move a fader. Empty slots add effects.",
         lambda: view.mixer if view.mixer.isVisible() else view.timeline, view.mixer.isVisible),
        ("Play yourself", "Select a track with an instrument and press Ctrl+K. The computer keyboard now plays it, and R records.",
         lambda: view.timeline, lambda: view.typing is not None and view.typing.isVisible()),
        ("Keep it", "Ctrl+S saves the project, Ctrl+B writes the finished song. Ctrl+Z takes back any step.\n\n"
         "F1 explains the area under the mouse, Ctrl+Shift+P finds every command. More lessons are in the Help menu.",
         lambda: None, lambda: False),
    )


def make_a_beat(view):
    def notes():
        return [clip.notes for clip in regions(view) if clip.is_midi]

    return (
        ("Find a drum loop", "Press Shift+O for the loops. A click plays one, another click stops it.",
         lambda: view.browser if view.browser.isVisible() else view.browser_toggle, lambda: view.auditioned is not None),
        ("Place it", "Double-click the loop, or drag it to the tracks.",
         lambda: view.browser if view.browser.isVisible() else view.browser_toggle, lambda: len(regions(view))),
        ("Change the beat", "Click the new region and press Shift+P for the Step Sequencer. Click steps to add and remove hits.",
         panel(view, "steps"), notes),
        ("Repeat it", "Press L to loop the region to the next one or the end.", lambda: view.timeline,
         lambda: any(clip.loop_beats for clip in regions(view))),
        ("Add a bass", "Choose Bass in the Loop Browser and double-click a loop. It takes the tempo and the key of the project.",
         lambda: view.browser if view.browser.isVisible() else view.browser_toggle, lambda: len(view.model.tracks)),
        ("Swing it", "Click a region, then choose a Quantize value and raise Swing in the Inspector on the left (I).",
         lambda: view.timeline, lambda: any(clip.is_midi and clip.swing > 0 for clip in regions(view))),
        ("Your own loop", "Right-click a region and choose Add to My Loops. It waits in the Loop Browser of every project.",
         lambda: None, lambda: False),
    )


def record(view):
    panel_of = view.recording_panel
    return (
        ("Arm a track", "Click the R in the header of the Lead Vocal track. The track that is armed gets the recording.",
         lambda: view.timeline, lambda: bool(view.armed_rows())),
        ("Check the input", "Press Alt+R for the Recording Panel. Choose your input there and speak: the meter should reach about two thirds.",
         lambda: panel_of if panel_of.isVisible() else view.timeline, panel_of.isVisible),
        ("Click and count-in", "K turns the metronome on or off, Shift+K the bar before the recording.", lambda: view.timeline,
         lambda: (view.model.metronome, view.model.count_in)),
        ("Record", "Press R and sing or play. Space stops.", lambda: view.play_button, lambda: bool(view.recording)),
        ("Try it several times", "Drag in the upper part of the ruler over a few bars and record again. Every pass becomes a take. "
         "Alt+F opens the takes, and you drag over the best parts.", lambda: view.timeline,
         lambda: any(not clip.is_midi and len(clip.takes) > 1 for clip in regions(view))),
        ("If it sounds late", "Settings → Audio measures the delay of your device with a cable and corrects every recording.",
         lambda: None, lambda: False),
    )


def arrange(view):
    return (
        ("See the sections", "This song has markers in the ruler. Alt+. jumps to the next one.", lambda: view.timeline,
         lambda: view.timeline.cursor),
        ("Choose a section", "Drag in the upper part of the ruler over four bars. The yellow range is the cycle.", lambda: view.timeline,
         lambda: view.timeline.time_range or False),
        ("Repeat it", "Press Ctrl+Alt+D. All tracks, automation and markers after it move back.", lambda: view.timeline,
         lambda: view.model.duration),
        ("Take something out", "Click a region in the repeat and press Ctrl+M. A repeat that lacks something keeps a song moving.",
         lambda: view.timeline, lambda: [clip.mute for clip in regions(view)]),
        ("Draw automation", "Press A. Click on the line of a track to add points, and pull one down for a fade.", lambda: view.timeline,
         lambda: [(track.volume, track.pan_points) for track in view.model.tracks]),
        ("Listen to it all", "Return goes to the beginning, Space plays, Z shows the whole song.", lambda: None, lambda: False),
    )


def mix_a_song(view):
    return (
        ("Open the mixer", "Press X. Every track has a strip, the master is on the right.", lambda: view.timeline, view.mixer.isVisible),
        ("Balance first", "Press Space and move the faders until you hear everything. Begin with drums and bass.", panel(view, "mixer"),
         lambda: mix(view)),
        ("Make room", "Click an empty effect slot and choose Channel EQ. Turn down the lows of everything but kick and bass.",
         panel(view, "mixer"), lambda: [len(track.effects) for track in view.model.tracks]),
        ("Compare", "S on a strip solos it. Judge a sound within the song, not alone.", panel(view, "mixer"),
         lambda: any(track.solo for track in view.model.tracks)),
        ("Check the loudness", "Press Alt+L and play the loudest part. Streaming services play at about -14 LUFS.",
         lambda: view.timeline, lambda: view.meters is not None and view.meters.isVisible()),
        ("Finish", "Ctrl+B writes the song. The Bounce window can bring it to a target loudness.", lambda: None, lambda: False),
    )


def edit_audio(view):
    def audio():
        return [clip for clip in regions(view) if not clip.is_midi]

    return (
        ("Make audio", "Click a region and press Ctrl+Shift+B. Its sound is written as audio on the track below.", lambda: view.timeline,
         lambda: len(audio())),
        ("Change its length", "Click the audio region. Hold Alt and drag its lower right corner: the pitch stays.", lambda: view.timeline,
         lambda: [clip.length for clip in audio()]),
        ("Change its pitch", "Set Transpose in the Inspector (I). Flex Mode there picks the method for chords, drums or a voice.",
         lambda: view.timeline, lambda: [(clip.transpose, clip.algorithm) for clip in audio()]),
        ("Let it follow the tempo", "Right-click the region and choose Follow Project Tempo On/Off, then change the tempo at the top.",
         lambda: view.timeline, lambda: any(clip.follow_bpm for clip in audio())),
        ("Take it apart", "Right-click → Separate into Stems lays drums, bass, voice, guitar, piano and the rest on tracks of their own.\n\n"
         "Flex Time moves single beats, Flex Pitch single notes.", lambda: None, lambda: False),
    )


def know_the_window(view):
    return (
        ("The tracks", "Every row is a track, every coloured block a region with a recording or notes. Click a region.",
         lambda: view.timeline, lambda: view.selection),
        ("The control bar", "Play, record, tempo and key are at the top. Press Space to listen, and again to stop.",
         lambda: view.transport_bar, lambda: view.playback is not None),
        ("The Library", "Y shows and hides the sounds. A click on one gives it to the selected track.",
         lambda: view.library if view.library.isVisible() else view.library_toggle, lambda: (view.library.isVisible(),)),
        ("The Inspector", "I shows and hides the settings of the selected region and track.",
         lambda: view.inspector if view.inspector.isVisible() else view.inspector_toggle, lambda: (view.inspector.isVisible(),)),
        ("Smart Controls", "Press B for the main knobs of the sound.", panel(view, "smart"), lambda: view.current_panel() == "smart"),
        ("The mixer", "Press X for the volume and the effects of all tracks.", panel(view, "mixer"), lambda: view.current_panel() == "mixer"),
        ("The editor", "Click a region and press E for its notes or its waveform.",
         lambda: view.panels.get(view.current_panel(), view.timeline), lambda: view.current_panel() not in (None, "smart", "mixer")),
        ("The browser", "O shows and hides loops, files and lists.",
         lambda: view.browser if view.browser.isVisible() else view.browser_toggle, lambda: (view.browser.isVisible(),)),
        ("Lost?", "F1 opens the manual for the area under the mouse. Ctrl+Shift+P finds every command. Ctrl+Z takes back any step.",
         lambda: None, lambda: False),
    )


def write_notes(view):
    def notes(*fields):
        return [[tuple(getattr(note, field) for field in fields) for note in clip.notes] for clip in regions(view) if clip.is_midi]

    roll = panel(view, "piano")
    return (
        ("An empty region", "Double-click in the row of the Keys track, right of its header. The Piano Roll opens below. P opens it later.",
         lambda: view.timeline, lambda: len(regions(view))),
        ("Draw notes", "Double-click the grid to add a note, double-click a note to remove it. Higher is a higher tone.", roll,
         lambda: [len(part) for part in notes("pitch")]),
        ("Move and stretch", "Drag a note to move it. Drag its right edge to make it longer.", roll, lambda: notes("pitch", "start", "length")),
        ("Louder and softer", "Click a note and move the Velocity slider above the notes.", roll, lambda: notes("velocity")),
        ("Several at once", "Ctrl+A selects all notes. Alt+Up and Alt+Down move them by a semitone, Q puts them on the grid.", roll,
         lambda: notes("pitch", "start")),
        ("Let it run", "Press X and click MIDI FX above the instrument of the Keys track. Arpeggiator turns a chord into a pattern.",
         panel(view, "mixer"), lambda: [len(track.midi_fx) for track in view.model.tracks]),
        ("Play it in", "Ctrl+K turns the computer keyboard into a piano and R records. Session Players in the Studio menu add a band.",
         lambda: None, lambda: False),
    )


def shape_a_sound(view):
    def sounds(*fields):
        return [[getattr(track.instrument, field) for field in fields] for track in view.model.tracks if track.instrument]

    knobs = panel(view, "smart")
    return (
        ("Choose a start", "Click the Strings track and press Y. Click patches until one comes close to what you want.",
         lambda: view.library if view.library.isVisible() else view.library_toggle, lambda: sounds("patch")),
        ("The main knobs", "Press B. Press Ctrl+K as well, so that you can play while you turn them.", knobs,
         lambda: view.current_panel() == "smart"),
        ("Dark or bright", "Turn Cutoff. It removes the high part of the sound.", knobs, lambda: sounds("cutoff")),
        ("Hard or soft", "Turn Attack for the beginning and Release for the end of a note.", knobs, lambda: sounds("attack", "release")),
        ("Make it move", "Click Edit Instrument…, open Filter & Modulation and click Add Modulation. LFO 1 now moves the filter.", knobs,
         lambda: sounds("modulations")),
        ("Add space", "Click Add Effect at the right of the Smart Controls and choose Reverb or Chorus.", knobs,
         lambda: [len(track.effects) for track in view.model.tracks]),
        ("Keep it", "Save… in the Library puts the sound with its effects under User. It is there in every project.", lambda: None, lambda: False),
    )


def game_sound(view):
    window = view.window
    return (
        ("Open the Sound Designer", "Press Ctrl+2. Tracks builds music, the Sound Designer builds one sound from layers.",
         lambda: window.workspace_bar, lambda: window.workspaces.currentIndex() == DESIGNER),
        ("Choose a recipe", "Double-click ARPG Sound Recipes, choose for example Weapons and Sword Impact, and click Use Recipe.",
         lambda: window.generators, lambda: window.sound.generator_type),
        ("Listen", "Press Space. The waveform shows what you hear.", lambda: window.wave, lambda: window.render_info.text()),
        ("Change a layer", "Click a layer and change its gain, pitch or filter in the Layer tab.", lambda: window.inspector,
         lambda: [layer.model_dump() for layer in window.sound.layers]),
        ("Vary it", "Sound → Randomize Sound… changes the sound a little. Ctrl+Z takes it back.", lambda: window.layers,
         lambda: [layer.model_dump() for layer in window.sound.layers]),
        ("Write the files", "File → Batch Export Sound Variants… writes several versions, so that a game does not repeat itself. "
         "Ctrl+E writes one.\n\nCtrl+Shift+T places the sound in the song instead.", lambda: None, lambda: False),
    )


# name: (steps, the project that is opened for it or None)
LESSONS = {
    "First Steps": (first_steps, None),
    "Know the Window": (know_the_window, ("Neon Drive", DEMOS["Neon Drive"][1])),
    "Make a Beat": (make_a_beat, None),
    "Write Notes": (write_notes, ("Beat", TEMPLATES["Beat"][2])),
    "Shape a Sound": (shape_a_sound, ("Game Music", TEMPLATES["Game Music"][2])),
    "Record": (record, ("Songwriter", TEMPLATES["Songwriter"][2])),
    "Arrange a Song": (arrange, ("Neon Drive", DEMOS["Neon Drive"][1])),
    "Mix a Song": (mix_a_song, ("Open Sky", DEMOS["Open Sky"][1])),
    "Edit Audio": (edit_audio, ("Rainy Tape", DEMOS["Rainy Tape"][1])),
    "Make a Game Sound": (game_sound, None),
}
