"""The guided lessons: steps that wait until they were done in the real window.

A step is (title, text, place, state). `place` returns the widget that gets a frame. The step is done when `state` returns
True, or anything but False that differs from the beginning of the step."""

from gui.starters import DEMOS, TEMPLATES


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


# name: (steps, the project that is opened for it or None)
LESSONS = {
    "First Steps": (first_steps, None),
    "Make a Beat": (make_a_beat, None),
    "Record": (record, ("Songwriter", TEMPLATES["Songwriter"][2])),
    "Arrange a Song": (arrange, ("Neon Drive", DEMOS["Neon Drive"][1])),
    "Mix a Song": (mix_a_song, ("Open Sky", DEMOS["Open Sky"][1])),
    "Edit Audio": (edit_audio, ("Rainy Tape", DEMOS["Rainy Tape"][1])),
}
