import os
from time import monotonic

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QElapsedTimer, Qt
from PySide6.QtWidgets import QApplication, QInputDialog

from audio.generators.registry import GENERATORS, RECIPE_GENERATORS
from gui.main_window import MainWindow
from gui.recipe_catalog import RECIPE_CATALOG, RECIPE_CATALOG_NAME, RecipeCatalogDialog
from models.layer import NoiseLayer
from services.generation import Workstation


def test_desktop_renders_and_loads_preset(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path))
    errors = []
    window.fail = errors.append
    window.show()
    assert len(window.current()[0].layers) == 4
    window.insert_layer(NoiseLayer(name="Extra"))
    window.duplicate_layer()
    assert len(window.current()[0].layers) == 6
    window.remove_layer()
    window.undo()
    assert len(window.current()[0].layers) == 6
    window.redo()
    assert len(window.current()[0].layers) == 5
    window.save_preset()
    window.new_sound()
    window.open_preset(window.presets.item(0))
    assert len(window.current()[0].layers) == 5
    window.render()
    timer = QElapsedTimer()
    timer.start()
    while window.worker is not None and timer.elapsed() < 5000:
        app.processEvents()
    assert not errors, errors
    assert window.rendered is not None
    assert len(window.wave.curve.getData()[0]) > 0
    assert len(window.spectrum.curve.getData()[0]) > 0
    window.playback_start = monotonic() - 0.05
    window.tick()
    early = window.spectrum.curve.getData()[1].copy()
    window.playback_start = monotonic() - 0.45
    window.tick()
    late = window.spectrum.curve.getData()[1]
    assert not np.array_equal(early, late)
    window.close()


def test_recipe_catalog_groups_browser_and_drone_sources(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path))
    try:
        items = [window.generators.item(row) for row in range(window.generators.count())]
        keys = [item.data(Qt.ItemDataRole.UserRole) for item in items]
        assert len(RECIPE_GENERATORS) == 34
        assert keys.count(RECIPE_CATALOG) == 1
        assert not set(keys).intersection(RECIPE_GENERATORS)
        group = items[keys.index(RECIPE_CATALOG)]
        window.generator_search.setText("Fireball")
        assert [item for item in items if item.flags() and not item.isHidden()] == [group]

        def choose_recipe(dialog):
            assert dialog.recipe.currentData() == "fireball"
            assert dialog.category.count() == 5
            dialog.category.setCurrentText("Environments")
            dialog.recipe.setCurrentIndex(dialog.recipe.findData("wind"))
            dialog.use_recipe()
            return dialog.result()

        monkeypatch.setattr(RecipeCatalogDialog, "exec", choose_recipe)
        window.open_generator(group)
        assert window.current()[0].generator_type == "wind"

        sound = GENERATORS["euclidean-drone"].create()
        sound.layers[0].generated_source.seed = 27
        window.set_sound(sound)

        def choose_source(_parent, _title, _prompt, labels, index, **_kwargs):
            assert labels[index] == RECIPE_CATALOG_NAME
            assert "Magical Ambience" not in labels
            return labels[index], True

        def keep_recipe(dialog):
            assert dialog.recipe.currentData() == "magical-ambience"
            dialog.use_recipe()
            return dialog.result()

        monkeypatch.setattr(QInputDialog, "getItem", choose_source)
        monkeypatch.setattr(RecipeCatalogDialog, "exec", keep_recipe)
        window.choose_drone_generator()
        source = window.current()[0].layers[0].generated_source
        assert (source.generator, source.seed) == ("magical-ambience", 27)
    finally:
        window.close()
        app.processEvents()



