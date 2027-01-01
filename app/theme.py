"""Visual theme modelled on Logic Pro's dark appearance: neutral greys and one accent per meaning.

Colour roles
    window / panel / raised   three background levels, darkest = content, lightest = controls
    accent                    selection and focus (blue)
    play / record / cycle     transport states (green / red / gold)
"""

import sys

from PySide6.QtGui import QColor


def theme_fonts(platform=None):
    target = sys.platform if platform is None else platform
    if target == "win32":
        return '"Segoe UI"', '"Consolas"'
    return ('"Noto Sans", "DejaVu Sans", "Liberation Sans", sans-serif',
            '"DejaVu Sans Mono", "Liberation Mono", monospace')


UI_FONT, MONO_FONT = theme_fonts()

COLORS = {
    "window": "#1f1f21",
    "panel": "#333335",
    "raised": "#4a4a4d",
    "content": "#1c1c1e",
    "lane": "#262628",
    "lane_alternate": "#232325",
    "lane_selected": "#303035",
    "header": "#3a3a3c",
    "header_selected": "#5a5a5f",
    "border": "#121213",
    "line": "#48484b",
    "grid_major": "#414145",
    "grid_beat": "#323235",
    "grid_minor": "#2b2b2d",
    "text": "#e3e3e5",
    "text_dim": "#a3a3a8",
    "text_faint": "#737378",
    "accent": "#3b82f0",
    "accent_soft": "#2d64b8",
    "play": "#4cd964",
    "record": "#f2453d",
    "cycle": "#d6a429",
    "mute": "#38a3e8",
    "solo": "#f2c62e",
    "playhead": "#f7f7f7",
    "lcd": "#0f1012",
    "lcd_text": "#d7ecff",
    "automation": "#f5cf45",
    "knob": "#4fb0e8",
    "wave": "#7fd1c4",
    "spectrum": "#e3a86c",
    "insert": "#2f6fc4",
    "send": "#6f6f74",
    "read": "#3fae52",
}

# Region and track colours in the order of the colour palette (Alt+C).
PALETTE = (
    "#4a90e2", "#57b85a", "#a678e2", "#e8a33d", "#e2637f", "#3fbcb4", "#c9c13f", "#6f7be8",
    "#2f6db5", "#3b8a45", "#7d52b8", "#c47a22", "#b8425e", "#2b8d88", "#97902c", "#4c56b8",
    "#8fc0f2", "#96d897", "#cdb0f0", "#f2cb8c", "#f0a3b4", "#8cdcd6", "#e2dc8c", "#a9b0f2",
)


def palette_color(index):
    return QColor(PALETTE[index % len(PALETTE)])


C = COLORS

def build_dark_theme(platform=None):
    ui_font, mono_font = theme_fonts(platform)
    return f"""
* {{ outline: 0; }}
QWidget {{ background: {C['window']}; color: {C['text']}; font-family: {ui_font}; font-size: 9pt; }}
QMainWindow::separator {{ background: {C['border']}; width: 1px; height: 1px; }}
QToolTip {{ background: #f4f4f4; color: #1b1b1b; border: 1px solid #8a8a8a; padding: 4px 6px; }}

/* ---------- menus ---------- */
QMenuBar {{ background: {C['panel']}; border-bottom: 1px solid {C['border']}; padding: 1px 4px; }}
QMenuBar::item {{ background: transparent; padding: 4px 10px; border-radius: 3px; }}
QMenuBar::item:selected {{ background: {C['raised']}; }}
QMenu {{ background: {C['panel']}; border: 1px solid {C['border']}; padding: 4px 0; }}
QMenu::icon {{ left: 10px; }}
QMenu::item {{ padding: 5px 28px 5px 22px; }}
QMenu::item:selected {{ background: {C['accent']}; color: white; }}
QMenu::item:disabled {{ color: {C['text_faint']}; }}
QMenu::separator {{ height: 1px; background: {C['line']}; margin: 4px 8px; }}

/* ---------- control bar ---------- */
QToolBar#ControlBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #4b4b4e, stop:1 #3a3a3c);
    border: 0; border-bottom: 1px solid {C['border']}; padding: 5px 8px; spacing: 6px;
}}
QWidget[clear="true"], QWidget[segmented="true"], QStackedWidget[clear="true"] {{ background: transparent; }}
QToolBar#ControlBar QFrame#Lcd {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1a1c20, stop:1 {C['lcd']});
    border: 1px solid #000; border-radius: 6px;
}}
QFrame#LcdDivider {{ background: #2a3138; }}
QLabel[lcd="true"] {{
    color: {C['lcd_text']}; font-family: {mono_font}; font-size: 14pt; font-weight: 600; background: transparent; padding: 0;
}}
QToolButton[lcd="true"] {{
    color: {C['lcd_text']}; font-family: {mono_font}; font-size: 12pt; font-weight: 600; background: transparent; border: 0; padding: 1px 2px;
}}
QToolButton[lcd="true"]:hover {{ color: white; }}
QToolButton[lcd="true"]::menu-indicator {{ image: none; width: 0; }}
QLabel#LcdCaption {{ color: #7d8a99; font-family: {ui_font}; font-size: 7pt; letter-spacing: 1px; background: transparent; }}
QDoubleSpinBox[lcd="true"] {{
    color: {C['lcd_text']}; font-family: {mono_font}; font-size: 14pt; font-weight: 600; background: transparent; border: 0; padding: 0;
    selection-background-color: {C['accent']};
}}
QToolBar#ControlBar QLabel#ControlCaption {{ color: {C['text_dim']}; }}

/* segmented groups: buttons glued together, rounded at the ends */
QWidget[segmented="true"] QToolButton, QWidget[segmented="true"] QPushButton {{
    border-radius: 0; margin: 0; border-left-width: 0;
}}
QWidget[segmented="true"] QToolButton[first="true"], QWidget[segmented="true"] QPushButton[first="true"] {{
    border-top-left-radius: 4px; border-bottom-left-radius: 4px; border-left-width: 1px;
}}
QWidget[segmented="true"] QToolButton[last="true"], QWidget[segmented="true"] QPushButton[last="true"] {{
    border-top-right-radius: 4px; border-bottom-right-radius: 4px;
}}

/* ---------- buttons ---------- */
QPushButton, QToolButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #5d5d61, stop:1 #4e4e52);
    border: 1px solid #242426; border-radius: 5px; padding: 4px 10px; color: {C['text']};
}}
QPushButton:hover, QToolButton:hover {{ background: #68686d; }}
QPushButton:pressed, QToolButton:pressed {{ background: #3c3c3f; }}
QPushButton:disabled, QToolButton:disabled {{ color: {C['text_faint']}; background: #424245; }}
QPushButton:checked, QToolButton:checked {{ background: {C['accent']}; border-color: #1c3c70; color: white; }}
QPushButton[primary="true"] {{ background: {C['accent']}; border-color: #1d3d6e; color: white; }}
QPushButton[primary="true"]:hover {{ background: #4a88e6; }}
QPushButton[primary="true"]:disabled {{ background: #34404f; color: {C['text_faint']}; }}
QToolButton[flat="true"] {{ background: transparent; border-color: transparent; }}
QToolButton[flat="true"]:hover {{ background: #464646; border-color: {C['border']}; }}
QPushButton#Transport, QPushButton#TransportPlay {{ padding: 4px 8px; min-width: 20px; }}
QPushButton#TransportPlay:pressed {{ background: #2f6b40; }}
QPushButton#LoopToggle {{ padding: 4px 8px; min-width: 20px; }}
QPushButton#LoopToggle:checked, QToolButton#LoopToggle:checked {{
    background: {C['cycle']}; border-color: #5c4610; color: #201800;
}}
QPushButton#RecordButton:checked {{ background: {C['record']}; border-color: #6b1a17; }}
QPushButton#MetronomeToggle:checked {{ background: #8a63d8; border-color: #3f2a6b; }}
QPushButton#SoloToggle:checked {{ background: {C['solo']}; border-color: #5c4a10; color: #201800; }}
QPushButton#IconToggle {{ padding: 4px 7px; min-width: 18px; }}
QPushButton#WorkspaceTab {{ padding: 4px 10px; min-width: 50px; }}
QPushButton#WorkspaceTab:checked {{ background: {C['accent']}; border-color: #1d3d6e; }}
QPushButton#ViewToggle {{ padding: 4px 9px; }}
QPushButton#ViewToggle:checked {{ background: {C['accent']}; color: white; }}
QPushButton#RecordTake:enabled {{ background: #7b2a30; border-color: #3a1214; color: #ffd9db; }}

/* ---------- inputs ---------- */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit {{
    background: {C['content']}; border: 1px solid {C['border']}; border-radius: 3px;
    padding: 3px 5px; selection-background-color: {C['accent']};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {{ border-color: {C['accent']}; }}
QLineEdit:read-only {{ color: {C['text_dim']}; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{
    width: 0; border: 0;
}}
QComboBox {{ background: #4a4a4d; padding-right: 18px; }}
QComboBox:hover {{ background: #57575b; }}
QComboBox::drop-down {{ border: 0; width: 16px; }}
QComboBox QAbstractItemView {{
    background: {C['panel']}; border: 1px solid {C['border']}; selection-background-color: {C['accent']};
}}
QCheckBox::indicator, QAbstractItemView::indicator {{
    width: 13px; height: 13px; border: 1px solid {C['border']}; border-radius: 3px; background: {C['content']};
}}
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked {{ background: {C['accent']}; }}
QAbstractItemView::indicator {{ border-color: #6a6a6e; }}
QAbstractItemView::indicator:indeterminate {{ background: {C['accent']}; border: 4px solid {C['content']}; width: 7px; height: 7px; }}
QSlider {{ background: transparent; }}
QSlider::groove:horizontal {{ height: 4px; background: {C['content']}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    width: 12px; margin: -5px 0; border-radius: 6px; background: #cfcfcf; border: 1px solid {C['border']};
}}

/* ---------- lists ---------- */
QListWidget, QTreeWidget {{
    background: {C['content']}; border: 1px solid {C['border']}; border-radius: 0; padding: 2px;
}}
QListWidget::item {{ padding: 4px 6px; border-radius: 3px; }}
QListWidget#LibraryCategories::item {{ padding: 4px 2px; }}
QListWidget::item:hover {{ background: #2a2a2a; }}
QListWidget::item:selected {{ background: {C['accent']}; color: white; }}
QListWidget#LayerRack::item {{ padding: 7px 8px; border-bottom: 1px solid #262626; border-radius: 0; }}

/* ---------- panels and section headers ---------- */
QLabel[heading="true"] {{
    color: {C['text_dim']}; font-size: 8pt; font-weight: 600; letter-spacing: 1px;
    padding: 8px 0 3px 0; border-bottom: 1px solid {C['line']};
}}
QDialog > QLabel {{ background: transparent; }}
QLabel[hint="true"] {{ color: {C['text_dim']}; }}
QFrame#PanelBar {{ background: {C['panel']}; border-bottom: 1px solid {C['border']}; }}
QFrame#PanelBar QLabel {{ background: transparent; }}
QLabel#PanelTitle {{ color: {C['text']}; font-weight: 600; background: transparent; }}
QFrame#SidePanel {{ background: {C['panel']}; }}
QFrame#SidePanel QLabel, QFrame#SidePanel QCheckBox {{ background: transparent; }}
QWidget#InspectorBody QLineEdit, QWidget#InspectorBody QDoubleSpinBox, QWidget#InspectorBody QComboBox {{
    padding: 1px 5px; font-size: 8pt;
}}
QWidget#InspectorBody QPushButton[wide="true"] {{ padding: 2px 6px; font-size: 8pt; }}
QScrollArea#Inspector, QScrollArea#TrackInspector {{
    background: {C['panel']}; border: 0; border-right: 1px solid {C['border']};
}}
QScrollArea#Inspector > QWidget > QWidget, QScrollArea#TrackInspector > QWidget > QWidget {{ background: {C['panel']}; }}
QScrollArea {{ border: 0; }}
QFrame#ArrangementMixer, QFrame#ClipWaveformEditor, QFrame#RecordingPanel {{
    background: {C['panel']}; border: 0; border-top: 1px solid {C['border']};
}}
QFrame#ClipWaveformEditor QLabel, QFrame#RecordingPanel QLabel {{ background: transparent; }}
QWidget#MixerChannels {{ background: {C['content']}; }}
QScrollArea#MixerScroll {{ border: 0; padding: 0; background: {C['panel']}; }}
QFrame#ChannelStrip {{ border: 0; border-right: 1px solid {C['border']}; border-radius: 0; background: #3a3a3c; }}
QFrame#ChannelStrip[selected="true"] {{ background: #505055; }}
QFrame#ChannelStrip QLabel {{ background: transparent; }}
QPushButton#Slot {{
    font-family: {ui_font}; font-size: 7.5pt; padding: 0 3px; border-radius: 3px; border: 1px solid #222224; background: #2c2c2e;
    color: {C['text_dim']};
}}
QPushButton#Slot:hover {{ border-color: #77777c; }}
QPushButton#Slot[role="insert"] {{ background: {C['insert']}; color: white; }}
QPushButton#Slot[role="instrument"] {{ background: #35894a; color: white; }}
QPushButton#Slot[role="bypass"] {{ background: #55555a; color: #b5b5ba; }}
QPushButton#Slot[role="send"] {{ background: #5b5b60; color: white; }}
QPushButton#Slot[role="output"] {{ background: #4c4c50; color: {C['text']}; }}
QPushButton#Slot[role="read"] {{ background: {C['read']}; color: white; }}
QPushButton#Slot[role="write"] {{ background: #c0762a; color: white; }}
QLabel#StripValue {{
    background: #171719; color: {C['text']}; border: 1px solid #0c0c0d; border-radius: 3px; font-family: {ui_font}; font-size: 7.5pt;
    padding: 1px;
}}
QLabel#StripValue[clip="true"] {{ background: #c5362f; color: white; }}
QLabel#StripCaption {{ color: {C['text_dim']}; font-family: {ui_font}; font-size: 7pt; background: transparent; }}
QLabel[knob="true"] {{ color: {C['text_dim']}; font-family: {ui_font}; font-size: 8pt; background: transparent; }}
QLabel[knobValue="true"] {{ color: {C['text']}; font-family: {ui_font}; font-size: 8pt; background: transparent; }}
QPushButton#StripMute, QPushButton#StripSolo, QPushButton#StripRecord {{
    padding: 1px 0; border-radius: 3px; font-family: {ui_font}; font-size: 8pt; font-weight: 600; min-width: 20px;
}}
QPushButton#StripMute:checked {{ background: {C['mute']}; color: #08141c; }}
QPushButton#StripSolo:checked {{ background: {C['solo']}; color: #201800; }}
QPushButton#StripRecord:checked {{ background: {C['record']}; color: white; }}
QFrame#PluginHeader {{ background: #2a2a2c; border-bottom: 1px solid {C['border']}; }}
QFrame#PluginBody, QWidget#PluginBody {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #454549, stop:1 #343437); }}
QPushButton#PowerButton {{ border-radius: 10px; min-width: 20px; max-width: 20px; min-height: 20px; max-height: 20px; padding: 0; }}
QPushButton#PowerButton:checked {{ background: {C['accent']}; }}
QFrame#LocalMenu {{ background: #3f3f42; border-bottom: 1px solid {C['border']}; }}
QFrame#LocalMenu QToolButton[menu="true"] {{ background: transparent; border-color: transparent; padding: 3px 8px; }}
QFrame#LocalMenu[tracks="true"] QToolButton {{ padding: 3px 4px; }}
QFrame#LocalMenu[tracks="true"] QToolButton[menu="true"] {{ padding: 3px 2px; }}
QFrame#LocalMenu[tracks="true"] QComboBox {{ padding-right: 2px; }}
QFrame#LocalMenu QToolButton[menu="true"]:hover {{ background: #55555a; }}
QFrame#LocalMenu QToolButton::menu-indicator {{ image: none; width: 0; }}
QFrame#LocalMenu QLabel {{ background: transparent; }}
QFrame#LocalMenu QPushButton, QFrame#LocalMenu QComboBox {{ padding-top: 2px; padding-bottom: 2px; }}
QToolButton#Disclosure {{
    background: #3f3f42; border: 0; border-radius: 0; border-top: 1px solid {C['border']}; padding: 4px 8px;
    font-weight: 600; text-align: left;
}}
QLabel#PluginFooter {{ background: #2a2a2c; color: {C['text_dim']}; padding: 3px; border-top: 1px solid {C['border']}; }}
QFrame#KnobGroup {{ background: rgba(0, 0, 0, 45); border: 1px solid rgba(0, 0, 0, 90); border-radius: 7px; }}
QLabel[knobGroup="true"] {{ color: {C['text']}; font-family: {ui_font}; font-size: 8pt; font-weight: 600; background: transparent; }}
QFrame#PluginHeader QLabel, QFrame#KnobGroup QCheckBox {{ background: transparent; }}
QComboBox#BandShape {{ font-family: {ui_font}; font-size: 7.5pt; padding: 3px 2px; min-width: 70px; }}
QComboBox#BandShape::drop-down {{ width: 0; border: 0; }}
QPushButton#ModelButton {{ padding: 3px 12px; min-width: 54px; }}
QPushButton#ModelButton:checked {{ background: {C['accent']}; color: white; }}
QPushButton#BandButton {{ padding: 2px 6px; min-width: 22px; }}
QScrollArea#SmartScroll {{ border: 0; }}
QWidget#InspectorBody {{ background: {C['panel']}; }}
QFrame#PianoRoll, QFrame#StepSequencer, QFrame#SmartControls {{ background: {C['content']}; border: 0; }}
QHeaderView::section {{
    background: {C['panel']}; color: {C['text_dim']}; border: 0; border-right: 1px solid {C['border']}; padding: 3px 6px;
}}
QTreeView {{ background: {C['content']}; border: 1px solid {C['border']}; }}
QTreeWidget::item:selected, QTreeView::item:selected {{ background: {C['accent']}; color: white; }}

/* ---------- tabs ---------- */
QTabWidget::pane {{ border: 0; }}
QTabWidget#Workspaces::pane {{ border: 0; }}
QTabBar {{ background: transparent; qproperty-drawBase: 0; }}
QTabWidget#BrowserTabs QTabBar::tab {{ padding: 5px 9px; }}
QTabBar::tab {{
    background: transparent; color: {C['text_dim']}; padding: 5px 12px; margin-right: 2px;
    border: 0; border-bottom: 2px solid transparent;
}}
QTabBar::tab:hover {{ color: {C['text']}; }}
QTabBar::tab:selected {{ color: {C['text']}; border-bottom-color: {C['accent']}; }}

/* ---------- start page and tour ---------- */
QWidget#StartPage, QWidget#StartPage > QWidget {{ background: {C['content']}; }}
QWidget#StartPage QLabel {{ background: transparent; }}
QLabel#StartHeading {{ font-size: 11pt; font-weight: 600; background: transparent; }}
QToolButton#StartTile {{ background: {C['panel']}; border: 1px solid {C['line']}; border-radius: 6px; padding: 6px 2px; }}
QToolButton#StartTile:hover {{ background: {C['raised']}; border-color: {C['accent']}; }}
QPushButton#StartLink {{ background: transparent; border: 0; border-radius: 4px; padding: 5px 8px; text-align: left; }}
QPushButton#StartLink:hover {{ background: {C['raised']}; }}
QFrame#TourCard {{ background: {C['header']}; border: 1px solid {C['accent']}; border-radius: 8px; }}
QFrame#TourCard QLabel {{ background: transparent; }}
QFrame#TourFrame {{ background: transparent; border: 2px solid {C['cycle']}; border-radius: 6px; }}

/* ---------- misc ---------- */
QSplitter::handle {{ background: {C['border']}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 3px; }}
QStatusBar {{ background: {C['panel']}; border-top: 1px solid {C['border']}; color: {C['text_dim']}; }}
QStatusBar::item {{ border: 0; }}
QScrollBar:horizontal {{ height: 10px; background: {C['content']}; margin: 0; }}
QScrollBar:vertical {{ width: 10px; background: {C['content']}; margin: 0; }}
QScrollBar::handle {{ background: #5c5c60; border-radius: 4px; min-width: 24px; min-height: 24px; margin: 2px; }}
QScrollBar::handle:hover {{ background: #77777c; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    width: 0; height: 0; background: none;
}}
QDialog {{ background: {C['panel']}; }}
"""


DARK_THEME = build_dark_theme()
