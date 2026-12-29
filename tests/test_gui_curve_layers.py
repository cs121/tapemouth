import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from gui.main_window import MainWindow
from models.layer import BandNoiseLayer, PartialBankLayer, ShaperLayer
from services.generation import Workstation


@pytest.mark.parametrize("factory", [PartialBankLayer, BandNoiseLayer, ShaperLayer])
def test_curve_layers_open_and_keep_their_values_in_the_desktop(tmp_path, factory):
    QApplication.instance() or QApplication([])
    window = MainWindow(Workstation(tmp_path))
    errors = []
    window.fail = errors.append
    layer = factory(name="Curves")
    window.insert_layer(layer)
    row = len(window.current()[0].layers) - 1
    window.select_layer(row)
    window.select_layer(0)
    window.select_layer(row)
    sound = window.current()[0]
    assert not errors, errors
    assert sound.layers[row].model_dump() == layer.model_dump()
    window.close()
