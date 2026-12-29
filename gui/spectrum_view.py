import pyqtgraph as pg


class SpectrumView(pg.PlotWidget):
    def __init__(self):
        super().__init__(background="#1b1b1b")
        self.setLabel("bottom", "Frequency", units="Hz")
        self.setLabel("left", "Level", units="dBFS")
        self.setLogMode(x=True)
        self.setYRange(-120, 3, padding=0)
        self.showGrid(x=True, y=True, alpha=0.2)
        self.curve = self.plot(pen=pg.mkPen("#e3a86c"))

    def display(self, points):
        self.curve.setData(*points)
