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
from enum import Enum, auto
from pathlib import Path
from typing import Final


class GameState(Enum):
    """Status layar aktif pada state machine Box This Lap."""

    MAIN_MENU = auto()
    ABOUT = auto()
    PRE_RACE = auto()
    RACING = auto()
    PAUSED = auto()
    POST_RACE = auto()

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
        color_hex="#E63946",
        color_rgb=(230, 57, 70),
    ),
    "Medium": CompoundSpec(
        name="Medium",
        code="M",
        c_k=2.0,
        base_lap_time=80.8,
        color_hex="#F4B400",
        color_rgb=(244, 180, 0),
    ),
    "Hard": CompoundSpec(
        name="Hard",
        code="H",
        c_k=1.4,
        base_lap_time=81.6,
        color_hex="#E6EBF2",
        color_rgb=(230, 235, 242),
    ),
}

ENGINE_MODE_ORDER: Final[tuple[str, ...]] = ("Eco", "Normal", "Push")

ENGINE_MODES: Final[dict[str, EngineModeSpec]] = {
    "Eco": EngineModeSpec(
        name="Eco",
        code="ECO",
        m_e=0.85,
        lap_time_delta=0.7,
        color_hex="#22C58B",
        color_rgb=(34, 197, 132),
    ),
    "Normal": EngineModeSpec(
        name="Normal",
        code="NRM",
        m_e=1.00,
        lap_time_delta=0.0,
        color_hex="#8B95A5",
        color_rgb=(139, 149, 165),
    ),
    "Push": EngineModeSpec(
        name="Push",
        code="PSH",
        m_e=1.25,
        lap_time_delta=-0.6,
        color_hex="#FF6B2C",
        color_rgb=(255, 107, 44),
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

# Skala spasi 4-pt (Hallmark token spacing)
SPACING: Final[dict[str, int]] = {
    "xs": 4,
    "sm": 8,
    "md": 12,
    "lg": 16,
    "xl": 24,
}

# Wilayah layout (x, y, width, height) untuk jendela 1280 x 720
# Grid sejajar presisi: batas bawah track_panel (512) == controls_panel (512);
# batas atas & bawah chart_panel (524..704) == history_panel (524..704).
LAYOUT: Final[dict[str, tuple[int, int, int, int]]] = {
    "top_bar": (0, 0, 1280, 56),
    "track_panel": (16, 68, 840, 444),
    "chart_panel": (16, 524, 840, 180),
    "telemetry_panel": (872, 68, 392, 246),
    "controls_panel": (872, 326, 392, 186),
    "history_panel": (872, 524, 392, 180),
}

# Ukuran font minimal >= 16 px untuk teks utama agar nyaman dibaca pada 1280 x 720
FONT_SIZES: Final[dict[str, int]] = {
    "small": 16,
    "body": 18,
    "subtitle": 20,
    "title": 26,
    "hero": 38,
}

# Hallmark · Carbon Pit-Wall locked color tokens (tanpa RGB inline di renderer)
# Netral grafit karbon hangat, kontras teks >= 7:1, bebas #000000 / #FFFFFF murni.
COLORS: Final[dict[str, tuple[int, int, int]]] = {
    # Permukaan & bingkai (hairline 1 px)
    "bg": (13, 15, 18),
    "panel": (20, 23, 28),
    "panel_alt": (26, 30, 37),
    "panel_recessed": (15, 18, 22),
    "panel_border": (42, 47, 56),
    "panel_divider": (34, 38, 46),
    "overlay_bg": (10, 12, 15),
    "toast_bg": (22, 26, 33),
    # Lingkungan Sirkuit Nusantara 2.5D Sunlit Diorama (Opsi 2)
    "track_grass": (86, 130, 68),
    "track_grass_stripe": (96, 142, 76),
    "track_grass_speckle": (74, 114, 58),
    "track_contour": (106, 152, 84),
    "track_gravel": (176, 142, 104),
    "track_gravel_edge": (132, 102, 74),
    "track_runoff": (154, 86, 58),
    "track_border": (78, 82, 90),
    "track_asphalt": (54, 58, 66),
    "track_asphalt_sheen": (72, 77, 88),
    "track_racing_line": (42, 46, 53),
    "track_white_line": (222, 228, 236),
    "track_pit_lane": (48, 52, 60),
    "track_pit_wall": (92, 98, 110),
    "track_garage": (42, 47, 56),
    "track_garage_roof": (224, 228, 236),
    "track_grid_box": (212, 218, 228),
    "track_sector_1": (230, 57, 70),
    "track_sector_2": (56, 189, 248),
    "track_sector_3": (244, 180, 0),
    "kerb_red": (218, 46, 56),
    "kerb_white": (238, 241, 246),
    "pit_box_fill": (62, 68, 78),
    "shadow": (14, 18, 16),
    # Properti Miniatur 2.5D Diorama
    "diorama_shadow": (28, 46, 26),
    "pine_dark": (30, 74, 48),
    "pine_mid": (46, 102, 62),
    "pine_light": (74, 134, 78),
    "boulder_base": (142, 130, 112),
    "boulder_light": (176, 164, 144),
    "grandstand_roof": (234, 238, 244),
    "grandstand_tier": (50, 54, 62),
    "tire_wall_base": (26, 29, 34),
    "tire_wall_rim": (78, 84, 94),
    "tire_arch_body": (30, 34, 40),
    "tire_arch_highlight": (66, 72, 82),
    "tire_arch_stripe": (244, 180, 0),
    "sun_wash": (255, 244, 206),
    # Tipografi
    "text_primary": (238, 241, 246),
    "text_secondary": (156, 165, 180),
    "text_muted": (108, 117, 132),
    "text_dark": (15, 17, 21),
    # Mobil & livery
    "player_car": (56, 189, 248),
    "player_car_dark": (24, 118, 166),
    "rival_car": (230, 57, 70),
    "rival_car_dark": (148, 28, 38),
    "car_wheel": (18, 20, 24),
    "car_cockpit": (16, 19, 24),
    "car_helmet_player": (238, 241, 246),
    "car_helmet_rival": (244, 180, 0),
    # Aksen siaran & status semantik
    "accent_racing": (230, 57, 70),
    "accent_cyan": (56, 189, 248),
    "accent_green": (34, 197, 132),
    "accent_amber": (244, 180, 0),
    "accent_red": (239, 68, 68),
    "accent_orange": (255, 107, 44),
    "compound_soft": (230, 57, 70),
    "compound_medium": (244, 180, 0),
    "compound_hard": (230, 235, 242),
    # Interaksi tombol & grafik
    "button_bg": (28, 32, 39),
    "button_hover": (38, 44, 54),
    "button_active": (35, 41, 52),
    "button_disabled_bg": (20, 23, 28),
    "button_disabled_border": (34, 38, 46),
    "chart_grid": (30, 35, 43),
    "smoke_particle": (165, 172, 184),
}
