"""Konstanta desain, parameter numerik, dan konfigurasi UI untuk Box This Lap.

Seluruh parameter balapan dan model numerik di berkas ini menjadi satu sumber
kebenaran tunggal (single source of truth) yang disinkronkan 100% dengan
PROPOSAL_TUGAS_BESAR_APEX_PIT_WALL_241524014.docx dan AGENTS.md.

Catatan arsitektur:
- Berkas ini sengaja TIDAK mengimpor ``pygame`` agar modul ``solvers/`` dan
  ``engine/simulator.py`` tetap 100% headless dan ringan saat pengujian.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final

# ---------------------------------------------------------------------------
# Identitas Proyek & Direktori
# ---------------------------------------------------------------------------
ROOT: Final[Path] = Path(__file__).resolve().parent
GAME_TITLE: Final[str] = "Box This Lap"
CIRCUIT_NAME: Final[str] = "Sirkuit Nusantara"

# ---------------------------------------------------------------------------
# Konstanta Aturan Balapan
# ---------------------------------------------------------------------------
TOTAL_LAPS: Final[int] = 15
PIT_STOP_TIME: Final[float] = 20.0
PUNCTURE_THRESHOLD: Final[float] = 100.0
PUNCTURE_PENALTY: Final[float] = 25.0
MIN_COMPOUNDS_REQUIRED: Final[int] = 2
TIRE_CLIFF_WARNING_PCT: Final[float] = 75.0

# ---------------------------------------------------------------------------
# Konstanta Modul 6 — Turunan Numerik (Beda Tengah / Central Difference)
# ---------------------------------------------------------------------------
CUBIC_WEAR_COEFF: Final[float] = 0.012
DEFAULT_H: Final[float] = 0.5


@dataclass(frozen=True)
class CompoundSpec:
    """Spesifikasi kompon ban F1 untuk model keausan dan waktu lap dasar."""

    name: str
    code: str
    c_k: float
    base_lap_time: float
    color_hex: str
    color_rgb: tuple[int, int, int]


@dataclass(frozen=True)
class EngineModeSpec:
    """Spesifikasi mode mesin F1 untuk pengali keausan dan koreksi waktu lap."""

    name: str
    code: str
    m_e: float
    lap_time_delta: float
    color_hex: str
    color_rgb: tuple[int, int, int]


COMPOUND_ORDER: Final[tuple[str, ...]] = ("Soft", "Medium", "Hard")

COMPOUNDS: Final[dict[str, CompoundSpec]] = {
    "Soft": CompoundSpec(
        name="Soft",
        code="S",
        c_k=3.0,
        base_lap_time=80.0,
        color_hex="#FF3B5C",
        color_rgb=(255, 59, 92),
    ),
    "Medium": CompoundSpec(
        name="Medium",
        code="M",
        c_k=2.0,
        base_lap_time=80.8,
        color_hex="#FFB703",
        color_rgb=(255, 183, 3),
    ),
    "Hard": CompoundSpec(
        name="Hard",
        code="H",
        c_k=1.4,
        base_lap_time=81.6,
        color_hex="#E4F0FF",
        color_rgb=(228, 240, 255),
    ),
}

ENGINE_MODE_ORDER: Final[tuple[str, ...]] = ("Eco", "Normal", "Push")

ENGINE_MODES: Final[dict[str, EngineModeSpec]] = {
    "Eco": EngineModeSpec(
        name="Eco",
        code="ECO",
        m_e=0.85,
        lap_time_delta=0.7,
        color_hex="#2EC4B6",
        color_rgb=(46, 196, 182),
    ),
    "Normal": EngineModeSpec(
        name="Normal",
        code="NRM",
        m_e=1.00,
        lap_time_delta=0.0,
        color_hex="#60A5FA",
        color_rgb=(96, 165, 250),
    ),
    "Push": EngineModeSpec(
        name="Push",
        code="PSH",
        m_e=1.25,
        lap_time_delta=-0.6,
        color_hex="#F97316",
        color_rgb=(249, 115, 22),
    ),
}

# ---------------------------------------------------------------------------
# Konstanta Modul 8 — Interpolasi Polinomial Lagrange
# ---------------------------------------------------------------------------
RATE_CLAMP_BOUNDS: Final[tuple[float, float]] = (2.0, 14.0)

CALIBRATION_POINTS: Final[tuple[tuple[float, float], ...]] = (
    (2.0, 0.10),
    (6.0, 0.55),
    (10.0, 1.60),
    (14.0, 3.55),
)

# ---------------------------------------------------------------------------
# Strategi Default Pemain & Rival AI
# ---------------------------------------------------------------------------
DEFAULT_PLAYER_COMPOUND: Final[str] = "Soft"
DEFAULT_PLAYER_NEXT_COMPOUND: Final[str] = "Medium"
DEFAULT_PLAYER_ENGINE_MODE: Final[str] = "Normal"

DEFAULT_RIVAL_COMPOUND: Final[str] = "Hard"
DEFAULT_RIVAL_ENGINE_MODE: Final[str] = "Normal"

# ---------------------------------------------------------------------------
# Konstanta Simulasi, Jendela, Layout HUD, & Palet Warna (1280 x 720)
# ---------------------------------------------------------------------------
WINDOW_WIDTH: Final[int] = 1280
WINDOW_HEIGHT: Final[int] = 720
WINDOW_SIZE: Final[tuple[int, int]] = (WINDOW_WIDTH, WINDOW_HEIGHT)

FPS: Final[int] = 60
MAX_FRAME_DT: Final[float] = 0.05

# Kecepatan simulasi: 1x = 10 s sim / s nyata (~8 s/lap), 4x = 40 s sim / s nyata (~2 s/lap)
BASE_SIM_SPEED: Final[float] = 10.0
FAST_SPEED_MULT: Final[float] = 4.0

# Wilayah layout (x, y, width, height) untuk jendela 1280 x 720
LAYOUT: Final[dict[str, tuple[int, int, int, int]]] = {
    "top_bar": (0, 0, 1280, 56),
    "track_panel": (16, 68, 840, 444),
    "chart_panel": (16, 524, 840, 180),
    "telemetry_panel": (872, 68, 392, 260),
    "controls_panel": (872, 340, 392, 172),
    "history_panel": (872, 524, 392, 180),
}

# Ukuran font minimal >= 16 px agar nyaman dibaca pada resolusi 1280 x 720
FONT_SIZES: Final[dict[str, int]] = {
    "small": 16,
    "body": 18,
    "subtitle": 20,
    "title": 26,
    "hero": 40,
}

# Palet warna kontras tinggi (tema pit wall & aspal gelap, rasio kontras teks >= 4.5:1)
COLORS: Final[dict[str, tuple[int, int, int]]] = {
    "bg": (11, 15, 23),
    "panel": (20, 27, 40),
    "panel_alt": (28, 37, 54),
    "panel_border": (52, 67, 94),
    "track_grass": (16, 32, 30),
    "track_asphalt": (46, 53, 66),
    "track_border": (76, 88, 108),
    "track_pit_lane": (36, 42, 54),
    "kerb_red": (220, 53, 69),
    "kerb_white": (238, 244, 252),
    "text_primary": (241, 245, 249),
    "text_secondary": (163, 179, 204),
    "text_muted": (124, 141, 168),
    "player_car": (34, 211, 238),
    "rival_car": (244, 63, 94),
    "accent_cyan": (34, 211, 238),
    "accent_green": (34, 197, 94),
    "accent_amber": (245, 158, 11),
    "accent_red": (239, 68, 68),
    "compound_soft": (255, 59, 92),
    "compound_medium": (255, 183, 3),
    "compound_hard": (228, 240, 255),
    "button_bg": (32, 43, 62),
    "button_hover": (46, 61, 88),
    "button_active": (30, 96, 130),
    "overlay_bg": (8, 12, 20),
}
