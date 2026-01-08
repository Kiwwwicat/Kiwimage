import sys
import os
import json
import webbrowser
import shutil
import winreg
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLabel, QScrollArea, QFrame, QSlider, QFileDialog,
    QSystemTrayIcon, QMenu, QAction, QDialog, QSpinBox, QMessageBox,
    QGraphicsDropShadowEffect, QSizePolicy
)
from PyQt5.QtCore import Qt, QPoint, QSize, QSettings, pyqtSignal, QRectF, QSharedMemory
from PyQt5.QtGui import QPixmap, QIcon, QImage, QPainter, QColor, QFont, QFontDatabase, QPen, QBrush, QPainterPath, QMovie
from PyQt5.QtSvg import QSvgRenderer, QSvgWidget

# Get base path for assets
if getattr(sys, 'frozen', False):
    # PyInstaller onefile mode extracts to _MEIPASS temp directory
    BASE_DIR = sys._MEIPASS
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

ASSETS_DIR = os.path.join(BASE_DIR, 'assets')
FONTS_DIR = os.path.join(ASSETS_DIR, 'fonts')
ICONS_DIR = os.path.join(ASSETS_DIR, 'icons')
APP_ICON_DIR = os.path.join(BASE_DIR, 'icons')
APP_ICON_PATH = os.path.join(APP_ICON_DIR, 'Kiwimage_main_icon.png')

# Config path
CONFIG_DIR = os.path.join(os.path.expanduser('~'), '.kiwimage')
CONFIG_FILE = os.path.join(CONFIG_DIR, 'config.json')

# Global font family name
FONT_FAMILY = "Pretendard"

def load_fonts():
    """Load Pretendard fonts"""
    font_files = [
        os.path.join(FONTS_DIR, 'Pretendard-Medium.otf'),
        os.path.join(FONTS_DIR, 'Pretendard-Bold.otf'),
    ]

    # Also check in parent Kiwimage directory
    alt_font_dir = os.path.join(os.path.dirname(BASE_DIR), 'Kiwimage')
    alt_fonts = [
        os.path.join(alt_font_dir, 'Pretendard-Medium.otf'),
        os.path.join(alt_font_dir, 'Pretendard-Bold.otf'),
    ]

    for font_path in font_files + alt_fonts:
        if os.path.exists(font_path):
            font_id = QFontDatabase.addApplicationFont(font_path)
            if font_id >= 0:
                families = QFontDatabase.applicationFontFamilies(font_id)
                if families:
                    global FONT_FAMILY
                    FONT_FAMILY = families[0]

def get_icon_path(name):
    """Get icon path"""
    return os.path.join(ICONS_DIR, f'{name}.svg')

def load_config():
    """Load configuration from file"""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            pass
    return {'images': [], 'autoStart': False}

def save_config(config):
    """Save configuration to file"""
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=2, ensure_ascii=False)


class OverlayWindow(QWidget):
    """Transparent overlay window for displaying image"""
    position_changed = pyqtSignal(str, int, int)
    disable_requested = pyqtSignal(str)  # Signal to disable this overlay

    def __init__(self, image_data, parent=None):
        super().__init__(parent)
        self.image_data = image_data
        self.image_id = image_data['id']
        self.dragging = False
        self.drag_start = QPoint()
        self.movie = None  # For GIF animation
        self.gif_label = None  # QLabel for GIF display
        self.pixmap = QPixmap()

        # Window flags for transparent overlay
        flags = Qt.FramelessWindowHint | Qt.Tool
        position = image_data.get('position', 'bottom')
        if position == 'top':
            flags |= Qt.WindowStaysOnTopHint
        elif position == 'bottom':
            flags |= Qt.WindowStaysOnBottomHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground)

        # Load and display image
        self.load_image()

        # Set position
        x = image_data.get('x')
        y = image_data.get('y')
        if x is not None and y is not None:
            self.move(x, y)
        else:
            # Center on screen
            screen = QApplication.primaryScreen().geometry()
            self.move(
                (screen.width() - self.width()) // 2,
                (screen.height() - self.height()) // 2
            )

    def load_image(self):
        """Load and scale the image (supports static images and animated GIFs)"""
        path = self.image_data.get('path', '')
        scale = self.image_data.get('scale', 100) / 100.0

        if os.path.exists(path):
            # Check if it's a GIF
            is_gif = path.lower().endswith('.gif')

            if is_gif:
                # Use QMovie for animated GIFs
                self.movie = QMovie(path)
                if self.movie.isValid():
                    # Get original size from first frame
                    self.movie.jumpToFrame(0)
                    original_size = self.movie.currentImage().size()
                    new_width = int(original_size.width() * scale)
                    new_height = int(original_size.height() * scale)

                    # Set scaled size
                    self.movie.setScaledSize(QSize(new_width, new_height))

                    # Create label to display movie
                    self.gif_label = QLabel(self)
                    self.gif_label.setMovie(self.movie)
                    self.gif_label.setFixedSize(new_width, new_height)
                    self.gif_label.setAttribute(Qt.WA_TranslucentBackground)
                    self.gif_label.setStyleSheet("background: transparent;")

                    self.setFixedSize(new_width, new_height)
                    self.movie.start()
                else:
                    self.movie = None
                    self.pixmap = QPixmap()
            else:
                # Use QPixmap for static images
                pixmap = QPixmap(path)
                if not pixmap.isNull():
                    new_width = int(pixmap.width() * scale)
                    new_height = int(pixmap.height() * scale)
                    self.pixmap = pixmap.scaled(
                        new_width, new_height,
                        Qt.KeepAspectRatio,
                        Qt.SmoothTransformation
                    )
                    self.setFixedSize(self.pixmap.size())
                else:
                    self.pixmap = QPixmap()

    def paintEvent(self, event):
        """Paint the image (only for non-GIF images)"""
        if self.movie is None:  # GIF uses QLabel, not paintEvent
            painter = QPainter(self)
            if not self.pixmap.isNull():
                painter.drawPixmap(0, 0, self.pixmap)

    def mousePressEvent(self, event):
        """Start dragging"""
        if event.button() == Qt.LeftButton:
            self.dragging = True
            self.drag_start = event.globalPos() - self.pos()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()

    def mouseMoveEvent(self, event):
        """Handle dragging"""
        if self.dragging:
            self.move(event.globalPos() - self.drag_start)
            event.accept()

    def mouseReleaseEvent(self, event):
        """End dragging and save position"""
        if event.button() == Qt.LeftButton and self.dragging:
            self.dragging = False
            self.setCursor(Qt.OpenHandCursor)
            # Emit signal to save position
            pos = self.pos()
            self.position_changed.emit(self.image_id, pos.x(), pos.y())
            event.accept()

    def enterEvent(self, event):
        """Mouse enters window"""
        self.setCursor(Qt.OpenHandCursor)

    def leaveEvent(self, event):
        """Mouse leaves window"""
        self.setCursor(Qt.ArrowCursor)

    def contextMenuEvent(self, event):
        """Show context menu on right-click"""
        from PyQt5.QtWidgets import QMenu, QAction
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background: white;
                border: 1px solid #D0D0D5;
                border-radius: 8px;
                padding: 4px;
            }
            QMenu::item {
                padding: 8px 16px;
                color: #6F6C78;
            }
            QMenu::item:selected {
                background: #F0F1F5;
                color: #413D56;
            }
        """)
        disable_action = QAction("이미지 비활성화", self)
        disable_action.triggered.connect(lambda: self.disable_requested.emit(self.image_id))
        menu.addAction(disable_action)
        menu.exec_(event.globalPos())

    def update_position_mode(self, position):
        """Update whether window stays on top or bottom"""
        flags = Qt.FramelessWindowHint | Qt.Tool
        if position == 'top':
            flags |= Qt.WindowStaysOnTopHint
        elif position == 'bottom':
            flags |= Qt.WindowStaysOnBottomHint

        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.show()

    def cleanup(self):
        """Stop movie and clean up resources before deletion"""
        if self.movie is not None:
            self.movie.stop()
            self.movie = None
        if self.gif_label is not None:
            self.gif_label.deleteLater()
            self.gif_label = None


class ToggleSwitch(QWidget):
    """Custom toggle switch widget matching Figma design (33x17)"""
    toggled = pyqtSignal(bool)

    def __init__(self, checked=True, parent=None):
        super().__init__(parent)
        self._checked = checked
        self.setFixedSize(33, 17)  # Figma: 33x17
        self.setCursor(Qt.PointingHandCursor)

    def isChecked(self):
        return self._checked

    def setChecked(self, checked):
        self._checked = checked
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Background pill (Figma: #6F6C78 when ON, #A19FA9 when OFF)
        if self._checked:
            painter.setBrush(QBrush(QColor("#6F6C78")))
        else:
            painter.setBrush(QBrush(QColor("#A19FA9")))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(0, 0, 33, 17, 8, 8)

        # White circle indicator (13x13)
        painter.setBrush(QBrush(QColor("white")))
        if self._checked:
            painter.drawEllipse(18, 2, 13, 13)
        else:
            painter.drawEllipse(2, 2, 13, 13)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._checked = not self._checked
            self.update()
            self.toggled.emit(self._checked)
            event.accept()


class SvgButton(QPushButton):
    """Button with SVG icon"""
    def __init__(self, svg_path=None, size=28, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        if svg_path and os.path.exists(svg_path):
            icon = QIcon(svg_path)
            self.setIcon(icon)
            self.setIconSize(QSize(size, size))


class ImageCard(QFrame):
    """Widget for displaying image info and controls"""
    delete_requested = pyqtSignal(str)
    toggle_requested = pyqtSignal(str, bool)
    position_changed = pyqtSignal(str, str)
    scale_changed = pyqtSignal(str, int)
    image_changed = pyqtSignal(str, str, str, int, int)  # id, path, name, width, height

    def __init__(self, image_data, index, parent=None):
        super().__init__(parent)
        self.image_data = image_data
        self.image_id = image_data['id']
        self.setup_ui(index)

    def setup_ui(self, index):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 24)
        layout.setSpacing(20)  # Figma: gap 20px

        # Index number - Figma: 20px Medium, #413D56
        index_label = QLabel(str(index))
        index_label.setFont(QFont(FONT_FAMILY, 20, QFont.Medium))
        index_label.setStyleSheet("color: #413D56; min-width: 16px; max-width: 16px;")
        index_label.setAlignment(Qt.AlignTop)
        layout.addWidget(index_label)

        # Thumbnail frame - square 150x150, #F0F1F5 background, border-radius 10px
        thumb_frame = QFrame()
        thumb_frame.setFixedSize(150, 150)
        thumb_frame.setStyleSheet("""
            QFrame {
                background: #F0F1F5;
                border-radius: 10px;
            }
        """)
        thumb_layout = QVBoxLayout(thumb_frame)
        thumb_layout.setContentsMargins(10, 10, 10, 8)
        thumb_layout.setSpacing(8)

        # Thumbnail image - square
        self.thumb_label = QLabel()
        self.thumb_label.setFixedSize(130, 100)
        self.thumb_label.setAlignment(Qt.AlignCenter)
        self.thumb_label.setStyleSheet("background: transparent;")
        if os.path.exists(self.image_data.get('path', '')):
            pixmap = QPixmap(self.image_data['path'])
            if not pixmap.isNull():
                pixmap = pixmap.scaled(130, 100, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.thumb_label.setPixmap(pixmap)
        thumb_layout.addWidget(self.thumb_label, alignment=Qt.AlignCenter)

        # Thumbnail buttons row
        thumb_btns = QHBoxLayout()
        thumb_btns.setSpacing(4)

        # Image icon button - click to change image (Figma: 63x24, border #A19FA9)
        img_btn = QPushButton()
        img_btn.setFixedSize(63, 24)
        img_btn_path = get_icon_path('image-btn')
        if os.path.exists(img_btn_path):
            img_btn.setIcon(QIcon(img_btn_path))
            img_btn.setIconSize(QSize(63, 24))
        img_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: 1px solid #A19FA9;
                border-radius: 8px;
            }
            QPushButton:hover {
                background: #F8F8FA;
            }
        """)
        img_btn.setCursor(Qt.PointingHandCursor)
        img_btn.clicked.connect(self.on_image_change)
        thumb_btns.addWidget(img_btn)

        # Scale button with zoom icon (Figma: 63x24, border #A19FA9)
        scale_btn = QPushButton(f" {self.image_data.get('scale', 100)}%")
        scale_btn.setFixedSize(63, 24)
        zoom_icon_path = get_icon_path('zoom-icon')
        if os.path.exists(zoom_icon_path):
            scale_btn.setIcon(QIcon(zoom_icon_path))
            scale_btn.setIconSize(QSize(12, 12))
        scale_btn.setFont(QFont(FONT_FAMILY, 10, QFont.Medium))
        scale_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: 1px solid #A19FA9;
                border-radius: 8px;
                color: #6F6C78;
                text-align: left;
                padding-left: 4px;
            }
            QPushButton:hover {
                background: #F8F8FA;
            }
        """)
        scale_btn.clicked.connect(self.on_scale_click)
        thumb_btns.addWidget(scale_btn)
        self.scale_btn = scale_btn

        thumb_layout.addLayout(thumb_btns)
        layout.addWidget(thumb_frame)

        # Details section - fixed height to match thumbnail (150px)
        details_widget = QWidget()
        details_widget.setFixedHeight(150)
        details = QVBoxLayout(details_widget)
        details.setContentsMargins(0, 0, 0, 0)
        details.setSpacing(0)

        # Top section: name, size, toggle (aligned to top)
        top_section = QVBoxLayout()
        top_section.setSpacing(4)

        # First row: name and toggle
        top_row = QHBoxLayout()
        self.name_label = QLabel()
        self.name_label.setFont(QFont(FONT_FAMILY, 16, QFont.Medium))
        self.name_label.setStyleSheet("color: #413D56;")
        self.name_label.setFixedWidth(180)
        # Elide long text with ellipsis
        from PyQt5.QtGui import QFontMetrics
        font_metrics = QFontMetrics(self.name_label.font())
        elided_name = font_metrics.elidedText(self.image_data.get('name', 'Unknown'), Qt.ElideRight, 180)
        self.name_label.setText(elided_name)
        top_row.addWidget(self.name_label)
        top_row.addStretch()

        # ON/OFF Toggle
        toggle_widget = QWidget()
        toggle_layout = QHBoxLayout(toggle_widget)
        toggle_layout.setContentsMargins(0, 0, 0, 0)
        toggle_layout.setSpacing(8)

        self.toggle_label = QLabel("ON" if self.image_data.get('enabled', True) else "OFF")
        self.toggle_label.setFont(QFont(FONT_FAMILY, 13, QFont.Bold))
        self.toggle_label.setStyleSheet(f"color: {'#6F6C78' if self.image_data.get('enabled', True) else '#A19FA9'};")
        toggle_layout.addWidget(self.toggle_label)

        self.toggle_switch = ToggleSwitch(self.image_data.get('enabled', True))
        self.toggle_switch.toggled.connect(self.on_toggle)
        toggle_layout.addWidget(self.toggle_switch)

        top_row.addWidget(toggle_widget)
        top_section.addLayout(top_row)

        # Size label
        self.size_label = QLabel(f"{self.image_data.get('width', '?')} × {self.image_data.get('height', '?')}px")
        self.size_label.setFont(QFont(FONT_FAMILY, 12, QFont.Medium))
        self.size_label.setStyleSheet("color: #A19FA9;")
        top_section.addWidget(self.size_label)

        details.addLayout(top_section)

        # Middle stretch
        details.addStretch()

        # Position row (middle area)
        pos_row = QHBoxLayout()
        pos_row.setSpacing(16)

        pos_label = QLabel("위치:")
        pos_label.setFont(QFont(FONT_FAMILY, 12, QFont.Bold))
        pos_label.setStyleSheet("color: #6F6C78;")
        pos_row.addWidget(pos_label)

        pos_btns = QHBoxLayout()
        pos_btns.setSpacing(6)

        self.bottom_btn = QPushButton("배경화면에 고정")
        self.top_btn = QPushButton("최상단에 고정")

        current_pos = self.image_data.get('position', 'bottom')
        for btn, pos in [(self.bottom_btn, 'bottom'), (self.top_btn, 'top')]:
            btn.setFixedHeight(24)
            btn.setFont(QFont(FONT_FAMILY, 10, QFont.Bold))
            is_active = current_pos == pos
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: {'#6F6C78' if is_active else 'transparent'};
                    border: {'none' if is_active else '1px solid #6F6C78'};
                    border-radius: 4px;
                    color: {'white' if is_active else '#6F6C78'};
                    padding: 0 12px;
                }}
                QPushButton:hover {{
                    background: {'#5f5c66' if is_active else '#F0F1F5'};
                }}
            """)
            btn.clicked.connect(lambda checked, p=pos: self.on_position_change(p))
            pos_btns.addWidget(btn)

        pos_row.addLayout(pos_btns)
        pos_row.addStretch()
        details.addLayout(pos_row)

        # Bottom stretch
        details.addStretch()

        # Delete button (aligned to bottom)
        delete_btn = QPushButton("  이미지 삭제")
        delete_btn.setFixedHeight(28)
        trash_icon_path = get_icon_path('trash-icon')
        if os.path.exists(trash_icon_path):
            delete_btn.setIcon(QIcon(trash_icon_path))
            delete_btn.setIconSize(QSize(13, 13))
        delete_btn.setFont(QFont(FONT_FAMILY, 12, QFont.DemiBold))
        delete_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: 1px solid #A19FA9;
                border-radius: 8px;
                color: #A19FA9;
            }
            QPushButton:hover {
                border-color: #D56074;
                color: #D56074;
            }
        """)
        delete_btn.clicked.connect(lambda: self.delete_requested.emit(self.image_id))
        details.addWidget(delete_btn)

        layout.addWidget(details_widget, 1)

    def on_toggle(self, enabled):
        print(f"[DEBUG] ImageCard.on_toggle called: image_id={self.image_id}, enabled={enabled}")
        self.toggle_label.setText("ON" if enabled else "OFF")
        self.toggle_label.setStyleSheet(f"color: {'#6F6C78' if enabled else '#A19FA9'};")
        self.toggle_requested.emit(self.image_id, enabled)
        print(f"[DEBUG] toggle_requested signal emitted")

    def on_position_change(self, position):
        for btn, pos in [(self.bottom_btn, 'bottom'), (self.top_btn, 'top')]:
            is_active = position == pos
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: {'#6F6C78' if is_active else 'transparent'};
                    border: {'none' if is_active else '1px solid #6F6C78'};
                    border-radius: 4px;
                    color: {'white' if is_active else '#6F6C78'};
                    padding: 0 12px;
                }}
                QPushButton:hover {{
                    background: {'#5f5c66' if is_active else '#F0F1F5'};
                }}
            """)
        self.position_changed.emit(self.image_id, position)

    def on_scale_click(self):
        dialog = ScaleDialog(self.image_data.get('scale', 100), self)
        if dialog.exec_() == QDialog.Accepted:
            scale = dialog.get_scale()
            self.scale_btn.setText(f" {scale}%")
            self.scale_changed.emit(self.image_id, scale)

    def on_image_change(self):
        """Open file dialog to change image"""
        path, _ = QFileDialog.getOpenFileName(
            self,
            "이미지 선택",
            "",
            "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)"
        )

        if path:
            # Get image dimensions using QImage
            img = QImage(path)
            if not img.isNull():
                width, height = img.width(), img.height()
            else:
                width, height = 200, 200

            name = os.path.basename(path)

            # Update UI
            pixmap = QPixmap(path)
            if not pixmap.isNull():
                pixmap = pixmap.scaled(130, 87, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.thumb_label.setPixmap(pixmap)

            self.name_label.setText(name)
            self.size_label.setText(f"{width} × {height}px")

            # Emit signal to update config
            self.image_changed.emit(self.image_id, path, name, width, height)


class ScaleDialog(QDialog):
    """Dialog for setting image scale"""
    def __init__(self, current_scale, parent=None):
        super().__init__(parent)
        self.setWindowTitle("배율 설정")
        self.setFixedSize(320, 220)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)

        # Main container with rounded corners
        container = QWidget(self)
        container.setStyleSheet("background: white; border-radius: 20px; border: 1px solid #827F8D;")
        container.setGeometry(0, 0, 320, 220)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        # Title
        title = QLabel("배율 설정")
        title.setFont(QFont(FONT_FAMILY, 16, QFont.Bold))
        title.setStyleSheet("color: #413D56;")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        # Spin box
        spin_layout = QHBoxLayout()
        spin_layout.addStretch()
        self.spin = QSpinBox()
        self.spin.setRange(10, 1000)
        self.spin.setValue(current_scale)
        self.spin.setSuffix("%")
        self.spin.setFixedWidth(120)
        self.spin.setFont(QFont(FONT_FAMILY, 14))
        self.spin.setStyleSheet("""
            QSpinBox {
                padding: 8px 12px;
                border: 1px solid #D0D0D5;
                border-radius: 8px;
                background: white;
            }
        """)
        spin_layout.addWidget(self.spin)
        spin_layout.addStretch()
        layout.addLayout(spin_layout)

        # Preset buttons
        presets = QHBoxLayout()
        presets.setSpacing(6)
        for scale in [50, 100, 150, 200, 300, 500]:
            btn = QPushButton(f"{scale}%")
            btn.setFixedHeight(32)
            btn.setFont(QFont(FONT_FAMILY, 11, QFont.Bold))
            btn.setStyleSheet("""
                QPushButton {
                    background: white;
                    border: 1px solid #D0D0D5;
                    border-radius: 8px;
                    color: #6F6C78;
                    padding: 0 8px;
                }
                QPushButton:hover {
                    background: #F0F1F5;
                }
            """)
            btn.clicked.connect(lambda checked, s=scale: self.spin.setValue(s))
            presets.addWidget(btn)
        layout.addLayout(presets)

        layout.addSpacing(8)

        # OK button
        ok_btn = QPushButton("확인")
        ok_btn.setFixedHeight(40)
        ok_btn.setFont(QFont(FONT_FAMILY, 13, QFont.Bold))
        ok_btn.setStyleSheet("""
            QPushButton {
                background: #6F6C78;
                border: none;
                border-radius: 10px;
                color: white;
            }
            QPushButton:hover {
                background: #5f5c66;
            }
        """)
        ok_btn.clicked.connect(self.accept)
        layout.addWidget(ok_btn)

    def get_scale(self):
        return self.spin.value()


class CreditDialog(QDialog):
    """Credit dialog matching Figma design"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Credit")
        self.setFixedSize(331, 496)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)

        # Main container with rounded corners - only outer border
        container = QWidget(self)
        container.setStyleSheet("""
            QWidget {
                background: white;
                border-radius: 20px;
                border: 1px solid #827F8D;
            }
            QLabel {
                border: none;
                background: transparent;
            }
            QSvgWidget {
                border: none;
                background: transparent;
            }
        """)
        container.setGeometry(0, 0, 331, 496)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(20, 16, 20, 20)
        layout.setSpacing(0)

        # Close button
        close_row = QHBoxLayout()
        close_row.addStretch()
        close_btn = QPushButton("×")
        close_btn.setFixedSize(24, 24)
        close_btn.setFont(QFont(FONT_FAMILY, 18))
        close_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                color: #A19FA9;
            }
            QPushButton:hover {
                color: #6F6C78;
            }
        """)
        close_btn.clicked.connect(self.close)
        close_row.addWidget(close_btn)
        layout.addLayout(close_row)

        # Logo - SVG from assets (ratio 194:62 = 3.13:1)
        logo_container = QHBoxLayout()
        logo_container.addStretch()
        logo_path = get_icon_path('logo')
        if os.path.exists(logo_path):
            logo = QSvgWidget(logo_path)
            logo.setFixedSize(140, 45)
        else:
            logo = QLabel("Kiwimage")
            logo.setFont(QFont("Caveat", 36, QFont.Medium))
            logo.setStyleSheet("color: #6F6C78; font-style: italic; border: none;")
        logo_container.addWidget(logo)
        logo_container.addStretch()
        layout.addLayout(logo_container)
        layout.addSpacing(10)

        # Version info
        version = QLabel("Version 1.0.0\nRelease 2026.01.09")
        version.setFont(QFont(FONT_FAMILY, 12, QFont.Bold))
        version.setStyleSheet("color: #6F6C78; border: none;")
        version.setAlignment(Qt.AlignCenter)
        layout.addWidget(version)
        layout.addSpacing(8)

        # Made by
        made_by = QLabel("made by 키위캣(@kiwwwicat)")
        made_by.setFont(QFont(FONT_FAMILY, 12, QFont.Bold))
        made_by.setStyleSheet("color: #6F6C78; border: none;")
        made_by.setAlignment(Qt.AlignCenter)
        layout.addWidget(made_by)
        layout.addSpacing(8)

        # Used Tools
        tools_title = QLabel("Used Tools")
        tools_title.setFont(QFont(FONT_FAMILY, 12, QFont.Bold))
        tools_title.setStyleSheet("color: #6F6C78; border: none;")
        tools_title.setAlignment(Qt.AlignCenter)
        layout.addWidget(tools_title)

        tools = QLabel("Claude")
        tools.setFont(QFont(FONT_FAMILY, 12))
        tools.setStyleSheet("color: #6F6C78; border: none;")
        tools.setAlignment(Qt.AlignCenter)
        layout.addWidget(tools)
        layout.addSpacing(8)

        # UI credit
        ui_title = QLabel("UI")
        ui_title.setFont(QFont(FONT_FAMILY, 12, QFont.Bold))
        ui_title.setStyleSheet("color: #6F6C78; border: none;")
        ui_title.setAlignment(Qt.AlignCenter)
        layout.addWidget(ui_title)

        ui_credit = QLabel("냐하(@nyahyanyahya)")
        ui_credit.setFont(QFont(FONT_FAMILY, 12))
        ui_credit.setStyleSheet("color: #6F6C78; border: none;")
        ui_credit.setAlignment(Qt.AlignCenter)
        layout.addWidget(ui_credit)
        layout.addSpacing(8)

        # Contact
        contact_title = QLabel("Contact")
        contact_title.setFont(QFont(FONT_FAMILY, 12, QFont.Bold))
        contact_title.setStyleSheet("color: #6F6C78; border: none;")
        contact_title.setAlignment(Qt.AlignCenter)
        layout.addWidget(contact_title)

        contact = QLabel("Twitter(X): @kiwwwicat\nEmail: kiwwwicat@naver.com")
        contact.setFont(QFont(FONT_FAMILY, 12))
        contact.setStyleSheet("color: #6F6C78; border: none;")
        contact.setAlignment(Qt.AlignCenter)
        layout.addWidget(contact)
        layout.addSpacing(8)

        # Copyright
        copyright_label = QLabel("© 2026 Kiwicat. All rights reserved.")
        copyright_label.setFont(QFont(FONT_FAMILY, 11))
        copyright_label.setStyleSheet("color: #A19FA9; border: none;")
        copyright_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(copyright_label)

        layout.addStretch()


class HelpDialog(QDialog):
    """Help dialog matching Figma design"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Help")
        self.setFixedSize(502, 254)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)

        # Main container with rounded corners - only outer border
        container = QWidget(self)
        container.setObjectName("helpContainer")
        container.setStyleSheet("""
            QWidget#helpContainer {
                background: white;
                border-radius: 20px;
                border: 1px solid #827F8D;
            }
            QLabel {
                border: none;
                background: transparent;
            }
            QSvgWidget {
                border: none;
                background: transparent;
            }
        """)
        container.setGeometry(0, 0, 502, 254)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(8)

        # Close button
        close_row = QHBoxLayout()
        close_row.addStretch()
        close_btn = QPushButton("×")
        close_btn.setFixedSize(24, 24)
        close_btn.setFont(QFont(FONT_FAMILY, 18))
        close_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                color: #A19FA9;
            }
            QPushButton:hover {
                color: #6F6C78;
            }
        """)
        close_btn.clicked.connect(self.close)
        close_row.addWidget(close_btn)
        layout.addLayout(close_row)

        # Title - "How to use Kiwimage" SVG from Figma
        title_row = QHBoxLayout()
        title_row.addStretch()
        title_svg_path = get_icon_path('how-to-use-title')
        if os.path.exists(title_svg_path):
            title_svg = QSvgWidget(title_svg_path)
            title_svg.setFixedSize(280, 44)
        else:
            title_svg = QLabel("How to use Kiwimage")
            title_svg.setFont(QFont("Caveat", 24, QFont.Medium))
            title_svg.setStyleSheet("color: #6F6C78; border: none;")
        title_row.addWidget(title_svg)
        title_row.addStretch()
        layout.addLayout(title_row)
        layout.addSpacing(10)

        # Description box - Figma: rounded gray background, no border
        desc_frame = QFrame()
        desc_frame.setStyleSheet("""
            QFrame {
                background: #F0F1F5;
                border-radius: 16px;
                border: none;
            }
        """)
        desc_layout = QVBoxLayout(desc_frame)
        desc_layout.setContentsMargins(24, 28, 24, 28)

        desc = QLabel("이미지를 배경화면 위에 스티커처럼 표시할 수 있는 어플리케이션입니다. 이미지 위치를 바탕화면에 고정할 수도, 최상단으로 고정할 수도 있습니다.")
        desc.setFont(QFont(FONT_FAMILY, 11))
        desc.setStyleSheet("color: #6F6C78; border: none; background: transparent;")
        desc.setAlignment(Qt.AlignCenter)
        desc.setWordWrap(True)
        desc_layout.addWidget(desc)
        layout.addWidget(desc_frame)

        layout.addSpacing(8)

        # Link - Figma: underlined text
        link_btn = QPushButton("포스타입에서 자세한 설명글 보기(링크로 이동)")
        link_btn.setFont(QFont(FONT_FAMILY, 13))
        link_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                color: #413D56;
                text-decoration: underline;
            }
            QPushButton:hover {
                color: #6F6C78;
            }
        """)
        link_btn.setCursor(Qt.PointingHandCursor)
        link_btn.clicked.connect(lambda: webbrowser.open("https://www.postype.com"))
        layout.addWidget(link_btn, alignment=Qt.AlignCenter)

        layout.addStretch()


class MainWindow(QMainWindow):
    """Main settings window"""
    def __init__(self):
        super().__init__()
        self.config = load_config()
        self.overlays = {}  # image_id -> OverlayWindow

        self.setup_ui()
        self.setup_tray()
        self.create_overlays()

    def setup_ui(self):
        self.setWindowTitle("Kiwimage")
        self.setFixedSize(550, 866)  # Figma: 550x866
        self.setStyleSheet("background: #F0F1F5;")

        # Set window icon
        if os.path.exists(APP_ICON_PATH):
            self.setWindowIcon(QIcon(APP_ICON_PATH))

        central = QWidget()
        self.setCentralWidget(central)

        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Header section with its own margins
        header_container = QWidget()
        header_container.setStyleSheet("background: #F0F1F5;")
        header = QVBoxLayout(header_container)
        header.setContentsMargins(20, 32, 20, 24)
        header.setSpacing(20)

        # Top bar - Figma header-bar.svg (510x66) with clickable buttons overlay
        top_bar_widget = QWidget()
        top_bar_widget.setFixedSize(510, 66)

        # Header bar SVG as background
        header_bar_path = get_icon_path('header-bar')
        if os.path.exists(header_bar_path):
            header_svg = QSvgWidget(header_bar_path)
            header_svg.setFixedSize(510, 66)
            header_svg.setParent(top_bar_widget)
            header_svg.move(0, 0)

        # Info/Credit button - positioned over left button in SVG
        credit_btn = QPushButton()
        credit_btn.setFixedSize(36, 36)
        credit_btn.setStyleSheet("background: transparent; border: none;")
        credit_btn.setCursor(Qt.PointingHandCursor)
        credit_btn.clicked.connect(self.show_credit)
        credit_btn.setParent(top_bar_widget)
        credit_btn.move(0, 0)

        # Help button - positioned over right button in SVG
        help_btn = QPushButton()
        help_btn.setFixedSize(36, 36)
        help_btn.setStyleSheet("background: transparent; border: none;")
        help_btn.setCursor(Qt.PointingHandCursor)
        help_btn.clicked.connect(self.show_help)
        help_btn.setParent(top_bar_widget)
        help_btn.move(474, 0)

        top_bar_layout = QHBoxLayout()
        top_bar_layout.addStretch()
        top_bar_layout.addWidget(top_bar_widget)
        top_bar_layout.addStretch()
        header.addLayout(top_bar_layout)

        # Action buttons row - Figma: gap 8px
        action_btns = QHBoxLayout()
        action_btns.setSpacing(8)

        # Autostart button - 11px Bold, increased height
        self.autostart_btn = QPushButton(f"시작 프로그램으로 설정하기  |  {'ON' if self.config.get('autoStart') else 'OFF'}")
        self.autostart_btn.setFixedSize(247, 36)
        self.autostart_btn.setFont(QFont(FONT_FAMILY, 11, QFont.Bold))
        self.update_autostart_style()
        self.autostart_btn.clicked.connect(self.toggle_autostart)
        action_btns.addWidget(self.autostart_btn)

        # Add image button - 11px Bold, increased height
        add_btn = QPushButton("+ 이미지 추가하기")
        add_btn.setFixedHeight(36)
        add_btn.setFont(QFont(FONT_FAMILY, 11, QFont.Bold))
        add_btn.setStyleSheet("""
            QPushButton {
                background: #6F6C78;
                border: none;
                border-radius: 8px;
                color: white;
                padding: 8px 10px;
            }
            QPushButton:hover {
                background: #5f5c66;
            }
        """)
        add_btn.clicked.connect(self.add_image)
        action_btns.addWidget(add_btn)

        header.addLayout(action_btns)
        main_layout.addWidget(header_container)

        # Scroll area for image list - white background, full width
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("""
            QScrollArea {
                border: none;
                background: white;
            }
            QScrollBar:vertical {
                width: 6px;
                background: transparent;
            }
            QScrollBar::handle:vertical {
                background: #D0D0D5;
                border-radius: 3px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
        """)

        self.image_list = QWidget()
        self.image_list_layout = QVBoxLayout(self.image_list)
        self.image_list_layout.setContentsMargins(24, 24, 24, 24)  # Padding inside
        self.image_list_layout.setSpacing(0)
        self.image_list_layout.addStretch()

        self.image_list.setStyleSheet("background: white;")
        scroll.setWidget(self.image_list)
        main_layout.addWidget(scroll)

        self.refresh_image_list()

    def update_autostart_style(self):
        is_on = self.config.get('autoStart', False)
        # Figma: #A19FA9 when ON, border-radius 8px, padding 8px 10px
        self.autostart_btn.setStyleSheet(f"""
            QPushButton {{
                background: {'#A19FA9' if is_on else 'white'};
                border: {'none' if is_on else '1px solid #A19FA9'};
                border-radius: 8px;
                color: {'white' if is_on else '#A19FA9'};
                padding: 8px 10px;
            }}
            QPushButton:hover {{
                background: {'#918f99' if is_on else '#f5f5f5'};
            }}
        """)

    def setup_tray(self):
        self.tray = QSystemTrayIcon(self)

        # Use app icon from icons folder
        if os.path.exists(APP_ICON_PATH):
            icon = QIcon(APP_ICON_PATH)
        else:
            # Fallback: Create tray icon (green square)
            icon = QIcon()
            pixmap = QPixmap(16, 16)
            pixmap.fill(QColor(99, 186, 145))  # #63BA91
            icon.addPixmap(pixmap)
        self.tray.setIcon(icon)

        # Tray menu
        menu = QMenu()

        show_action = QAction("Settings", self)
        show_action.triggered.connect(self.show)
        menu.addAction(show_action)

        menu.addSeparator()

        quit_action = QAction("Exit", self)
        quit_action.triggered.connect(QApplication.quit)
        menu.addAction(quit_action)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.on_tray_activated)
        self.tray.show()

    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.show()
            self.activateWindow()

    def refresh_image_list(self):
        # Clear existing items
        while self.image_list_layout.count() > 1:
            item = self.image_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        # Add image cards
        for i, img_data in enumerate(self.config.get('images', []), 1):
            card = ImageCard(img_data, i)
            card.delete_requested.connect(self.delete_image)
            card.toggle_requested.connect(self.toggle_image)
            card.position_changed.connect(self.change_position)
            card.scale_changed.connect(self.change_scale)
            card.image_changed.connect(self.change_image)
            self.image_list_layout.insertWidget(self.image_list_layout.count() - 1, card)

    def create_overlays(self):
        """Create overlay windows for all enabled images"""
        for img_data in self.config.get('images', []):
            if img_data.get('enabled', True):
                self.create_overlay(img_data)

    def create_overlay(self, img_data):
        """Create a single overlay window"""
        overlay = OverlayWindow(img_data)
        overlay.position_changed.connect(self.on_overlay_moved)
        overlay.disable_requested.connect(self.on_overlay_disable)
        overlay.show()
        self.overlays[img_data['id']] = overlay

    def on_overlay_disable(self, image_id):
        """Handle overlay disable request from right-click menu"""
        # Disable the image
        for img in self.config.get('images', []):
            if img['id'] == image_id:
                img['enabled'] = False
                save_config(self.config)
                break
        # Close the overlay
        if image_id in self.overlays:
            overlay = self.overlays.pop(image_id)
            overlay.cleanup()
            overlay.hide()
            overlay.deleteLater()
        # Update UI
        self.refresh_image_list()

    def on_overlay_moved(self, image_id, x, y):
        """Handle overlay position change"""
        for img in self.config.get('images', []):
            if img['id'] == image_id:
                img['x'] = x
                img['y'] = y
                save_config(self.config)
                break

    def add_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "이미지 선택",
            "",
            "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)"
        )

        if path:
            # Get image dimensions using QImage
            img = QImage(path)
            if not img.isNull():
                width, height = img.width(), img.height()
            else:
                width, height = 200, 200

            # Calculate initial scale
            screen = QApplication.primaryScreen().geometry()
            max_width = screen.width() * 0.3
            max_height = screen.height() * 0.3

            scale_w = (max_width / width) * 100
            scale_h = (max_height / height) * 100
            initial_scale = min(scale_w, scale_h, 100)
            initial_scale = max(10, int(initial_scale))

            img_data = {
                'id': str(int(QApplication.instance().applicationPid() * 1000 + len(self.config.get('images', [])))),
                'path': path,
                'name': os.path.basename(path),
                'width': width,
                'height': height,
                'scale': initial_scale,
                'position': 'bottom',
                'enabled': True,
                'x': None,
                'y': None
            }

            if 'images' not in self.config:
                self.config['images'] = []
            self.config['images'].append(img_data)
            save_config(self.config)

            self.refresh_image_list()
            self.create_overlay(img_data)

    def delete_image(self, image_id):
        # Close overlay
        if image_id in self.overlays:
            overlay = self.overlays.pop(image_id)
            overlay.cleanup()
            overlay.hide()
            overlay.deleteLater()

        # Remove from config
        self.config['images'] = [img for img in self.config.get('images', []) if img['id'] != image_id]
        save_config(self.config)
        self.refresh_image_list()

    def toggle_image(self, image_id, enabled):
        print(f"[DEBUG] MainWindow.toggle_image called: image_id={image_id}, enabled={enabled}")
        for img in self.config.get('images', []):
            if img['id'] == image_id:
                print(f"[DEBUG] Found image in config, updating enabled to {enabled}")
                img['enabled'] = enabled
                save_config(self.config)

                if enabled:
                    if image_id not in self.overlays:
                        print(f"[DEBUG] Creating overlay for {image_id}")
                        self.create_overlay(img)
                else:
                    if image_id in self.overlays:
                        print(f"[DEBUG] Closing overlay for {image_id}")
                        overlay = self.overlays.pop(image_id)
                        overlay.cleanup()
                        overlay.hide()
                        overlay.deleteLater()
                break

    def change_position(self, image_id, position):
        for img in self.config.get('images', []):
            if img['id'] == image_id:
                img['position'] = position
                save_config(self.config)

                if image_id in self.overlays:
                    self.overlays[image_id].update_position_mode(position)
                break

    def change_scale(self, image_id, scale):
        for img in self.config.get('images', []):
            if img['id'] == image_id:
                img['scale'] = scale
                save_config(self.config)

                # Recreate overlay with new scale
                if image_id in self.overlays:
                    overlay = self.overlays.pop(image_id)
                    overlay.cleanup()
                    overlay.hide()
                    overlay.deleteLater()
                    if img.get('enabled', True):
                        self.create_overlay(img)
                break

    def change_image(self, image_id, path, name, width, height):
        """Change image file for an existing entry"""
        for img in self.config.get('images', []):
            if img['id'] == image_id:
                img['path'] = path
                img['name'] = name
                img['width'] = width
                img['height'] = height
                save_config(self.config)

                # Recreate overlay with new image
                if image_id in self.overlays:
                    overlay = self.overlays.pop(image_id)
                    overlay.cleanup()
                    overlay.hide()
                    overlay.deleteLater()
                    if img.get('enabled', True):
                        self.create_overlay(img)
                break

    def toggle_autostart(self):
        self.config['autoStart'] = not self.config.get('autoStart', False)
        save_config(self.config)

        self.autostart_btn.setText(f"시작 프로그램으로 설정하기  |  {'ON' if self.config['autoStart'] else 'OFF'}")
        self.update_autostart_style()

        # Set autostart in Windows registry
        self.set_autostart(self.config['autoStart'])

    def set_autostart(self, enabled):
        """Add or remove app from Windows startup"""
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        app_name = "Kiwimage"

        try:
            # Get executable path
            if getattr(sys, 'frozen', False):
                exe_path = sys.executable
            else:
                exe_path = f'"{sys.executable}" "{os.path.abspath(__file__)}"'

            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)

            if enabled:
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, exe_path)
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                except FileNotFoundError:
                    pass

            winreg.CloseKey(key)
        except Exception as e:
            print(f"Failed to set autostart: {e}")

    def show_help(self):
        dialog = HelpDialog(self)
        dialog.exec_()

    def show_credit(self):
        dialog = CreditDialog(self)
        dialog.exec_()

    def closeEvent(self, event):
        # Hide instead of close
        event.ignore()
        self.hide()


def main():
    app = QApplication(sys.argv)

    # Single instance check using shared memory
    shared_memory = QSharedMemory("KiwimageAppInstance")
    if not shared_memory.create(1):
        # Another instance is already running
        sys.exit(0)

    app.setQuitOnLastWindowClosed(False)

    # Load fonts
    load_fonts()

    window = MainWindow()
    # Start minimized to tray (don't show main window)
    window.hide()

    sys.exit(app.exec_())


if __name__ == '__main__':
    main()
