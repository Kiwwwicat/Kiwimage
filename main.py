import sys
import os
import json
import uuid
import webbrowser
import winreg
import ctypes
import logging
from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QScrollArea,
    QFrame,
    QSlider,
    QFileDialog,
    QSystemTrayIcon,
    QMenu,
    QAction,
    QDialog,
    QMessageBox,
)
from PyQt5.QtCore import Qt, QPoint, QRect, QSize, pyqtSignal, QEvent, QTimer
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtGui import (
    QPixmap,
    QIcon,
    QImage,
    QPainter,
    QColor,
    QFont,
    QFontDatabase,
    QBrush,
    QMovie,
)
from PyQt5.QtSvg import QSvgWidget

# Get base path for assets
if getattr(sys, "frozen", False):
    # PyInstaller onefile mode extracts to _MEIPASS temp directory
    BASE_DIR = sys._MEIPASS
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

ASSETS_DIR = os.path.join(BASE_DIR, "assets")
FONTS_DIR = os.path.join(ASSETS_DIR, "fonts")
ICONS_DIR = os.path.join(ASSETS_DIR, "icons")
APP_ICON_DIR = os.path.join(BASE_DIR, "icons")
APP_ICON_PATH = os.path.join(APP_ICON_DIR, "Kiwimage_main_icon.png")

# Config path
CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".kiwimage")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

# Global font family names
FONT_FAMILY = "Pretendard"
FONT_FAMILY_MEDIUM = "Pretendard"


def load_fonts():
    """Load Pretendard fonts (Medium and Bold)"""
    global FONT_FAMILY, FONT_FAMILY_MEDIUM

    font_files = [
        ("Pretendard-Bold.otf", "bold"),
        ("Pretendard-Medium.otf", "medium"),
    ]

    for filename, weight_type in font_files:
        font_path = os.path.join(FONTS_DIR, filename)
        if os.path.exists(font_path):
            font_id = QFontDatabase.addApplicationFont(font_path)
            if font_id >= 0:
                families = QFontDatabase.applicationFontFamilies(font_id)
                if families:
                    if weight_type == "bold":
                        FONT_FAMILY = families[0]
                    else:
                        FONT_FAMILY_MEDIUM = families[0]


def get_font(size, weight=QFont.Medium):
    """Get appropriate font based on weight"""
    if weight >= QFont.Bold:
        return QFont(FONT_FAMILY, size, weight)
    else:
        return QFont(FONT_FAMILY_MEDIUM, size, weight)


def get_icon_path(name):
    """Get icon path"""
    return os.path.join(ICONS_DIR, f"{name}.svg")


def _to_int(value, default=None):
    """int(value) for real numbers (bool excluded, NaN/inf rejected)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    try:
        return int(value)
    except (ValueError, OverflowError):
        return default


def sanitize_image_entry(img):
    """Normalise one image entry in place so wrong-typed values from a hand
    edited / old config cannot crash the UI. Returns None to drop the entry."""
    if not isinstance(img, dict):
        return None
    if not isinstance(img.get("id"), str) or not img["id"]:
        return None
    if not isinstance(img.get("path"), str):
        img["path"] = ""
    if not isinstance(img.get("name"), str):
        img["name"] = os.path.basename(img["path"]) or "Unknown"
    for key in ("width", "height"):
        v = _to_int(img.get(key))
        img[key] = v if v is not None and 0 < v <= 1000000 else 100
    scale = _to_int(img.get("scale"))
    img["scale"] = 100 if scale is None else max(10, min(200, scale))
    x, y = _to_int(img.get("x")), _to_int(img.get("y"))
    if x is None or y is None or abs(x) > 1000000 or abs(y) > 1000000:
        x = y = None
    img["x"], img["y"] = x, y
    if img.get("position") not in ("top", "bottom"):
        img["position"] = "bottom"
    for key, default in (("enabled", True), ("locked", False)):
        if not isinstance(img.get(key), bool):
            img[key] = default
    if "z_order" in img:
        img["z_order"] = _to_int(img.get("z_order"), 0)
    return img


def sanitize_config(data):
    """Return config dict with unusable image entries dropped/normalised, or
    None if the top level is not a dict."""
    if not isinstance(data, dict):
        return None
    images = data.get("images", [])
    if not isinstance(images, list):
        images = []
    clean, seen = [], set()
    for img in images:
        img = sanitize_image_entry(img)
        if img is not None and img["id"] not in seen:
            seen.add(img["id"])
            clean.append(img)
    data["images"] = clean
    data["autoStart"] = data.get("autoStart") is True
    return data


def load_config():
    """Load configuration from file"""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8-sig") as f:
                data = sanitize_config(json.load(f))
            if data is not None:
                return data
            raise ValueError("config top level is not an object")
        except (OSError, ValueError, RecursionError):
            # Corrupted config: keep it aside instead of silently overwriting
            try:
                os.replace(CONFIG_FILE, CONFIG_FILE + ".bak")
            except OSError:
                pass
    return {"images": [], "autoStart": False}


def save_config(config):
    """Save configuration to file (atomic write to survive crash mid-save)"""
    tmp_file = CONFIG_FILE + ".tmp"
    try:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        os.replace(tmp_file, CONFIG_FILE)
    except (OSError, TypeError, ValueError) as e:
        logging.getLogger("Kiwimage").warning("save_config failed: %s", e)
        try:
            os.remove(tmp_file)
        except OSError:
            pass


def autostart_path_differs(registered, executable):
    """True if the Run registry value does not point at `executable`."""
    if not isinstance(registered, str):
        return True
    reg = os.path.normcase(os.path.normpath(registered.strip().strip('"')))
    return reg != os.path.normcase(os.path.normpath(executable))


class OverlayWindow(QWidget):
    """Transparent overlay window for displaying image"""

    position_changed = pyqtSignal(str, int, int)
    disable_requested = pyqtSignal(str)  # Signal to disable this overlay
    toggle_lock_requested = pyqtSignal(
        str
    )  # Signal to toggle lock (drag enable/disable)
    show_main_requested = pyqtSignal()  # Signal to show main window
    scale_change_requested = pyqtSignal(str, int)  # Signal to change scale (id, scale)
    open_scale_dialog_requested = pyqtSignal(str)  # Signal to open scale dialog (id)
    bring_to_front_requested = pyqtSignal(str)  # Signal to bring overlay to front
    send_to_back_requested = pyqtSignal(str)  # Signal to send overlay to back

    # Windows API constants for SetWindowPos
    SWP_NOMOVE = 0x0002
    SWP_NOSIZE = 0x0001
    SWP_NOACTIVATE = 0x0010

    def __init__(self, image_data, parent=None):
        super().__init__(parent)
        self.image_data = image_data
        self.image_id = image_data["id"]
        self.dragging = False
        self.drag_start = QPoint()
        self.movie = None  # For GIF animation
        self.gif_label = None  # QLabel for GIF display
        self.pixmap = QPixmap()
        self._source_pixmap = None  # Cached original pixmap (static images)
        self._source_path = None
        self.is_topmost = image_data.get("position", "bottom") == "top"

        # Window flags for transparent overlay
        position = image_data.get("position", "bottom")
        if position == "top":
            flags = (
                Qt.FramelessWindowHint
                | Qt.Tool
                | Qt.WindowStaysOnTopHint
                | Qt.WindowDoesNotAcceptFocus
            )
        else:
            flags = Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnBottomHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground)

        # Load and display image
        self.load_image()

        # Set position
        x = image_data.get("x")
        y = image_data.get("y")
        if x is not None and y is not None and self._is_reachable(x, y):
            self.move(x, y)
        else:
            # Center on screen (also when the saved position is off every
            # screen, e.g. after a monitor was unplugged)
            screen = QApplication.primaryScreen().geometry()
            self.move(
                (screen.width() - self.width()) // 2,
                (screen.height() - self.height()) // 2,
            )

    def _is_reachable(self, x, y):
        """True if enough of the window at (x, y) lies on a screen to grab it."""
        need_w = min(self.width(), 40)
        need_h = min(self.height(), 40)
        rect = QRect(x, y, self.width(), self.height())
        for screen in QApplication.screens():
            part = rect.intersected(screen.availableGeometry())
            if part.width() >= need_w and part.height() >= need_h:
                return True
        return False

    def set_topmost(self):
        """Set window as topmost using Windows API"""
        if self.is_topmost and self.isVisible():
            try:
                hwnd = int(self.winId())
                # Use ctypes with proper argument types for 64-bit compatibility
                SetWindowPos = ctypes.windll.user32.SetWindowPos
                SetWindowPos.argtypes = [
                    ctypes.c_void_p,  # HWND
                    ctypes.c_void_p,  # HWND hWndInsertAfter
                    ctypes.c_int,  # X
                    ctypes.c_int,  # Y
                    ctypes.c_int,  # cx
                    ctypes.c_int,  # cy
                    ctypes.c_uint,  # uFlags
                ]
                SetWindowPos.restype = ctypes.c_bool

                # HWND_TOPMOST = (HWND)-1 = 0xFFFFFFFFFFFFFFFF on 64-bit
                HWND_TOPMOST = ctypes.c_void_p(-1)

                SetWindowPos(
                    ctypes.c_void_p(hwnd),
                    HWND_TOPMOST,
                    0,
                    0,
                    0,
                    0,
                    self.SWP_NOMOVE | self.SWP_NOSIZE | self.SWP_NOACTIVATE,
                )
            except Exception:
                pass

    def load_image(self, preview_mode=False):
        """Load and scale the image (supports static images and animated GIFs)

        Args:
            preview_mode: If True, reuse existing QMovie for GIFs instead of recreating
        """
        path = self.image_data.get("path", "")
        scale = self.image_data.get("scale", 100) / 100.0

        if not os.path.isfile(path):
            self.pixmap = QPixmap()
            self.setFixedSize(1, 1)
        else:
            # Check if it's a GIF
            is_gif = path.lower().endswith(".gif")

            if is_gif:
                # For preview mode, only update scale if movie exists - never recreate
                if preview_mode:
                    if self.movie is not None and self.gif_label is not None:
                        try:
                            original_width = self.image_data.get("width", 100)
                            original_height = self.image_data.get("height", 100)
                            new_width = max(1, int(original_width * scale))
                            new_height = max(1, int(original_height * scale))
                            self.movie.setScaledSize(QSize(new_width, new_height))
                            self.gif_label.setFixedSize(new_width, new_height)
                            self.setFixedSize(new_width, new_height)
                        except Exception:
                            pass
                    return  # Always return in preview mode for GIFs

                # Clean up existing movie and gif_label before reloading
                if self.movie is not None:
                    self.movie.stop()
                    self.movie = None
                if self.gif_label is not None:
                    self.gif_label.hide()
                    self.gif_label.deleteLater()
                    self.gif_label = None

                # Use QMovie for animated GIFs
                self.movie = QMovie(path)
                self.movie.setCacheMode(
                    QMovie.CacheAll
                )  # Cache all frames to reduce CPU usage
                if self.movie.isValid():
                    # Get original size from first frame
                    if self.movie.jumpToFrame(0):
                        original_size = self.movie.currentImage().size()
                        if original_size.width() > 0 and original_size.height() > 0:
                            new_width = max(1, int(original_size.width() * scale))
                            new_height = max(1, int(original_size.height() * scale))
                        else:
                            # Fallback to image_data dimensions
                            new_width = max(
                                1, int(self.image_data.get("width", 100) * scale)
                            )
                            new_height = max(
                                1, int(self.image_data.get("height", 100) * scale)
                            )
                    else:
                        # jumpToFrame failed, use image_data dimensions
                        new_width = max(
                            1, int(self.image_data.get("width", 100) * scale)
                        )
                        new_height = max(
                            1, int(self.image_data.get("height", 100) * scale)
                        )

                    # Set scaled size
                    self.movie.setScaledSize(QSize(new_width, new_height))

                    # Create label to display movie
                    self.gif_label = QLabel(self)
                    self.gif_label.setMovie(self.movie)
                    self.gif_label.setFixedSize(new_width, new_height)
                    self.gif_label.setAttribute(Qt.WA_TranslucentBackground)
                    self.gif_label.setStyleSheet("background: transparent;")
                    self.gif_label.show()

                    self.setFixedSize(new_width, new_height)
                    self.movie.start()
                else:
                    self.movie = None
                    self.pixmap = QPixmap()
                    self.setFixedSize(1, 1)
            else:
                # Clean up any existing GIF resources
                if self.movie is not None:
                    self.movie.stop()
                    self.movie = None
                if self.gif_label is not None:
                    self.gif_label.hide()
                    self.gif_label.deleteLater()
                    self.gif_label = None

                # Use QPixmap for static images (cache source to avoid
                # re-decoding from disk on every scale preview tick)
                if self._source_pixmap is None or self._source_path != path:
                    self._source_pixmap = QPixmap(path)
                    self._source_path = path
                pixmap = self._source_pixmap
                if not pixmap.isNull():
                    new_width = max(1, int(pixmap.width() * scale))
                    new_height = max(1, int(pixmap.height() * scale))
                    self.pixmap = pixmap.scaled(
                        new_width,
                        new_height,
                        Qt.KeepAspectRatio,
                        Qt.SmoothTransformation,
                    )
                    self.setFixedSize(self.pixmap.size())
                else:
                    self.pixmap = QPixmap()
                    self.setFixedSize(1, 1)

    def paintEvent(self, event):
        """Paint the image (only for non-GIF images)"""
        if self.movie is None:  # GIF uses QLabel, not paintEvent
            painter = QPainter(self)
            if not self.pixmap.isNull():
                painter.drawPixmap(0, 0, self.pixmap)

    def mousePressEvent(self, event):
        """Start dragging"""
        if event.button() == Qt.LeftButton:
            # locked 상태면 드래그 안 함
            if self.image_data.get("locked", False):
                event.accept()
                return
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
        if self.image_data.get("locked", False):
            self.setCursor(Qt.ArrowCursor)
        else:
            self.setCursor(Qt.OpenHandCursor)

    def leaveEvent(self, event):
        """Mouse leaves window"""
        self.setCursor(Qt.ArrowCursor)

    def contextMenuEvent(self, event):
        """Show context menu on right-click"""
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background: white;
                border: 1px solid #D0D0D5;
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

        # 위치 잠금 토글
        is_locked = self.image_data.get("locked", False)
        if is_locked:
            lock_action = QAction("고정 해제", self)
        else:
            lock_action = QAction("이 위치에 고정", self)
        lock_action.triggered.connect(
            lambda: self.toggle_lock_requested.emit(self.image_id)
        )
        menu.addAction(lock_action)

        # 최상단 이미지 순서 조정 (최상단에 위치한 경우에만)
        if self.image_data.get("position") == "top":
            bring_front_action = QAction("앞으로 가져오기", self)
            bring_front_action.triggered.connect(
                lambda: self.bring_to_front_requested.emit(self.image_id)
            )
            menu.addAction(bring_front_action)

            send_back_action = QAction("뒤로 보내기", self)
            send_back_action.triggered.connect(
                lambda: self.send_to_back_requested.emit(self.image_id)
            )
            menu.addAction(send_back_action)

        # 크기 조정 서브메뉴
        scale_menu = menu.addMenu("크기 조정")
        scale_menu.setStyleSheet("""
            QMenu {
                background: white;
                border: 1px solid #D0D0D5;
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
        current_scale = self.image_data.get("scale", 100)
        for scale in [10, 25, 50, 75, 100, 200]:
            scale_action = QAction(f"{scale}%", self)
            if scale == current_scale:
                scale_action.setText(f"{scale}% ✓")
            scale_action.triggered.connect(
                lambda checked, s=scale: self.scale_change_requested.emit(
                    self.image_id, s
                )
            )
            scale_menu.addAction(scale_action)

        scale_menu.addSeparator()
        open_dialog_action = QAction("크기 조정 창 열기", self)
        open_dialog_action.triggered.connect(
            lambda: self.open_scale_dialog_requested.emit(self.image_id)
        )
        scale_menu.addAction(open_dialog_action)

        # 메인 창 열기
        show_main_action = QAction("메인 창 열기", self)
        show_main_action.triggered.connect(self.show_main_requested.emit)
        menu.addAction(show_main_action)

        # 이미지 비활성화 (빨간 글씨)
        disable_action = QAction("이미지 비활성화", self)
        disable_action.triggered.connect(
            lambda: self.disable_requested.emit(self.image_id)
        )
        menu.addAction(disable_action)

        menu.exec_(event.globalPos())

    def update_position_mode(self, position):
        """Update whether window stays on top or bottom"""
        self.is_topmost = position == "top"
        if position == "top":
            flags = (
                Qt.FramelessWindowHint
                | Qt.Tool
                | Qt.WindowStaysOnTopHint
                | Qt.WindowDoesNotAcceptFocus
            )
        else:
            flags = Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnBottomHint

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


class ImageCard(QFrame):
    """Widget for displaying image info and controls"""

    delete_requested = pyqtSignal(str)
    toggle_requested = pyqtSignal(str, bool)
    position_changed = pyqtSignal(str, str)
    scale_changed = pyqtSignal(str, int)
    scale_preview_requested = pyqtSignal(str, int)  # id, scale - for real-time preview
    scale_preview_ended = pyqtSignal(str)  # id - to clear preview state
    image_changed = pyqtSignal(str, str, str, int, int)  # id, path, name, width, height
    drag_started = pyqtSignal(str)  # Signal when drag starts (image_id)

    def __init__(self, image_data, index, parent=None):
        super().__init__(parent)
        self.image_data = image_data
        self.image_id = image_data["id"]
        self.drag_start_pos = None
        self.is_dragging = False
        self.setup_ui(index)

    def setup_ui(self, index):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 12, 0, 12)  # Top and bottom equal
        layout.setSpacing(20)  # Figma: gap 20px

        # Index number - Figma: 20px Medium, #413D56
        index_label = QLabel(str(index))
        index_label.setFont(get_font(20, QFont.Medium))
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
        if os.path.exists(self.image_data.get("path", "")):
            pixmap = QPixmap(self.image_data["path"])
            if not pixmap.isNull():
                pixmap = pixmap.scaled(
                    130, 100, Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
                self.thumb_label.setPixmap(pixmap)
        thumb_layout.addWidget(self.thumb_label, alignment=Qt.AlignCenter)

        # Thumbnail buttons row
        thumb_btns = QHBoxLayout()
        thumb_btns.setSpacing(4)

        # Image icon button - click to change image (Figma: 63x24, border #A19FA9)
        img_btn = QPushButton()
        img_btn.setFixedSize(63, 24)
        img_btn_path = get_icon_path("image-btn")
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
        scale_btn = QPushButton()
        scale_btn.setFixedSize(63, 24)
        scale_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: 1px solid #A19FA9;
                border-radius: 8px;
            }
            QPushButton:hover {
                background: #F8F8FA;
            }
        """)
        scale_btn.setCursor(Qt.PointingHandCursor)

        # Create inner layout for icon + text centering
        scale_inner = QHBoxLayout(scale_btn)
        scale_inner.setContentsMargins(0, 0, 0, 0)
        scale_inner.setSpacing(1)
        scale_inner.setAlignment(Qt.AlignCenter)

        zoom_icon_path = get_icon_path("zoom-icon")
        if os.path.exists(zoom_icon_path):
            zoom_icon = QLabel()
            zoom_icon.setPixmap(QIcon(zoom_icon_path).pixmap(12, 12))
            zoom_icon.setFixedSize(12, 12)
            zoom_icon.setStyleSheet("border: none;")
            scale_inner.addWidget(zoom_icon)

        scale_label = QLabel(f"{self.image_data.get('scale', 100)}%")
        scale_label.setFont(get_font(10, QFont.Medium))
        scale_label.setStyleSheet("color: #6F6C78; border: none;")
        scale_inner.addWidget(scale_label)
        self.scale_label = scale_label

        scale_btn.clicked.connect(self.on_scale_click)
        thumb_btns.addWidget(scale_btn)
        self.scale_btn = scale_btn

        thumb_layout.addLayout(thumb_btns)
        layout.addWidget(thumb_frame, 0, Qt.AlignTop)

        # Details section - fixed height to match thumbnail (150px)
        details_widget = QWidget()
        details_widget.setFixedHeight(150)
        details = QVBoxLayout(details_widget)
        details.setContentsMargins(0, 0, 0, 1)
        details.setSpacing(0)

        # Top section: name, size, toggle (aligned to top)
        top_section = QVBoxLayout()
        top_section.setSpacing(4)

        # First row: name and toggle
        top_row = QHBoxLayout()
        self.name_label = QLabel()
        self.name_label.setFont(get_font(16, QFont.Medium))
        self.name_label.setStyleSheet("color: #413D56;")
        self.name_label.setFixedWidth(180)
        # Elide long text with ellipsis
        from PyQt5.QtGui import QFontMetrics

        font_metrics = QFontMetrics(self.name_label.font())
        elided_name = font_metrics.elidedText(
            self.image_data.get("name", "Unknown"), Qt.ElideRight, 180
        )
        self.name_label.setText(elided_name)
        top_row.addWidget(self.name_label)
        top_row.addStretch()

        # ON/OFF Toggle
        toggle_widget = QWidget()
        toggle_layout = QHBoxLayout(toggle_widget)
        toggle_layout.setContentsMargins(0, 0, 0, 0)
        toggle_layout.setSpacing(8)

        self.toggle_label = QLabel(
            "ON" if self.image_data.get("enabled", True) else "OFF"
        )
        self.toggle_label.setFont(get_font(13, QFont.Bold))
        self.toggle_label.setStyleSheet(
            f"color: {'#6F6C78' if self.image_data.get('enabled', True) else '#A19FA9'};"
        )
        toggle_layout.addWidget(self.toggle_label)

        self.toggle_switch = ToggleSwitch(self.image_data.get("enabled", True))
        self.toggle_switch.toggled.connect(self.on_toggle)
        toggle_layout.addWidget(self.toggle_switch)

        top_row.addWidget(toggle_widget)
        top_section.addLayout(top_row)

        # Size label
        self.size_label = QLabel(
            f"{self.image_data.get('width', '?')} × {self.image_data.get('height', '?')}px"
        )
        self.size_label.setFont(get_font(12, QFont.Medium))
        self.size_label.setStyleSheet("color: #A19FA9;")
        top_section.addWidget(self.size_label)

        details.addLayout(top_section)

        # Middle stretch
        details.addStretch()

        # Position row (middle area)
        pos_row = QHBoxLayout()
        pos_row.setSpacing(16)

        pos_label = QLabel("위치:")
        pos_label.setFont(get_font(11, QFont.Bold))
        pos_label.setStyleSheet("color: #6F6C78;")
        pos_row.addWidget(pos_label)

        pos_btns = QHBoxLayout()
        pos_btns.setSpacing(6)

        self.bottom_btn = QPushButton("배경화면에 위치")
        self.top_btn = QPushButton("최상단에 위치")

        current_pos = self.image_data.get("position", "bottom")
        for btn, pos in [(self.bottom_btn, "bottom"), (self.top_btn, "top")]:
            btn.setFixedHeight(24)
            btn.setFont(get_font(10, QFont.Bold))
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
        trash_icon_path = get_icon_path("trash-icon")
        trash_icon_red_path = get_icon_path("trash-icon-red")
        if os.path.exists(trash_icon_path):
            delete_btn.setIcon(QIcon(trash_icon_path))
            delete_btn.setIconSize(QSize(13, 13))
            # Store paths for hover effect
            delete_btn.icon_normal = trash_icon_path
            delete_btn.icon_hover = (
                trash_icon_red_path
                if os.path.exists(trash_icon_red_path)
                else trash_icon_path
            )
            delete_btn.installEventFilter(self)
        delete_btn.setFont(get_font(12, QFont.Bold))
        delete_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: 1px solid #A19FA9;
                border-radius: 8px;
                color: #A19FA9;
                padding-bottom: 1px;
            }
            QPushButton:hover {
                border-color: #D56074;
                color: #D56074;
            }
        """)
        delete_btn.clicked.connect(lambda: self.delete_requested.emit(self.image_id))
        details.addWidget(delete_btn)

        layout.addWidget(details_widget, 1, Qt.AlignTop)

    def eventFilter(self, obj, event):
        # Handle hover effect for delete button icon
        if hasattr(obj, "icon_normal") and hasattr(obj, "icon_hover"):
            if event.type() == QEvent.Enter:
                obj.setIcon(QIcon(obj.icon_hover))
            elif event.type() == QEvent.Leave:
                obj.setIcon(QIcon(obj.icon_normal))
        return super().eventFilter(obj, event)

    def on_toggle(self, enabled):
        self.toggle_label.setText("ON" if enabled else "OFF")
        self.toggle_label.setStyleSheet(
            f"color: {'#6F6C78' if enabled else '#A19FA9'};"
        )
        self.toggle_requested.emit(self.image_id, enabled)

    def on_position_change(self, position):
        for btn, pos in [(self.bottom_btn, "bottom"), (self.top_btn, "top")]:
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
        dialog = ScaleDialog(self.image_data.get("scale", 100), self)
        # Connect preview signal for real-time updates
        dialog.scale_preview.connect(
            lambda s: self.scale_preview_requested.emit(self.image_id, s)
        )
        result = dialog.exec_()
        # Clear preview state after dialog closes
        self.scale_preview_ended.emit(self.image_id)
        if result == QDialog.Accepted:
            scale = dialog.get_scale()
            self.scale_label.setText(f"{scale}%")
            self.image_data["scale"] = scale
            self.scale_changed.emit(self.image_id, scale)

    def on_image_change(self):
        """Open file dialog to change image"""
        path, _ = QFileDialog.getOpenFileName(
            self, "이미지 선택", "", "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)"
        )

        if path:
            # Get image dimensions using QImage
            img = QImage(path)
            if img.isNull():
                QMessageBox.warning(
                    self,
                    "Kiwimage",
                    "이미지를 불러올 수 없습니다.\n파일이 손상되었거나 지원하지 않는 형식입니다.",
                )
                return
            width, height = img.width(), img.height()

            name = os.path.basename(path)

            # Update UI
            pixmap = QPixmap(path)
            if not pixmap.isNull():
                pixmap = pixmap.scaled(
                    130, 100, Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
                self.thumb_label.setPixmap(pixmap)

            # Elide long text with ellipsis
            from PyQt5.QtGui import QFontMetrics

            font_metrics = QFontMetrics(self.name_label.font())
            elided_name = font_metrics.elidedText(name, Qt.ElideRight, 180)
            self.name_label.setText(elided_name)
            self.size_label.setText(f"{width} × {height}px")

            # Emit signal to update config
            self.image_changed.emit(self.image_id, path, name, width, height)

    def mousePressEvent(self, event):
        """Start drag tracking"""
        if event.button() == Qt.LeftButton:
            self.drag_start_pos = event.globalPos()
            self.drag_start_y = event.globalPos().y()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        """Handle drag"""
        if event.buttons() & Qt.LeftButton and self.drag_start_pos:
            # Check if moved enough to start drag
            if not self.is_dragging:
                if (event.globalPos() - self.drag_start_pos).manhattanLength() > 15:
                    self.start_drag()
            if self.is_dragging:
                # Calculate movement and notify main window
                delta_y = event.globalPos().y() - self.drag_start_y
                main_window = self.window()
                if hasattr(main_window, "on_card_dragging"):
                    main_window.on_card_dragging(self.image_id, delta_y)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        """End drag tracking"""
        if event.button() == Qt.LeftButton and self.is_dragging:
            self.end_drag()
        self.drag_start_pos = None
        super().mouseReleaseEvent(event)

    def start_drag(self):
        """Start the drag operation - turn card gray"""
        self.is_dragging = True
        self.setStyleSheet("background: #D0D0D5; border-radius: 10px;")
        self.setCursor(Qt.ClosedHandCursor)
        self.drag_started.emit(self.image_id)

    def end_drag(self):
        """End the drag operation - restore style"""
        self.is_dragging = False
        self.setStyleSheet("")
        self.setCursor(Qt.ArrowCursor)
        # Notify main window to finalize
        main_window = self.window()
        if hasattr(main_window, "on_card_drag_finished"):
            main_window.on_card_drag_finished(self.image_id)


class ScaleDialog(QDialog):
    """Dialog for setting image scale with slider and quick access buttons"""

    scale_preview = pyqtSignal(int)  # Signal for real-time preview

    def __init__(self, current_scale, parent=None):
        super().__init__(parent)
        self.setWindowTitle("크기 조정")
        self.setFixedSize(280, 240)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.original_scale = current_scale
        self.current_scale = current_scale

        # Main container with rounded corners and border
        container = QWidget(self)
        container.setObjectName("scaleContainer")
        container.setStyleSheet("""
            QWidget#scaleContainer {
                background: white;
                border-radius: 20px;
                border: 1px solid #827F8D;
            }
            QLabel {
                border: none;
                background: transparent;
            }
        """)
        container.setGeometry(0, 0, 280, 240)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        # Title and percentage display
        title_layout = QHBoxLayout()
        title = QLabel("크기 조정")
        title.setFont(get_font(16, QFont.Bold))
        title.setStyleSheet("color: #413D56; border: none;")
        title_layout.addWidget(title)
        title_layout.addStretch()
        self.percent_label = QLabel(f"{current_scale}%")
        self.percent_label.setFont(get_font(16, QFont.Bold))
        self.percent_label.setStyleSheet("color: #6F6C78; border: none;")
        title_layout.addWidget(self.percent_label)
        layout.addLayout(title_layout)

        # Slider
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(10, 200)
        self.slider.setValue(current_scale)
        self.slider.setStyleSheet("""
            QSlider::groove:horizontal {
                border: none;
                height: 6px;
                background: #E0E0E5;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                background: #6F6C78;
                width: 18px;
                height: 18px;
                margin: -6px 0;
                border-radius: 9px;
            }
            QSlider::sub-page:horizontal {
                background: #6F6C78;
                border-radius: 3px;
            }
        """)
        self.slider.valueChanged.connect(self.on_slider_change)
        layout.addWidget(self.slider)

        # Quick access buttons (3 per row)
        presets_container = QVBoxLayout()
        presets_container.setSpacing(6)
        self.preset_buttons = []
        scales = [10, 25, 50, 75, 100, 200]
        for row in range(2):
            row_layout = QHBoxLayout()
            row_layout.setSpacing(6)
            for col in range(3):
                idx = row * 3 + col
                scale = scales[idx]
                btn = QPushButton(f"{scale}%")
                btn.setFixedSize(70, 28)
                btn.setFont(get_font(10, QFont.Medium))
                btn.setCursor(Qt.PointingHandCursor)
                btn.clicked.connect(lambda checked, s=scale: self.set_scale(s))
                self.preset_buttons.append((btn, scale))
                row_layout.addWidget(btn)
            presets_container.addLayout(row_layout)
        layout.addLayout(presets_container)
        self.update_button_styles()

        layout.addSpacing(4)

        # OK button
        ok_btn = QPushButton("확인")
        ok_btn.setFixedHeight(36)
        ok_btn.setFont(get_font(13, QFont.Bold))
        ok_btn.setCursor(Qt.PointingHandCursor)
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

    def update_button_styles(self):
        """Update preset button styles based on current scale"""
        for btn, scale in self.preset_buttons:
            if scale == self.current_scale:
                btn.setStyleSheet("""
                    QPushButton {
                        background: #6F6C78;
                        border: none;
                        border-radius: 6px;
                        color: white;
                    }
                """)
            else:
                btn.setStyleSheet("""
                    QPushButton {
                        background: #F0F1F5;
                        border: none;
                        border-radius: 6px;
                        color: #6F6C78;
                    }
                    QPushButton:hover {
                        background: #E0E1E5;
                    }
                """)

    def set_scale(self, scale):
        """Set scale from quick access button"""
        self.slider.setValue(scale)

    def on_slider_change(self, value):
        """Handle slider value change"""
        self.current_scale = value
        self.percent_label.setText(f"{value}%")
        self.update_button_styles()
        self.scale_preview.emit(value)

    def get_scale(self):
        return self.current_scale

    def reject(self):
        """Restore original scale on cancel"""
        self.scale_preview.emit(self.original_scale)
        super().reject()


class CreditDialog(QDialog):
    """Credit dialog matching Figma design"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Credit")
        self.setFixedSize(331, 480)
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
        container.setGeometry(0, 0, 331, 480)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(20, 16, 20, 20)
        layout.setSpacing(0)

        # Close button
        close_row = QHBoxLayout()
        close_row.addStretch()
        close_btn = QPushButton("×")
        close_btn.setFixedSize(24, 24)
        close_btn.setFont(get_font(18, QFont.Medium))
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
        logo_path = get_icon_path("logo")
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
        layout.addSpacing(20)

        # Version info
        version = QLabel("Version 1.0.4\nRelease 2026.11.29")
        version.setFont(get_font(11, QFont.Bold))
        version.setStyleSheet("color: #6F6C78; border: none; line-height: 100%;")
        version.setAlignment(Qt.AlignCenter)
        layout.addWidget(version)
        layout.addSpacing(13)

        # Made by
        made_by = QLabel("made by 키위캣(@kiwwwicat)")
        made_by.setFont(get_font(11, QFont.Bold))
        made_by.setStyleSheet("color: #6F6C78; border: none;")
        made_by.setAlignment(Qt.AlignCenter)
        layout.addWidget(made_by)
        layout.addSpacing(13)

        # Used Tools
        tools_title = QLabel("Used Tools")
        tools_title.setFont(get_font(11, QFont.Bold))
        tools_title.setStyleSheet("color: #6F6C78; border: none;")
        tools_title.setAlignment(Qt.AlignCenter)
        layout.addWidget(tools_title)

        tools = QLabel("Claude")
        tools.setFont(get_font(11, QFont.Bold))
        tools.setStyleSheet("color: #6F6C78; border: none;")
        tools.setAlignment(Qt.AlignCenter)
        layout.addWidget(tools)
        layout.addSpacing(13)

        # UI credit
        ui_title = QLabel("UI Design")
        ui_title.setFont(get_font(11, QFont.Bold))
        ui_title.setStyleSheet("color: #6F6C78; border: none;")
        ui_title.setAlignment(Qt.AlignCenter)
        layout.addWidget(ui_title)

        ui_credit = QLabel("냐하(@D_nhya)")
        ui_credit.setFont(get_font(11, QFont.Bold))
        ui_credit.setStyleSheet("color: #6F6C78; border: none;")
        ui_credit.setAlignment(Qt.AlignCenter)
        layout.addWidget(ui_credit)
        layout.addSpacing(13)

        # Contact
        contact_title = QLabel("Contact")
        contact_title.setFont(get_font(11, QFont.Bold))
        contact_title.setStyleSheet("color: #6F6C78; border: none;")
        contact_title.setAlignment(Qt.AlignCenter)
        layout.addWidget(contact_title)

        contact = QLabel("Twitter(X): @kiwwwicat\nEmail: kiwwwicat@naver.com")
        contact.setFont(get_font(11, QFont.Bold))
        contact.setStyleSheet("color: #6F6C78; border: none; line-height: 100%;")
        contact.setAlignment(Qt.AlignCenter)
        layout.addWidget(contact)
        layout.addSpacing(13)

        # Copyright
        copyright_label = QLabel("© 2026 Kiwicat.")
        copyright_label.setFont(get_font(11, QFont.Bold))
        copyright_label.setStyleSheet("color: #6F6C78; border: none;")
        copyright_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(copyright_label)
        layout.addSpacing(8)

        # License notice (lighter gray)
        license_notice = QLabel(
            "This program comes with no warranty.\nYou may redistribute it under GNU GPL v3.\nhttps://www.gnu.org/licenses/gpl-3.0.html"
        )
        license_notice.setFont(get_font(9, QFont.Medium))
        license_notice.setStyleSheet("color: #C5C4CA; border: none;")
        license_notice.setAlignment(Qt.AlignCenter)
        layout.addWidget(license_notice)
        layout.addSpacing(12)

        # Credit icons at bottom
        icons_row = QHBoxLayout()
        icons_row.addStretch()

        # Kiwicat icon (SVG) - 26x25 original size
        kiwicat_path = os.path.join(BASE_DIR, "Kiwicat_gray.svg")
        if os.path.exists(kiwicat_path):
            kiwicat_icon = QSvgWidget(kiwicat_path)
            kiwicat_icon.setFixedSize(26, 25)
            icons_row.addWidget(kiwicat_icon)

        icons_row.addSpacing(12)

        # Nyangdyu icon (SVG) - 22x25 original size
        nyangdyu_path = os.path.join(BASE_DIR, "Nyangdyu_gray.svg")
        if os.path.exists(nyangdyu_path):
            nyangdyu_icon = QSvgWidget(nyangdyu_path)
            nyangdyu_icon.setFixedSize(22, 25)
            icons_row.addWidget(nyangdyu_icon)

        icons_row.addStretch()
        layout.addLayout(icons_row)


class HelpDialog(QDialog):
    """Help dialog matching Figma design"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Help")
        self.setFixedSize(560, 325)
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
        container.setGeometry(0, 0, 560, 325)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(8)

        # Close button
        close_row = QHBoxLayout()
        close_row.addStretch()
        close_btn = QPushButton("×")
        close_btn.setFixedSize(24, 24)
        close_btn.setFont(get_font(18, QFont.Medium))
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
        title_svg_path = get_icon_path("how-to-use-title")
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
        desc_layout.setContentsMargins(24, 20, 24, 20)

        desc = QLabel(
            "이미지를 배경화면 위에 스티커처럼 표시할 수 있는 어플리케이션입니다.\n이미지를 바탕화면에 위치하거나, 최상단에 위치할 수 있습니다.\n메인 창을 종료해도 스티커는 남아있으며, 앱이 완전히 종료되지 않습니다.\n앱을 완전히 종료할 때는 트레이에서 우클릭한 후 종료 버튼을 눌러주세요."
        )
        desc.setFont(get_font(11, QFont.Medium))
        desc.setStyleSheet("color: #6F6C78; border: none; background: transparent;")
        desc.setAlignment(Qt.AlignCenter)
        desc.setWordWrap(True)
        desc_layout.addWidget(desc)
        layout.addWidget(desc_frame)

        layout.addSpacing(8)

        # Link - Figma: underlined text
        link_btn = QPushButton("포스타입에서 자세한 설명글 보기(링크로 이동)")
        link_btn.setFont(get_font(13, QFont.Medium))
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
        link_btn.clicked.connect(lambda: webbrowser.open("https://posty.pe/dwjrl3"))
        layout.addWidget(link_btn, alignment=Qt.AlignCenter)

        layout.addStretch()


class MainWindow(QMainWindow):
    """Main settings window"""

    def __init__(self):
        super().__init__()
        self.config = load_config()
        self.overlays = {}  # image_id -> OverlayWindow
        self.tray = None
        self.repair_autostart_path()

        self.setup_ui()
        self.setup_tray()
        self.create_overlays()

        # Apply initial topmost state after all overlays are created
        QTimer.singleShot(100, self.refresh_topmost_overlays)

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
        header_bar_path = get_icon_path("header-bar")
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
        self.autostart_btn = QPushButton(
            f"시작 프로그램으로 설정하기  |  {'ON' if self.config.get('autoStart') else 'OFF'}"
        )
        self.autostart_btn.setFixedSize(247, 36)
        self.autostart_btn.setFont(get_font(11, QFont.Bold))
        self.update_autostart_style()
        self.autostart_btn.clicked.connect(self.toggle_autostart)
        action_btns.addWidget(self.autostart_btn)

        # Add image button - 11px Bold, increased height
        add_btn = QPushButton("+ 이미지 추가하기")
        add_btn.setFixedHeight(36)
        add_btn.setFont(get_font(11, QFont.Bold))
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

        # Drag state tracking
        self.dragging_card = None
        self.dragging_image_id = None
        self.dragging_original_index = None
        self.dragging_current_index = None

        scroll.setWidget(self.image_list)
        self.scroll = scroll  # Keep reference for drop position calculation
        main_layout.addWidget(scroll)

        self.refresh_image_list()

    def update_autostart_style(self):
        is_on = self.config.get("autoStart", False)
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

        show_action = QAction("앱 열기", self)
        show_action.triggered.connect(self.show_main_window)
        menu.addAction(show_action)

        menu.addSeparator()

        quit_action = QAction("종료", self)
        quit_action.triggered.connect(QApplication.quit)
        menu.addAction(quit_action)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.on_tray_activated)
        self.tray.show()

    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.show_main_window()

    def refresh_image_list(self):
        # Clear existing items
        while self.image_list_layout.count() > 1:
            item = self.image_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        # Add image cards
        for i, img_data in enumerate(self.config.get("images", []), 1):
            card = ImageCard(img_data, i)
            card.delete_requested.connect(self.delete_image)
            card.toggle_requested.connect(self.toggle_image)
            card.position_changed.connect(self.change_position)
            card.scale_changed.connect(self.change_scale)
            card.scale_preview_requested.connect(self.preview_scale)
            card.scale_preview_ended.connect(self.clear_preview_state)
            card.image_changed.connect(self.change_image)
            card.drag_started.connect(self.on_card_drag_started)
            self.image_list_layout.insertWidget(
                self.image_list_layout.count() - 1, card
            )

    def on_card_drag_started(self, image_id):
        """Handle when a card starts being dragged"""
        self.dragging_image_id = image_id
        # Find the card and its original index
        for i in range(self.image_list_layout.count() - 1):
            widget = self.image_list_layout.itemAt(i).widget()
            if isinstance(widget, ImageCard) and widget.image_id == image_id:
                self.dragging_card = widget
                self.dragging_original_index = i
                self.dragging_current_index = i
                break

    def on_card_dragging(self, image_id, delta_y):
        """Handle card being dragged - swap positions as needed"""
        if not self.dragging_card or self.dragging_image_id != image_id:
            return

        card_count = self.image_list_layout.count() - 1
        current_idx = self.dragging_current_index

        # Get card height for threshold calculation
        card_height = self.dragging_card.height() + 24  # Include margin

        # Calculate how many positions to move based on delta
        positions_to_move = int(delta_y / (card_height * 0.6))

        target_idx = self.dragging_original_index + positions_to_move
        target_idx = max(0, min(target_idx, card_count - 1))

        if target_idx != current_idx:
            # Remove card from current position
            self.image_list_layout.removeWidget(self.dragging_card)
            # Insert at new position
            self.image_list_layout.insertWidget(target_idx, self.dragging_card)
            self.dragging_current_index = target_idx

    def on_card_drag_finished(self, image_id):
        """Handle when a card finishes being dragged"""
        if not self.dragging_image_id or self.dragging_image_id != image_id:
            return

        original_idx = self.dragging_original_index
        final_idx = self.dragging_current_index

        if original_idx != final_idx:
            # Update config to match new order
            images = self.config.get("images", [])
            item = images.pop(original_idx)
            images.insert(final_idx, item)
            save_config(self.config)
            # Refresh to update index numbers
            self.refresh_image_list()

        self.dragging_card = None
        self.dragging_image_id = None
        self.dragging_original_index = None
        self.dragging_current_index = None

    def refresh_topmost_overlays(self):
        """Refresh all topmost overlays in z_order (lowest first, highest on top)"""
        # Get topmost images with their z_order
        topmost_images = []
        for img_data in self.config.get("images", []):
            if img_data.get("position") == "top" and img_data.get("enabled", True):
                topmost_images.append(
                    {"id": img_data["id"], "z_order": img_data.get("z_order", 0)}
                )

        # Sort by z_order (lowest first, so highest z_order ends up on top)
        topmost_images.sort(key=lambda x: x["z_order"])

        # Apply topmost to all in order (later ones will be on top)
        for img in topmost_images:
            if img["id"] in self.overlays:
                self.overlays[img["id"]].set_topmost()

    def create_overlays(self):
        """Create overlay windows for all enabled images"""
        for img_data in self.config.get("images", []):
            if img_data.get("enabled", True):
                self.create_overlay(img_data)

    def recreate_overlay(self, image_id):
        """Deferred re-create: only if the entry still exists, is enabled and
        has no overlay yet (it may have been deleted/disabled meanwhile)."""
        if image_id in self.overlays:
            return
        for img in self.config.get("images", []):
            if img["id"] == image_id and img.get("enabled", True):
                self.create_overlay(img)
                break

    def create_overlay(self, img_data):
        """Create a single overlay window"""
        old = self.overlays.pop(img_data["id"], None)
        if old is not None:
            old.cleanup()
            old.hide()
            old.deleteLater()
        overlay = OverlayWindow(img_data)
        overlay.position_changed.connect(self.on_overlay_moved)
        overlay.disable_requested.connect(self.on_overlay_disable)
        overlay.toggle_lock_requested.connect(self.on_overlay_toggle_lock)
        overlay.show_main_requested.connect(self.show_main_window)
        overlay.scale_change_requested.connect(self.change_scale)
        overlay.open_scale_dialog_requested.connect(self.on_open_scale_dialog)
        overlay.bring_to_front_requested.connect(self.bring_overlay_to_front)
        overlay.send_to_back_requested.connect(self.send_overlay_to_back)
        overlay.show()
        self.overlays[img_data["id"]] = overlay

    def on_overlay_disable(self, image_id):
        """Handle overlay disable request from right-click menu"""
        # Disable the image
        for img in self.config.get("images", []):
            if img["id"] == image_id:
                img["enabled"] = False
                save_config(self.config)
                break
        # Close the overlay (delayed to avoid crash during context menu)
        if image_id in self.overlays:
            overlay = self.overlays.pop(image_id)
            overlay.cleanup()
            overlay.hide()
            QTimer.singleShot(0, overlay.deleteLater)
        # Update UI
        self.refresh_image_list()

    def on_overlay_moved(self, image_id, x, y):
        """Handle overlay position change"""
        for img in self.config.get("images", []):
            if img["id"] == image_id:
                img["x"] = x
                img["y"] = y
                save_config(self.config)
                break

    def on_overlay_toggle_lock(self, image_id):
        """Toggle overlay lock (drag enable/disable)"""
        for img in self.config.get("images", []):
            if img["id"] == image_id:
                is_locked = img.get("locked", False)
                img["locked"] = not is_locked
                save_config(self.config)

                # Update overlay
                if image_id in self.overlays:
                    self.overlays[image_id].image_data["locked"] = not is_locked
                break

    def bring_overlay_to_front(self, image_id):
        """Bring overlay to front (highest z-order among topmost images)"""
        images = self.config.get("images", [])
        # Find max z_order among topmost images
        max_z = 0
        for img in images:
            if img.get("position") == "top":
                max_z = max(max_z, img.get("z_order", 0))

        # Set this image's z_order to max + 1
        for img in images:
            if img["id"] == image_id:
                img["z_order"] = max_z + 1
                save_config(self.config)
                QTimer.singleShot(50, self.refresh_topmost_overlays)
                break

    def send_overlay_to_back(self, image_id):
        """Send overlay to back (lowest z-order among topmost images)"""
        images = self.config.get("images", [])
        # Find min z_order among topmost images
        min_z = 0
        for img in images:
            if img.get("position") == "top":
                min_z = min(min_z, img.get("z_order", 0))

        # Set this image's z_order to min - 1
        for img in images:
            if img["id"] == image_id:
                img["z_order"] = min_z - 1
                save_config(self.config)
                QTimer.singleShot(50, self.refresh_topmost_overlays)
                break

    def show_main_window(self):
        """Show main settings window (restoring it if minimized)"""
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def on_open_scale_dialog(self, image_id):
        """Open scale dialog for specific image from overlay context menu"""
        self.show_main_window()
        # Find the image card and trigger scale dialog
        for i in range(self.image_list_layout.count() - 1):
            widget = self.image_list_layout.itemAt(i).widget()
            if isinstance(widget, ImageCard) and widget.image_id == image_id:
                widget.on_scale_click()
                break

    def add_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "이미지 선택", "", "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)"
        )

        if path:
            # Get image dimensions using QImage
            img = QImage(path)
            if img.isNull():
                QMessageBox.warning(
                    self, "Kiwimage", "이미지를 불러올 수 없습니다.\n파일이 손상되었거나 지원하지 않는 형식입니다."
                )
                return
            width, height = img.width(), img.height()

            # Calculate initial scale
            screen = QApplication.primaryScreen().geometry()
            max_width = screen.width() * 0.3
            max_height = screen.height() * 0.3

            scale_w = (max_width / width) * 100
            scale_h = (max_height / height) * 100
            initial_scale = min(scale_w, scale_h, 100)
            initial_scale = max(10, int(initial_scale))

            img_data = {
                "id": uuid.uuid4().hex,
                "path": path,
                "name": os.path.basename(path),
                "width": width,
                "height": height,
                "scale": initial_scale,
                "position": "bottom",
                "enabled": True,
                "x": None,
                "y": None,
            }

            if "images" not in self.config:
                self.config["images"] = []
            self.config["images"].append(img_data)
            save_config(self.config)

            self.refresh_image_list()
            self.create_overlay(img_data)

    def delete_image(self, image_id):
        # Close overlay (delayed to avoid potential crashes)
        if image_id in self.overlays:
            overlay = self.overlays.pop(image_id)
            overlay.cleanup()
            overlay.hide()
            QTimer.singleShot(0, overlay.deleteLater)

        # Remove from config
        self.config["images"] = [
            img for img in self.config.get("images", []) if img["id"] != image_id
        ]
        save_config(self.config)
        self.refresh_image_list()

    def toggle_image(self, image_id, enabled):
        for img in self.config.get("images", []):
            if img["id"] == image_id:
                img["enabled"] = enabled
                save_config(self.config)

                if enabled:
                    if image_id not in self.overlays:
                        self.create_overlay(img)
                        if img.get("position") == "top":
                            QTimer.singleShot(100, self.refresh_topmost_overlays)
                else:
                    if image_id in self.overlays:
                        overlay = self.overlays.pop(image_id)
                        overlay.cleanup()
                        overlay.hide()
                        QTimer.singleShot(0, overlay.deleteLater)
                break

    def change_position(self, image_id, position):
        for img in self.config.get("images", []):
            if img["id"] == image_id:
                img["position"] = position
                save_config(self.config)

                if image_id in self.overlays:
                    self.overlays[image_id].update_position_mode(position)
                    # Refresh z-order after position change
                    QTimer.singleShot(100, self.refresh_topmost_overlays)
                break

    def preview_scale(self, image_id, scale):
        """Preview scale change in real-time without saving to config"""
        for img in self.config.get("images", []):
            if img["id"] == image_id:
                if image_id in self.overlays:
                    overlay = self.overlays[image_id]

                    # Store original state on first preview call
                    if not hasattr(overlay, "_preview_origin"):
                        # Use overlay's actual position (handles None values)
                        pos = overlay.pos()
                        overlay._preview_origin = {
                            "x": pos.x(),
                            "y": pos.y(),
                            "scale": img.get("scale", 100),
                        }

                    # Calculate from original state
                    origin = overlay._preview_origin
                    original_scale = origin["scale"] / 100.0
                    new_scale = scale / 100.0
                    original_width = img.get("width", 100)
                    original_height = img.get("height", 100)

                    # Original dimensions and center
                    orig_display_width = int(original_width * original_scale)
                    orig_display_height = int(original_height * original_scale)
                    center_x = origin["x"] + orig_display_width // 2
                    center_y = origin["y"] + orig_display_height // 2

                    # New dimensions and position
                    new_width = int(original_width * new_scale)
                    new_height = int(original_height * new_scale)
                    new_x = center_x - new_width // 2
                    new_y = center_y - new_height // 2

                    # Update overlay's image_data for preview
                    overlay.image_data["scale"] = scale
                    overlay.image_data["x"] = new_x
                    overlay.image_data["y"] = new_y

                    # Reload and reposition (use preview_mode for GIF stability)
                    overlay.load_image(preview_mode=True)
                    overlay.move(new_x, new_y)
                    overlay.update()
                break

    def clear_preview_state(self, image_id):
        """Clear preview origin state after dialog closes"""
        if image_id in self.overlays:
            overlay = self.overlays[image_id]
            if hasattr(overlay, "_preview_origin"):
                delattr(overlay, "_preview_origin")

    def change_scale(self, image_id, scale):
        for img in self.config.get("images", []):
            if img["id"] == image_id:
                # Get current overlay position
                if image_id in self.overlays:
                    overlay = self.overlays[image_id]
                    img["x"] = overlay.pos().x()
                    img["y"] = overlay.pos().y()

                img["scale"] = scale
                save_config(self.config)

                if image_id in self.overlays:
                    overlay = self.overlays[image_id]
                    is_gif = img.get("path", "").lower().endswith(".gif")

                    if is_gif and overlay.movie is not None:
                        # overlay.image_data is the same dict as img, so scale
                        # is already up to date; setScaledSize is idempotent,
                        # so apply unconditionally (covers both the preview
                        # path and direct context-menu changes)
                        overlay.load_image(preview_mode=True)
                    else:
                        # Static image: recreate overlay
                        overlay = self.overlays.pop(image_id)
                        overlay.cleanup()
                        overlay.hide()
                        overlay.deleteLater()
                        if img.get("enabled", True):
                            QTimer.singleShot(
                                0, lambda i=image_id: self.recreate_overlay(i)
                            )
                break

    def change_image(self, image_id, path, name, width, height):
        """Change image file for an existing entry"""
        for img in self.config.get("images", []):
            if img["id"] == image_id:
                img["path"] = path
                img["name"] = name
                img["width"] = width
                img["height"] = height
                save_config(self.config)

                # Recreate overlay with new image
                if image_id in self.overlays:
                    overlay = self.overlays.pop(image_id)
                    overlay.cleanup()
                    overlay.hide()
                    overlay.deleteLater()
                    if img.get("enabled", True):
                        # Delay creation to ensure proper cleanup
                        QTimer.singleShot(
                            0, lambda i=image_id: self.recreate_overlay(i)
                        )
                break

    def toggle_autostart(self):
        new_state = not self.config.get("autoStart", False)

        # Update registry first; only persist and reflect state on success
        if not self.set_autostart(new_state):
            QMessageBox.warning(
                self,
                "Kiwimage",
                "시작 프로그램 설정에 실패했습니다.\n잠시 후 다시 시도해주세요.",
            )
            return

        self.config["autoStart"] = new_state
        save_config(self.config)

        self.autostart_btn.setText(
            f"시작 프로그램으로 설정하기  |  {'ON' if new_state else 'OFF'}"
        )
        self.update_autostart_style()

    def repair_autostart_path(self):
        """If autostart is ON but the Run entry points at another exe path
        (app was moved/renamed), re-register the current path."""
        if not (self.config.get("autoStart") and getattr(sys, "frozen", False)):
            return
        try:
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_QUERY_VALUE,
            )
            try:
                registered, _ = winreg.QueryValueEx(key, "Kiwimage")
            finally:
                winreg.CloseKey(key)
        except OSError:
            return
        if autostart_path_differs(registered, sys.executable):
            self.set_autostart(True)

    def set_autostart(self, enabled):
        """Add or remove app from Windows startup. Returns True on success."""
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        app_name = "Kiwimage"

        try:
            # Get executable path (quoted - unquoted paths with spaces break at launch)
            if getattr(sys, "frozen", False):
                exe_path = f'"{sys.executable}"'
            else:
                exe_path = f'"{sys.executable}" "{os.path.abspath(__file__)}"'

            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE
            )

            try:
                if enabled:
                    winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, exe_path)
                else:
                    try:
                        winreg.DeleteValue(key, app_name)
                    except FileNotFoundError:
                        pass
            finally:
                winreg.CloseKey(key)
            return True
        except OSError:
            return False

    def show_help(self):
        dialog = HelpDialog(self)
        dialog.exec_()

    def show_credit(self):
        dialog = CreditDialog(self)
        dialog.exec_()

    def closeEvent(self, event):
        # Hide to tray instead of closing
        event.ignore()
        self.hide()


def main():
    app = QApplication(sys.argv)

    # Set application icon for taskbar
    if os.path.exists(APP_ICON_PATH):
        app.setWindowIcon(QIcon(APP_ICON_PATH))

    # Single instance check - try to connect to existing instance first
    socket = QLocalSocket()
    socket.connectToServer("KiwimageApp")
    if socket.waitForConnected(500):
        # Another instance is running, send show signal and exit
        socket.write(b"show")
        socket.waitForBytesWritten()
        socket.disconnectFromServer()
        sys.exit(0)

    # No existing instance, create server for future connections
    server = QLocalServer()
    QLocalServer.removeServer("KiwimageApp")  # Clean up stale server
    server.listen("KiwimageApp")

    # Don't quit when window is closed (hide to tray instead)
    app.setQuitOnLastWindowClosed(False)

    # Load fonts
    load_fonts()

    window = MainWindow()

    # Handle incoming connections from new instances
    def on_new_connection():
        # A connection itself means "show the window" - don't block the GUI
        # thread waiting for payload from the peer
        client = server.nextPendingConnection()
        if client:
            client.close()
        window.show_main_window()

    server.newConnection.connect(on_new_connection)

    # Show main window on startup
    window.show()

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
