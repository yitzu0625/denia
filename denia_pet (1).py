# -*- coding: utf-8 -*-
"""
《鳴潮》達妮婭（Denia）桌面小寵物
功能：
1. 永遠保持在桌面最上層（無邊框透明視窗、可自由拖曳、系統匣圖示、右鍵選單）
2. 定時 30 分鐘提醒喝水（達妮婭慵懶 × 口是心非風格氣泡 + 專屬語音）
3. 偵測遊玩同一個遊戲過久（預設 60 分鐘）並提醒休息（Windows 前景視窗精準偵測）
4. 所有行為皆具備專屬聲音：
   - 優先播放 voices/ 資料夾中你放入的達妮婭語音（支援 .wav / .mp3 / .ogg / .m4a）
   - 同一種行為可放多個檔案（如 click_1.wav、click_2.wav）自動隨機輪播
   - 尚未放入音檔前，會自動使用內建為每個行為編寫的專屬柔音提示音，並可選用 pyttsx3 朗讀台詞
5. 內建雙形態切換（雙擊達妮婭或從右鍵切換）：
   - 布景之形（奶粉 × 冰藍星空）
   - 幻滅之形（深紫 × 虛質星光）

安裝需求：
    pip install PyQt6 psutil
    （選用，若想讓沒有音檔的行為也能自動語音朗讀：pip install pyttsx3）

執行方式：
    python denia_pet.py

自訂立繪（選用）：
    在同目錄建立 sprites/ 資料夾並放入透明背景 PNG 或 GIF：
    - sprites/idle.png 或 idle.gif              （平時待機 / 粉形態）
    - sprites/idle_dark.png 或 idle_dark.gif    （幻滅形態，選填）
    - sprites/remind.png 或 remind.gif          （提醒喝水/休息時表情，選填）

自訂達妮婭專屬語音（推薦）：
    在同目錄建立 voices/ 資料夾，依行為命名放入音檔（.wav / .mp3 / .ogg / .m4a 皆可）：
    - startup.wav / startup_1.mp3 ...      （啟動問候）
    - click.wav / click_1.mp3 ...          （點擊互動）
    - drag.wav / drag_1.mp3 ...            （被抓起拖曳）
    - water.wav / water_1.mp3 ...          （30 分鐘喝水提醒）
    - water_reset.wav / water_reset_1.mp3  （喝過水重置計時）
    - game.wav / game_1.mp3 ...            （遊戲玩太久提醒休息）
    - mode_switch.wav ...                  （切換布景 / 幻滅雙形態）
"""

import ctypes
import io
import json
import math
import random
import struct
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Dict, List, Optional

try:
    import psutil
except ImportError:
    psutil = None

try:
    import pyttsx3
except ImportError:
    pyttsx3 = None

from PyQt6.QtCore import QBuffer, QByteArray, QPoint, QRectF, Qt, QTimer, QUrl
from PyQt6.QtGui import (
    QAction,
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QMovie,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QSpinBox,
    QSystemTrayIcon,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

try:
    from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer

    HAS_MULTIMEDIA = True
except ImportError:
    HAS_MULTIMEDIA = False


# PyInstaller --onefile 相容路徑
APP_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
CONFIG_PATH = APP_DIR / "denia_config.json"
SPRITES_DIR = APP_DIR / "sprites"
VOICES_DIR = APP_DIR / "voices"
AUDIO_EXTS = (".wav", ".mp3", ".ogg", ".m4a")

DEFAULT_CONFIG = {
    "water_interval_minutes": 30,
    "game_limit_minutes": 60,
    "game_grace_minutes": 5,
    "check_interval_seconds": 20,
    "always_on_top": True,
    "play_sound": True,
    "use_tts_fallback": True,
    "volume": 85,  # 0~100
    "show_status_badge": True,
    "dark_form": False,  # False=布景之形(粉), True=幻滅之形(紫)
    "pet_size": 175,
    "pos_x": None,
    "pos_y": None,
    "game_keywords": [
        "client-win64-shipping",  # 鳴潮等 UE 遊戲常見執行檔
        "wuthering",
        "silverpalace",
        "genshinimpact",
        "yuanshen",
        "starrail",
        "honkai",
        "zenlesszonezero",
        "valorant",
        "league of legends",
        "cs2",
        "dota2",
        "eldenring",
        "cyberpunk2077",
        "minecraft",
        "javaw",
        "r5apex",
        "overwatch",
        "helldivers2",
        "palworld",
        "terraria",
        "stardew valley",
    ],
    "ignore_keywords": [
        "chrome",
        "msedge",
        "firefox",
        "discord",
        "steamwebhelper",
        "explorer",
        "code",
        "pycharm",
        "notepad",
    ],
}

STARTUP_MESSAGES = [
    "呼啊……我就在角落陪你摸魚吧。別忘了每 30 分鐘喝水哦。",
    "總算把我叫出來了？先說好，我可不是特別擔心你喔。",
]

WATER_MESSAGES = [
    "已經過了 30 分鐘囉……哼，才不是擔心你呢，只是順便提醒你喝口水。",
    "你看起來乾巴巴的，快去喝水啦，不然等一下又要沒精神了。",
    "摸魚時間到——先喝杯水再繼續盯著螢幕吧。",
    "泡影都要散掉囉，快去補充一點水分。",
]

WATER_RESET_MESSAGES = [
    "嗯，算你乖乖聽話了。計時器幫你重設好囉。",
    "喝過水了對吧？好吧，那就再陪你 30 分鐘。",
]

GAME_MESSAGES = [
    "你已經一直玩「{game}」{mins} 分鐘了……連我都覺得有點累了，先休息一下吧？",
    "喂，「{game}」已經 {mins} 分鐘了喔。再不起來動一動，我可要搗蛋了。",
    "玩了 {mins} 分鐘的「{game}」……眼睛不酸嗎？去喝口水、伸個懶腰啦。",
]

CLICK_MESSAGES = [
    "幹嘛一直戳我啦……我又不是什麼好欺負的學生。",
    "呼啊，好睏……有什麼事嗎，漂泊者？",
    "哼哼，想要我的注意就直說嘛，不用偷偷點來點去。",
    "偶爾停下來看看我也沒什麼不好呢。",
]

DRAG_MESSAGES = [
    "哇、別隨便拎著我晃來晃去啦！",
    "欸？要搬家了嗎？輕一點哦……",
]

MODE_SWITCH_MESSAGES = {
    True: "切換成【幻滅之形】了……可別被我的另一面嚇到喔。",
    False: "還是【布景之形】比較適合用來摸魚對吧？",
}

# 每個行為的專屬內建音符旋律 (頻率Hz, 時長秒) — 在還沒放入 voices/ 音檔時使用
ACTION_CHIMES: Dict[str, List[tuple]] = {
    "startup": [(523.25, 0.11), (659.25, 0.11), (783.99, 0.18)],
    "click": [(740.0, 0.08), (987.77, 0.10)],
    "drag": [(440.0, 0.07), (587.33, 0.09)],
    "water": [(587.33, 0.12), (880.0, 0.12), (1174.66, 0.22)],
    "water_reset": [(659.25, 0.09), (783.99, 0.14)],
    "game": [(493.88, 0.14), (440.0, 0.14), (392.0, 0.26)],
    "mode_switch": [(554.37, 0.09), (659.25, 0.09), (830.61, 0.16)],
}


def load_config() -> dict:
    config = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                config.update(loaded)
        except Exception:
            pass
    else:
        save_config(config)
    return config


def save_config(config: dict) -> None:
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def get_foreground_process_name_windows() -> Optional[str]:
    """在 Windows 上取得目前作用中（前景）視窗的執行檔名稱。"""
    if sys.platform != "win32":
        return None
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value or psutil is None:
            return None
        return psutil.Process(pid.value).name()
    except Exception:
        return None


def detect_active_game(config: dict) -> Optional[str]:
    """偵測目前是否正在遊玩遊戲。"""
    if psutil is None:
        return None
    keywords = [k.strip().lower() for k in config.get("game_keywords", []) if k.strip()]
    ignores = [k.strip().lower() for k in config.get("ignore_keywords", []) if k.strip()]
    if not keywords:
        return None

    def match_name(name: str) -> Optional[str]:
        low = name.lower()
        if any(ig in low for ig in ignores):
            return None
        for kw in keywords:
            if kw in low:
                return name[:-4] if low.endswith(".exe") else name
        return None

    fg = get_foreground_process_name_windows()
    if fg:
        return match_name(fg)

    try:
        for proc in psutil.process_iter(["name"]):
            hit = match_name(proc.info.get("name") or "")
            if hit:
                return hit
    except Exception:
        pass
    return None


def synth_chime_wav_bytes(notes: List[tuple], volume: float = 0.35) -> bytes:
    """產生柔和水波/星光音色的 WAV 位元組，作為每個行為的專屬內建音效。"""
    sample_rate = 22050
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for freq, dur in notes:
            n = int(sample_rate * dur)
            for i in range(n):
                t = i / sample_rate
                env = min(1.0, i / (sample_rate * 0.015)) * math.exp(-t * 6.5)
                # 基頻 + 柔和泛音
                sample = (
                    math.sin(2.0 * math.pi * freq * t) * 0.72
                    + math.sin(2.0 * math.pi * freq * 2.0 * t) * 0.22
                ) * env * volume
                val = max(-32767, min(32767, int(sample * 32767)))
                frames.extend(struct.pack("<h", val))
        wf.writeframes(frames)
    return buf.getvalue()


class DeniaVoiceManager:
    """達妮婭專屬聲音管理：優先播放 voices/ 自訂語音，否則播放專屬音效或 TTS。"""

    def __init__(self, config: dict):
        self.config = config
        self._player = None
        self._audio_out = None
        if HAS_MULTIMEDIA:
            self._player = QMediaPlayer()
            self._audio_out = QAudioOutput()
            self._player.setAudioOutput(self._audio_out)
            self.set_volume(int(config.get("volume", 85)))
        self._tts_lock = threading.Lock()
        self._chime_cache: Dict[str, bytes] = {}
        self._ensure_voices_folder_readme()

    def _ensure_voices_folder_readme(self) -> None:
        """若 voices/ 不存在則順手建立說明，方便使用者直接丟進語音檔。"""
        if not VOICES_DIR.exists():
            try:
                VOICES_DIR.mkdir(parents=True, exist_ok=True)
                guide = VOICES_DIR / "語音命名說明.txt"
                guide.write_text(
                    "把達妮婭的語音檔（.wav / .mp3 / .ogg / .m4a）放進這個資料夾即可自動播放！\n"
                    "同一種行為可以放多個檔（加數字後綴會隨機播放）：\n\n"
                    "- startup.wav / startup_1.mp3        （啟動問候）\n"
                    "- click.wav / click_1.mp3            （點擊互動）\n"
                    "- drag.wav / drag_1.mp3              （抓起拖曳）\n"
                    "- water.wav / water_1.mp3            （30 分鐘喝水提醒）\n"
                    "- water_reset.wav / water_reset_1.mp3（喝水重置計時）\n"
                    "- game.wav / game_1.mp3              （玩同一遊戲太久提醒休息）\n"
                    "- mode_switch.wav                    （切換布景 / 幻滅雙形態）\n",
                    encoding="utf-8",
                )
            except Exception:
                pass

    def set_volume(self, vol_0_100: int) -> None:
        if self._audio_out is not None:
            self._audio_out.setVolume(max(0.0, min(1.0, vol_0_100 / 100.0)))

    def _find_voice_files(self, action: str) -> List[Path]:
        if not VOICES_DIR.exists():
            return []
        matches: List[Path] = []
        for f in VOICES_DIR.iterdir():
            if not f.is_file() or f.suffix.lower() not in AUDIO_EXTS:
                continue
            stem = f.stem.lower()
            if stem == action or stem.startswith(f"{action}_"):
                matches.append(f)
        return matches

    def play(self, action: str, fallback_text: str = "") -> bool:
        """
        播放指定行為的專屬聲音。
        回傳 True 表示成功找到並播放自訂語音檔。
        """
        if not self.config.get("play_sound", True):
            return False

        # 1) 優先尋找 voices/ 中達妮婭專屬語音檔
        files = self._find_voice_files(action)
        if files:
            chosen = random.choice(files)
            self._play_file(chosen)
            return True

        # 2) 無自訂音檔時：播放該行為專屬的內建柔音旋律
        self._play_chime(action)

        # 3) 若啟用且有安裝 pyttsx3，同時以本機 TTS 輕聲唸出提醒台詞（限重要提醒）
        if (
            self.config.get("use_tts_fallback", True)
            and pyttsx3 is not None
            and fallback_text
            and action in ("water", "game", "startup")
        ):
            self._speak_tts_async(fallback_text.replace("\n", " "))

        return False

    def _play_file(self, path: Path) -> None:
        if self._player is not None:
            self._player.stop()
            self._player.setSource(QUrl.fromLocalFile(str(path)))
            self.set_volume(int(self.config.get("volume", 85)))
            self._player.play()
            return
        # Windows 無 QtMultimedia 時的 .wav 退回方案
        if sys.platform == "win32" and path.suffix.lower() == ".wav":
            try:
                import winsound

                winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            except Exception:
                QApplication.beep()

    def _play_chime(self, action: str) -> None:
        notes = ACTION_CHIMES.get(action, ACTION_CHIMES["click"])
        vol = max(0.05, min(1.0, int(self.config.get("volume", 85)) / 100.0)) * 0.42
        wav_bytes = self._chime_cache.get(action)
        if wav_bytes is None:
            wav_bytes = synth_chime_wav_bytes(notes, volume=vol)
            self._chime_cache[action] = wav_bytes

        if sys.platform == "win32":
            try:
                import winsound

                winsound.PlaySound(wav_bytes, winsound.SND_MEMORY | winsound.SND_ASYNC)
                return
            except Exception:
                pass
        QApplication.beep()

    def _speak_tts_async(self, text: str) -> None:
        def worker():
            if not self._tts_lock.acquire(blocking=False):
                return
            try:
                engine = pyttsx3.init()
                engine.setProperty("volume", max(0.1, min(1.0, int(self.config.get("volume", 85)) / 100.0)))
                engine.setProperty("rate", 172)
                # 優先挑選中文女性語音
                for v in engine.getProperty("voices"):
                    vinfo = f"{v.name} {v.id}".lower()
                    if any(k in vinfo for k in ("chinese", "zh", "huihui", "hsiaochen", "meijia", "yating")):
                        engine.setProperty("voice", v.id)
                        break
                engine.say(text)
                engine.runAndWait()
            except Exception:
                pass
            finally:
                self._tts_lock.release()

        threading.Thread(target=worker, daemon=True).start()


class SpeechBubble(QWidget):
    """達妮婭頭上的提醒對話氣泡（點擊即可關閉）。"""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._accent = QColor("#F29EB8")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 20)

        self.title_label = QLabel("達妮婭")
        self.title_label.setFont(QFont("Microsoft JhengHei", 9, QFont.Weight.Bold))
        self.title_label.setStyleSheet("color: #FFC6D9; background: transparent;")

        self.label = QLabel("")
        self.label.setWordWrap(True)
        self.label.setMaximumWidth(240)
        self.label.setFont(QFont("Microsoft JhengHei", 10))
        self.label.setStyleSheet("color: #F7F3F8; background: transparent;")

        self.hint_label = QLabel("點擊關閉")
        self.hint_label.setFont(QFont("Microsoft JhengHei", 8))
        self.hint_label.setStyleSheet("color: #B4A9BA; background: transparent;")
        self.hint_label.setAlignment(Qt.AlignmentFlag.AlignRight)

        layout.addWidget(self.title_label)
        layout.addWidget(self.label)
        layout.addWidget(self.hint_label)

        self.auto_hide_timer = QTimer(self)
        self.auto_hide_timer.setSingleShot(True)
        self.auto_hide_timer.timeout.connect(self.hide)

    def show_message(
        self,
        text: str,
        anchor_rect_center_x: int,
        anchor_top_y: int,
        accent_hex: str = "#F29EB8",
        auto_hide_ms: int = 14000,
    ) -> None:
        self._accent = QColor(accent_hex)
        self.title_label.setStyleSheet(f"color: {accent_hex}; background: transparent;")
        self.label.setText(text)
        self.adjustSize()

        x = anchor_rect_center_x - self.width() // 2
        y = anchor_top_y - self.height() + 4

        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = max(geo.left() + 8, min(x, geo.right() - self.width() - 8))
            if y < geo.top() + 8:
                y = anchor_top_y + 195

        self.move(x, y)
        self.show()
        self.raise_()

        if auto_hide_ms > 0:
            self.auto_hide_timer.start(auto_hide_ms)
        else:
            self.auto_hide_timer.stop()

    def mousePressEvent(self, event):
        self.auto_hide_timer.stop()
        self.hide()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(2, 2, self.width() - 4, self.height() - 14)
        path = QPainterPath()
        path.addRoundedRect(rect, 13, 13)

        tail_x = self.width() / 2
        path.moveTo(tail_x - 8, rect.bottom())
        path.lineTo(tail_x, rect.bottom() + 9)
        path.lineTo(tail_x + 8, rect.bottom())

        painter.setBrush(QColor(26, 22, 36, 240))
        painter.setPen(QPen(self._accent, 1.8))
        painter.drawPath(path)


class SettingsDialog(QDialog):
    """達妮婭桌寵設定視窗。"""

    def __init__(self, config: dict, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("達妮婭桌寵設定")
        self.setMinimumWidth(390)
        self.config = dict(config)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.water_spin = QSpinBox()
        self.water_spin.setRange(1, 240)
        self.water_spin.setValue(int(config.get("water_interval_minutes", 30)))
        self.water_spin.setSuffix(" 分鐘")
        form.addRow("喝水提醒間隔：", self.water_spin)

        self.game_spin = QSpinBox()
        self.game_spin.setRange(1, 480)
        self.game_spin.setValue(int(config.get("game_limit_minutes", 60)))
        self.game_spin.setSuffix(" 分鐘")
        form.addRow("同一遊戲連續遊玩上限：", self.game_spin)

        self.grace_spin = QSpinBox()
        self.grace_spin.setRange(1, 60)
        self.grace_spin.setValue(int(config.get("game_grace_minutes", 5)))
        self.grace_spin.setSuffix(" 分鐘")
        form.addRow("切換/關閉遊戲寬限時間：", self.grace_spin)

        self.vol_spin = QSpinBox()
        self.vol_spin.setRange(0, 100)
        self.vol_spin.setValue(int(config.get("volume", 85)))
        self.vol_spin.setSuffix(" %")
        form.addRow("達妮婭音量：", self.vol_spin)

        self.size_spin = QSpinBox()
        self.size_spin.setRange(110, 480)
        self.size_spin.setValue(int(config.get("pet_size", 175)))
        self.size_spin.setSuffix(" px")
        form.addRow("桌寵大小：", self.size_spin)

        self.keywords_edit = QTextEdit()
        self.keywords_edit.setPlainText("\n".join(config.get("game_keywords", [])))
        self.keywords_edit.setMaximumHeight(130)
        form.addRow("監測遊戲關鍵字\n（每行一個）：", self.keywords_edit)

        layout.addLayout(form)

        tip = QLabel(
            "專屬語音：將達妮婭的 .wav / .mp3 / .ogg 音檔放入 voices/ 資料夾即可自動取代內建音效。\n"
            "鳴潮 PC 執行檔預設包含 client-win64-shipping 與 wuthering。"
        )
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #666; font-size: 11px;")
        layout.addWidget(tip)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_updated_config(self) -> dict:
        kws = [
            line.strip().lower()
            for line in self.keywords_edit.toPlainText().splitlines()
            if line.strip()
        ]
        self.config["water_interval_minutes"] = self.water_spin.value()
        self.config["game_limit_minutes"] = self.game_spin.value()
        self.config["game_grace_minutes"] = self.grace_spin.value()
        self.config["volume"] = self.vol_spin.value()
        self.config["pet_size"] = self.size_spin.value()
        self.config["game_keywords"] = kws
        return self.config


class DeniaDesktopPet(QWidget):
    """達妮婭桌面小寵物主視窗。"""

    def __init__(self):
        super().__init__()
        self.config = load_config()
        self.voice = DeniaVoiceManager(self.config)

        self._drag_pos: Optional[QPoint] = None
        self._drag_moved = False
        self._drag_sound_played = False
        self._anim_phase = 0.0
        self._bounce_t = 0.0
        self._mood = "idle"  # idle | water | game
        self._dark_form = bool(self.config.get("dark_form", False))

        self._water_elapsed_seconds = 0
        self._current_game: Optional[str] = None
        self._game_start_ts: Optional[float] = None
        self._last_seen_game_ts: Optional[float] = None
        self._last_game_alert_ts: Optional[float] = None

        # 自訂立繪快取
        self._movies: Dict[str, QMovie] = {}
        self._pixmaps: Dict[str, QPixmap] = {}
        self._load_custom_sprites()

        self.bubble = SpeechBubble()

        self._apply_window_flags()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._apply_size()
        self._restore_position()
        self._init_tray_icon()

        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._tick_animation)
        self.anim_timer.start(33)

        self.water_timer = QTimer(self)
        self.water_timer.timeout.connect(self._tick_water)
        self.water_timer.start(1000)

        self.game_timer = QTimer(self)
        self.game_timer.timeout.connect(self._check_game)
        check_ms = max(5, int(self.config.get("check_interval_seconds", 20))) * 1000
        self.game_timer.start(check_ms)

        QTimer.singleShot(700, self._greet_on_startup)

    def _greet_on_startup(self) -> None:
        mins = int(self.config.get("water_interval_minutes", 30))
        msg = random.choice(STARTUP_MESSAGES).replace("30", str(mins))
        self.voice.play("startup", msg)
        self._say(msg, "#F29EB8" if not self._dark_form else "#C495FF", 9000)

    def _apply_window_flags(self) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.config.get("always_on_top", True):
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    def _apply_size(self) -> None:
        size = int(self.config.get("pet_size", 175))
        badge_h = 32 if self.config.get("show_status_badge", True) else 0
        self.resize(size, size + badge_h)

    def _restore_position(self) -> None:
        px = self.config.get("pos_x")
        py = self.config.get("pos_y")
        if isinstance(px, int) and isinstance(py, int):
            self.move(px, py)
            return
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            self.move(geo.right() - self.width() - 40, geo.bottom() - self.height() - 30)

    def _load_custom_sprites(self) -> None:
        if not SPRITES_DIR.exists():
            return
        for key in ("idle", "idle_dark", "remind"):
            gif_path = SPRITES_DIR / f"{key}.gif"
            png_path = SPRITES_DIR / f"{key}.png"
            if gif_path.exists():
                m = QMovie(str(gif_path))
                m.start()
                self._movies[key] = m
            elif png_path.exists():
                pix = QPixmap(str(png_path))
                if not pix.isNull():
                    self._pixmaps[key] = pix

    def _init_tray_icon(self) -> None:
        self.tray = QSystemTrayIcon(self)
        icon_pix = QPixmap(64, 64)
        icon_pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(icon_pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._draw_denia_chibi(p, 32, 34, 0.52, 0.0, False, False, False, False)
        p.end()
        self.tray.setIcon(QIcon(icon_pix))
        self.tray.setToolTip("達妮婭桌面小寵物")
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.setContextMenu(self._build_context_menu())
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show()
            self.raise_()

    def _build_context_menu(self) -> QMenu:
        menu = QMenu()
        water_left_min = max(
            0,
            int(self.config.get("water_interval_minutes", 30))
            - self._water_elapsed_seconds // 60,
        )
        info_w = QAction(f"距下次喝水：約 {water_left_min} 分鐘", menu)
        info_w.setEnabled(False)
        menu.addAction(info_w)

        if self._current_game and self._game_start_ts:
            played = int((time.time() - self._game_start_ts) // 60)
            info_g = QAction(f"遊玩中：{self._current_game}（{played} 分鐘）", menu)
        else:
            info_g = QAction("遊玩中：未偵測到遊戲", menu)
        info_g.setEnabled(False)
        menu.addAction(info_g)

        menu.addSeparator()

        act_form = QAction(
            "切換為「布景之形」（粉）" if self._dark_form else "切換為「幻滅之形」（紫）",
            menu,
        )
        act_form.triggered.connect(self._toggle_form)
        menu.addAction(act_form)

        act_reset_w = QAction("我喝過水了（重置計時）", menu)
        act_reset_w.triggered.connect(self._reset_water_timer)
        menu.addAction(act_reset_w)

        act_test_w = QAction("測試喝水提醒 + 聲音", menu)
        act_test_w.triggered.connect(self._trigger_water_reminder)
        menu.addAction(act_test_w)

        act_test_g = QAction("測試遊戲休息提醒 + 聲音", menu)
        act_test_g.triggered.connect(
            lambda: self._trigger_game_reminder("鳴潮", int(self.config.get("game_limit_minutes", 60)))
        )
        menu.addAction(act_test_g)

        menu.addSeparator()

        act_top = QAction("永遠保持在最上層", menu)
        act_top.setCheckable(True)
        act_top.setChecked(bool(self.config.get("always_on_top", True)))
        act_top.triggered.connect(self._toggle_always_on_top)
        menu.addAction(act_top)

        act_sound = QAction("開啟達妮婭聲音", menu)
        act_sound.setCheckable(True)
        act_sound.setChecked(bool(self.config.get("play_sound", True)))
        act_sound.triggered.connect(self._toggle_sound)
        menu.addAction(act_sound)

        act_badge = QAction("顯示迷你倒數標示", menu)
        act_badge.setCheckable(True)
        act_badge.setChecked(bool(self.config.get("show_status_badge", True)))
        act_badge.triggered.connect(self._toggle_badge)
        menu.addAction(act_badge)

        act_add_game = QAction("新增目前前景程式到遊戲清單…", menu)
        act_add_game.triggered.connect(self._quick_add_game)
        menu.addAction(act_add_game)

        act_settings = QAction("設定時間、音量與遊戲清單…", menu)
        act_settings.triggered.connect(self._open_settings)
        menu.addAction(act_settings)

        menu.addSeparator()

        act_quit = QAction("退出達妮婭", menu)
        act_quit.triggered.connect(self._quit_app)
        menu.addAction(act_quit)

        return menu

    def _toggle_form(self) -> None:
        self._dark_form = not self._dark_form
        self.config["dark_form"] = self._dark_form
        save_config(self.config)
        self._bounce_t = 1.0
        msg = MODE_SWITCH_MESSAGES[self._dark_form]
        self.voice.play("mode_switch", msg)
        self._say(msg, "#C495FF" if self._dark_form else "#F29EB8", 6500)
        self.update()

    def _toggle_always_on_top(self, checked: bool) -> None:
        self.config["always_on_top"] = checked
        save_config(self.config)
        self._apply_window_flags()
        self.show()
        self.raise_()

    def _toggle_sound(self, checked: bool) -> None:
        self.config["play_sound"] = checked
        save_config(self.config)

    def _toggle_badge(self, checked: bool) -> None:
        self.config["show_status_badge"] = checked
        save_config(self.config)
        self._apply_size()
        self.update()

    def _reset_water_timer(self) -> None:
        self._water_elapsed_seconds = 0
        self._mood = "idle"
        self._bounce_t = 1.0
        msg = random.choice(WATER_RESET_MESSAGES)
        self.voice.play("water_reset", msg)
        self._say(msg, "#7AD1F5", 5500)

    def _quick_add_game(self) -> None:
        suggested = get_foreground_process_name_windows() or ""
        if suggested.lower().endswith(".exe"):
            suggested = suggested[:-4]
        text, ok = QInputDialog.getText(
            self,
            "新增監測遊戲",
            "輸入遊戲執行檔名稱（小寫部分符合即可）：",
            QLineEdit.EchoMode.Normal,
            suggested.lower(),
        )
        if ok and text.strip():
            kw = text.strip().lower()
            kws = self.config.get("game_keywords", [])
            if kw not in kws:
                kws.append(kw)
                self.config["game_keywords"] = kws
                save_config(self.config)
            self._say(f"記下來囉，之後會幫你盯著「{kw}」。", "#F29EB8", 6000)

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.config, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.config = dlg.get_updated_config()
            save_config(self.config)
            self.voice.config = self.config
            self.voice.set_volume(int(self.config.get("volume", 85)))
            self._apply_size()
            self._say("設定都幫你更新好了。", "#F29EB8", 4500)

    def _quit_app(self) -> None:
        self.config["pos_x"] = self.x()
        self.config["pos_y"] = self.y()
        save_config(self.config)
        self.bubble.hide()
        self.tray.hide()
        QApplication.quit()

    def _say(self, text: str, accent_hex: str = "#F29EB8", auto_hide_ms: int = 12000) -> None:
        self.bubble.show_message(text, self.x() + self.width() // 2, self.y(), accent_hex, auto_hide_ms)

    def _tick_animation(self) -> None:
        self._anim_phase += 0.075
        if self._bounce_t > 0.0:
            self._bounce_t = max(0.0, self._bounce_t - 0.055)
        self.update()

    def _tick_water(self) -> None:
        self._water_elapsed_seconds += 1
        interval_sec = max(1, int(self.config.get("water_interval_minutes", 30))) * 60
        if self._water_elapsed_seconds >= interval_sec:
            self._water_elapsed_seconds = 0
            self._trigger_water_reminder()

    def _trigger_water_reminder(self) -> None:
        msg = random.choice(WATER_MESSAGES)
        self._mood = "water"
        self._bounce_t = 1.0
        self.voice.play("water", msg)
        self._say(msg, "#7AD1F5", 20000)
        if self.tray.isVisible():
            self.tray.showMessage("達妮婭提醒你喝水", msg, QSystemTrayIcon.MessageIcon.Information, 5000)
        QTimer.singleShot(12000, self._reset_mood)

    def _check_game(self) -> None:
        now = time.time()
        detected = detect_active_game(self.config)
        grace_sec = max(1, int(self.config.get("game_grace_minutes", 5))) * 60
        limit_sec = max(1, int(self.config.get("game_limit_minutes", 60))) * 60

        if detected:
            self._last_seen_game_ts = now
            if self._current_game != detected:
                self._current_game = detected
                self._game_start_ts = now
                self._last_game_alert_ts = None
            else:
                elapsed = now - (self._game_start_ts or now)
                if elapsed >= limit_sec:
                    if self._last_game_alert_ts is None or (now - self._last_game_alert_ts) >= 900:
                        self._last_game_alert_ts = now
                        self._trigger_game_reminder(detected, int(elapsed // 60))
        elif self._current_game and self._last_seen_game_ts:
            if (now - self._last_seen_game_ts) >= grace_sec:
                self._current_game = None
                self._game_start_ts = None
                self._last_seen_game_ts = None
                self._last_game_alert_ts = None

    def _trigger_game_reminder(self, game_name: str, mins: int) -> None:
        msg = random.choice(GAME_MESSAGES).format(game=game_name, mins=mins)
        self._mood = "game"
        self._bounce_t = 1.0
        self.voice.play("game", msg)
        self._say(msg, "#E95D7A", 24000)
        if self.tray.isVisible():
            self.tray.showMessage("達妮婭提醒你休息", msg, QSystemTrayIcon.MessageIcon.Warning, 6000)
        QTimer.singleShot(12000, self._reset_mood)

    def _reset_mood(self) -> None:
        self._mood = "idle"

    # ── 滑鼠互動 ────────────────────────────────────────────────────────
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._drag_moved = False
            self._drag_sound_played = False
        elif event.button() == Qt.MouseButton.RightButton:
            self._build_context_menu().exec(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton and self._drag_pos is not None:
            new_pos = event.globalPosition().toPoint() - self._drag_pos
            if (new_pos - self.pos()).manhattanLength() > 5:
                self._drag_moved = True
                if not self._drag_sound_played:
                    self._drag_sound_played = True
                    msg = random.choice(DRAG_MESSAGES)
                    self.voice.play("drag", msg)
                    self._say(msg, "#C495FF" if self._dark_form else "#F29EB8", 3500)
            self.move(new_pos)
            if self.bubble.isVisible():
                self.bubble.move(
                    self.x() + self.width() // 2 - self.bubble.width() // 2,
                    self.y() - self.bubble.height() + 4,
                )

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if not self._drag_moved:
                self._bounce_t = 1.0
                msg = random.choice(CLICK_MESSAGES)
                self.voice.play("click", msg)
                self._say(msg, "#C495FF" if self._dark_form else "#F29EB8", 6500)
            else:
                self.config["pos_x"] = self.x()
                self.config["pos_y"] = self.y()
                save_config(self.config)
            self._drag_pos = None

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._toggle_form()

    # ── 繪製桌寵（優先自訂圖片，否則使用內建 Q 版達妮婭雙形態向量形象） ──
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        show_badge = bool(self.config.get("show_status_badge", True))
        badge_space = 32 if show_badge else 0
        body_h = max(100, self.height() - badge_space)

        is_remind = self._mood in ("water", "game")
        is_water = self._mood == "water"
        is_game = self._mood == "game"

        bob = math.sin(self._anim_phase * 0.85) * 3.0
        if self._bounce_t > 0.0:
            bob -= math.sin(self._bounce_t * math.pi) * 14.0
        if is_remind:
            bob -= abs(math.sin(self._anim_phase * 2.0)) * 4.5

        # 自訂圖片優先順序
        sprite_key = "remind" if (is_remind and ("remind" in self._movies or "remind" in self._pixmaps)) else (
            "idle_dark" if (self._dark_form and ("idle_dark" in self._movies or "idle_dark" in self._pixmaps)) else "idle"
        )

        drew_custom = False
        movie = self._movies.get(sprite_key)
        if movie and movie.isValid():
            frame = movie.currentPixmap()
            if not frame.isNull():
                scaled = frame.scaled(
                    self.width() - 10,
                    body_h - 14,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                p.drawPixmap((self.width() - scaled.width()) // 2, int((body_h - scaled.height()) // 2 + bob), scaled)
                drew_custom = True

        if not drew_custom and sprite_key in self._pixmaps:
            scaled = self._pixmaps[sprite_key].scaled(
                self.width() - 10,
                body_h - 14,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            p.drawPixmap((self.width() - scaled.width()) // 2, int((body_h - scaled.height()) // 2 + bob), scaled)
            drew_custom = True

        if not drew_custom:
            scale = min(self.width(), body_h) / 172.0
            self._draw_denia_chibi(
                p,
                self.width() / 2.0,
                body_h / 2.0 + 4 * scale + bob,
                scale,
                self._anim_phase,
                is_remind,
                is_water,
                is_game,
                self._dark_form,
                self._bounce_t,
            )

        if show_badge:
            self._draw_status_badge(p, body_h)

    def _draw_status_badge(self, p: QPainter, top_y: int) -> None:
        interval_sec = max(1, int(self.config.get("water_interval_minutes", 30))) * 60
        rem_sec = max(0, interval_sec - self._water_elapsed_seconds)
        water_text = f"💧 {rem_sec // 60:02d}:{rem_sec % 60:02d}"

        game_active = bool(self._current_game and self._game_start_ts)
        pills = [(water_text, QColor("#7AD1F5") if (self._mood == "water" or rem_sec < 180) else QColor("#F29EB8"))]
        if game_active:
            played = int((time.time() - self._game_start_ts) // 60)
            limit = int(self.config.get("game_limit_minutes", 60))
            pills.append((f"🎮 {played}m", QColor("#FF5C77") if played >= limit else QColor("#B98AFF")))

        p.setFont(QFont("Microsoft JhengHei", 8, QFont.Weight.Bold))
        fm = p.fontMetrics()
        widths = [fm.horizontalAdvance(t) + 16 for t, _ in pills]
        total_w = sum(widths) + 6 * (len(pills) - 1)
        x = (self.width() - total_w) / 2.0
        y = top_y + 4

        for (label, accent), pw in zip(pills, widths):
            rect = QRectF(x, y, pw, 20)
            p.setBrush(QColor(24, 20, 34, 224))
            p.setPen(QPen(accent, 1.3))
            p.drawRoundedRect(rect, 10, 10)
            p.setPen(QColor("#F7F3F8"))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
            x += pw + 6

    def _draw_denia_chibi(
        self,
        p: QPainter,
        cx: float,
        cy: float,
        scale: float,
        phase: float,
        is_remind: bool,
        is_water: bool,
        is_game: bool,
        dark_form: bool,
        bounce_t: float = 0.0,
    ) -> None:
        p.save()
        p.translate(cx, cy)

        breath = math.sin(phase * 0.85) * 0.018
        sx = scale * (1.0 - breath * 0.6)
        sy = scale * (1.0 + breath)
        if bounce_t > 0.0:
            sq = math.sin(bounce_t * math.pi) * 0.06
            sx *= 1.0 - sq * 0.5
            sy *= 1.0 + sq
        p.scale(sx, sy)

        # 腳下陰影
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 56))
        p.drawEllipse(QRectF(-34, 62, 68, 12))

        # 背景柔光（粉形態：奶粉星光／紫形態：虛質紫光）
        if is_water:
            glow_c = QColor(115, 210, 248, 92)
        elif dark_form:
            glow_c = QColor(170, 105, 255, 92)
        else:
            glow_c = QColor(248, 158, 192, 86)
        glow = QRadialGradient(0, -4, 78)
        glow.setColorAt(0.0, glow_c)
        glow.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setBrush(glow)
        p.drawEllipse(QRectF(-78, -82, 156, 156))

        # 漂浮星光 / 泡沫粒子
        for i, (bx, spd, rb) in enumerate(((-54, 0.34, 3.8), (-42, 0.48, 2.8), (52, 0.40, 3.5), (38, 0.30, 2.6))):
            prog = (phase * 0.13 * spd * 3.0 + i * 0.27) % 1.0
            py_p = 36 - prog * 102
            px_p = bx + math.sin(phase * 1.1 + i * 2.1) * 5.0
            alpha = int(math.sin(prog * math.pi) * 225)
            if is_water:
                p.setBrush(QColor(135, 220, 255, alpha))
                p.drawEllipse(QRectF(px_p - rb, py_p - rb, rb * 2, rb * 2))
            elif dark_form:
                p.setBrush(QColor(198, 148, 255, alpha))
                p.drawEllipse(QRectF(px_p - rb, py_p - rb, rb * 2, rb * 2))
            else:
                p.setBrush(QColor(255, 204, 224, alpha))
                p.drawEllipse(QRectF(px_p - rb, py_p - rb, rb * 2, rb * 2))

        p.rotate(math.sin(phase * 0.45) * 1.8 + (math.sin(phase * 2.4) * 2.5 if is_remind else 0.0))

        # ── 後髮（奶粉色長髮 + 藍色星空底色漸層） ──
        hair_sway = math.sin(phase * 0.85 - 0.6) * 3.0
        hair_grad = QLinearGradient(0, -64, 0, 58)
        if dark_form:
            hair_grad.setColorAt(0.0, QColor("#EBC4DA"))
            hair_grad.setColorAt(0.5, QColor("#B98AC9"))
            hair_grad.setColorAt(1.0, QColor("#393B6B"))
        else:
            hair_grad.setColorAt(0.0, QColor("#FFE3EE"))
            hair_grad.setColorAt(0.55, QColor("#F5B8D0"))
            hair_grad.setColorAt(1.0, QColor("#4A639E"))  # 標誌性藍色星空髮尾

        p.setBrush(hair_grad)
        p.setPen(QPen(QColor("#3E3248"), 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        back_hair = QPainterPath()
        back_hair.moveTo(-40, -24)
        back_hair.cubicTo(-58, 4, -56 + hair_sway, 34, -44 + hair_sway, 56)
        back_hair.quadTo(-24, 52, -16, 58)
        back_hair.quadTo(0, 48, 16, 58)
        back_hair.quadTo(24, 52, 44 + hair_sway, 56)
        back_hair.cubicTo(56 + hair_sway, 34, 58, 4, 40, -24)
        back_hair.closeSubpath()
        p.drawPath(back_hair)

        # ── 黑白粉星空裙身 + 粉紅披肩 ──
        p.setBrush(QColor("#201D2E"))
        p.setPen(QPen(QColor("#14121E"), 1.9))
        dress = QPainterPath()
        dress.moveTo(-15, 15)
        dress.lineTo(15, 15)
        dress.cubicTo(24, 30, 36, 42, 32, 54)
        dress.quadTo(0, 60, -32, 54)
        dress.cubicTo(-36, 42, -24, 30, -15, 15)
        dress.closeSubpath()
        p.drawPath(dress)

        # 星空裙擺點綴
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#99B8FF" if not dark_form else "#CE9EFF"))
        for sx_p, sy_p in ((-16, 45), (-4, 50), (11, 46), (20, 49)):
            p.drawEllipse(QRectF(sx_p, sy_p, 3.0, 3.0))

        # 奶粉小披肩
        p.setBrush(QColor("#F7C6D9") if not dark_form else QColor("#D5B2F2"))
        p.setPen(QPen(QColor("#4A364E"), 1.3))
        cape = QPainterPath()
        cape.moveTo(-20, 16)
        cape.quadTo(0, 29, 20, 16)
        cape.lineTo(14, 14)
        cape.quadTo(0, 21, -14, 14)
        cape.closeSubpath()
        p.drawPath(cape)

        # 標誌性紅色手套與小道具
        wave_y = math.sin(phase * 2.1) * 3.0 if is_remind else math.sin(phase * 0.85) * 1.0
        p.setBrush(QColor("#D93848"))
        p.setPen(QPen(QColor("#6E1722"), 1.4))
        p.drawEllipse(QRectF(-27, 29 + wave_y * 0.4, 9.5, 9.5))
        ry = 24 - wave_y if is_remind else 29 - wave_y * 0.4
        p.drawEllipse(QRectF(17.5, ry, 9.5, 9.5))

        if is_water:
            cx_cup, cy_cup = 25.5, ry - 12
            p.setBrush(QColor(175, 228, 255, 235))
            p.setPen(QPen(QColor("#4C88B0"), 1.3))
            p.drawRoundedRect(QRectF(cx_cup, cy_cup, 11, 14), 2.5, 2.5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(95, 190, 240, 225))
            p.drawRect(QRectF(cx_cup + 1.5, cy_cup + 5.5, 8, 7))

        # ── 臉部 ──
        face_grad = QLinearGradient(0, -48, 0, 18)
        face_grad.setColorAt(0.0, QColor("#FFF4F0"))
        face_grad.setColorAt(1.0, QColor("#F8DEE0"))
        p.setBrush(face_grad)
        p.setPen(QPen(QColor("#6E4F56"), 1.8))
        face = QPainterPath()
        face.moveTo(-32, -26)
        face.cubicTo(-35, -49, 35, -49, 32, -26)
        face.cubicTo(34, 2, 16, 16, 0, 17)
        face.cubicTo(-16, 16, -34, 2, -32, -26)
        face.closeSubpath()
        p.drawPath(face)

        # 腮紅
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(246, 138, 158, 95))
        p.drawEllipse(QRectF(-25, -4, 13, 6.5))
        p.drawEllipse(QRectF(12, -4, 13, 6.5))

        # ── 眼睛（慵懶半睜大眼 + 深色反差眉） ──
        blink = abs(math.sin(phase * 0.22)) < 0.045 and not is_remind
        if blink:
            p.setPen(QPen(QColor("#382834"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(QRectF(-20, -16, 12, 8), 0, -180 * 16)
            p.drawArc(QRectF(8, -16, 12, 8), 0, -180 * 16)
        else:
            for side, ex in ((-1, -14), (1, 14)):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#FFFFFF"))
                p.drawEllipse(QRectF(ex - 7.4, -20, 14.8, 15.5))

                eye_grad = QLinearGradient(ex, -20, ex, -4)
                if dark_form:
                    eye_grad.setColorAt(0.0, QColor("#291538"))
                    eye_grad.setColorAt(0.55, QColor("#9C4BE8"))
                    eye_grad.setColorAt(1.0, QColor("#F0B8FF"))
                else:
                    eye_grad.setColorAt(0.0, QColor("#361E3A"))
                    eye_grad.setColorAt(0.55, QColor("#C95C9E"))
                    eye_grad.setColorAt(1.0, QColor("#8BC6FF"))
                p.setBrush(eye_grad)
                p.setPen(QPen(QColor("#241728"), 1.2))
                p.drawEllipse(QRectF(ex - 6.6, -19.5, 13.2, 14.5))

                # 慵懶上眼瞼（微垂）
                p.setPen(QPen(QColor("#261B26"), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                lid = QPainterPath()
                lid.moveTo(ex - 8.2 * side, -16.5)
                lid.quadTo(ex, -21.0, ex + 8.0 * side, -17.0)
                p.drawPath(lid)

                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#FFFFFF"))
                p.drawEllipse(QRectF(ex - 3.6, -16.8, 4.2, 4.2))
                p.drawEllipse(QRectF(ex + 1.4, -10.2, 2.2, 2.2))

        # 標誌性深黑反差眉毛
        p.setPen(QPen(QColor("#241E28"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if is_remind:
            p.drawLine(QPoint(-20, -25), QPoint(-10, -23))
            p.drawLine(QPoint(10, -23), QPoint(20, -25))
        else:
            p.drawLine(QPoint(-19, -24), QPoint(-10, -25))
            p.drawLine(QPoint(10, -25), QPoint(19, -24))

        # 嘴角（帶點壞壞的微笑或提醒小圓嘴）
        if is_remind:
            p.setPen(QPen(QColor("#7C4450"), 1.7))
            p.setBrush(QColor("#F08C9C"))
            p.drawEllipse(QRectF(-3.4, 0.5, 6.8, 5.4))
        else:
            p.setPen(QPen(QColor("#7A4652"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            mouth = QPainterPath()
            mouth.moveTo(-4.8, 2.2)
            mouth.quadTo(0.8, 5.8, 5.2, 0.8)
            p.drawPath(mouth)

        # ── 前髮劉海 ──
        p.setBrush(hair_grad)
        p.setPen(QPen(QColor("#3E3248"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        bangs = QPainterPath()
        bangs.moveTo(-36, -20)
        bangs.cubicTo(-37, -56, -12, -62, 0, -61)
        bangs.cubicTo(12, -62, 37, -56, 36, -20)
        bangs.cubicTo(39, -2, 36 + hair_sway * 0.4, 18, 29 + hair_sway * 0.5, 29)
        bangs.quadTo(28, 8, 25, -18)
        bangs.quadTo(20, -14, 16, -28)
        bangs.quadTo(10, -12, 3, -29)
        bangs.quadTo(-4, -12, -11, -28)
        bangs.quadTo(-18, -14, -24, -23)
        bangs.quadTo(-28, 8, -29 + hair_sway * 0.5, 29)
        bangs.cubicTo(-36 + hair_sway * 0.4, 18, -39, -2, -36, -20)
        bangs.closeSubpath()
        p.drawPath(bangs)

        # 天使光環高光
        p.setPen(QPen(QColor(255, 255, 255, 175), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        hl_l = QPainterPath()
        hl_l.moveTo(-22, -41)
        hl_l.quadTo(-12, -45, -4, -42)
        p.drawPath(hl_l)
        hl_r = QPainterPath()
        hl_r.moveTo(6, -42)
        hl_r.quadTo(15, -45, 23, -40)
        p.drawPath(hl_r)

        p.restore()


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    pet = DeniaDesktopPet()
    pet.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
