from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QMessageBox, QScrollArea, QStackedWidget, QVBoxLayout,
)

from audio.generators.registry import RECIPE_GENERATORS
from gui.parameter_panel import ParameterPanel


RECIPE_CATALOG = "arpg-recipes"
RECIPE_CATALOG_NAME = "ARPG Sound Recipes"


class RecipeCatalogDialog(QDialog):
    def __init__(self, parent, *, search="", current=None, parameters=None):
        super().__init__(parent)
        self.setWindowTitle(RECIPE_CATALOG_NAME)
        self.resize(460, 490)
        self.result_recipe = None
        self.panels = {}
        self.recipes = {}
        for recipe in sorted(RECIPE_GENERATORS.values(), key=lambda item: (item.category, item.name)):
            self.recipes.setdefault(recipe.category, []).append(recipe)

        layout = QVBoxLayout(self)
        selectors = QFormLayout()
        self.category = QComboBox()
        self.category.addItems(list(self.recipes))
        self.recipe = QComboBox()
        selectors.addRow("Category", self.category)
        selectors.addRow("Recipe", self.recipe)
        layout.addLayout(selectors)
        self.parameter_stack = QStackedWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.parameter_stack)
        layout.addWidget(scroll, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Use Recipe")
        layout.addWidget(buttons)
        buttons.accepted.connect(self.use_recipe)
        buttons.rejected.connect(self.reject)

        if current in RECIPE_GENERATORS and parameters is not None:
            recipe = RECIPE_GENERATORS[current]
            self.add_panel(current, recipe.parameters.model_validate(parameters))
        selected = RECIPE_GENERATORS.get(current)
        needle = search.strip().casefold()
        if needle:
            selected = next((recipe for recipe in RECIPE_GENERATORS.values()
                             if needle in f"{recipe.category} / {recipe.name}".casefold()), selected)
        if selected is not None:
            self.category.setCurrentText(selected.category)
        self.change_category(self.category.currentText(), selected.key if selected else None)
        self.category.currentTextChanged.connect(self.change_category)
        self.recipe.currentIndexChanged.connect(self.change_recipe)

    def change_category(self, category, selected=None):
        self.recipe.blockSignals(True)
        self.recipe.clear()
        for recipe in self.recipes[category]:
            self.recipe.addItem(recipe.name, recipe.key)
        if selected is not None:
            self.recipe.setCurrentIndex(self.recipe.findData(selected))
        self.recipe.blockSignals(False)
        self.change_recipe()

    def change_recipe(self):
        key = self.recipe.currentData()
        if key not in self.panels:
            self.add_panel(key, RECIPE_GENERATORS[key].parameters())
        self.parameter_stack.setCurrentWidget(self.panels[key])

    def add_panel(self, key, parameters):
        panel = ParameterPanel(parameters)
        self.parameter_stack.addWidget(panel)
        self.panels[key] = panel

    def use_recipe(self):
        key = self.recipe.currentData()
        try:
            parameters = RECIPE_GENERATORS[key].parameters.model_validate(self.panels[key].values())
        except ValueError as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        self.result_recipe = key, parameters.model_dump()
        self.accept()
