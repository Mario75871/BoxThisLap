"""Uji unit untuk solver numerik murni (Modul 6 & Modul 8) Box This Lap.

Seluruh angka acuan disinkronkan 100% dengan:
- PROPOSAL_TUGAS_BESAR_APEX_PIT_WALL_241524014.docx
- AGENTS.md (Bagian 5)
"""

from __future__ import annotations

import math
import sys

import pytest

import config
from solvers.numerik import (
    bobot_lagrange,
    clamp_laju,
    keausan,
    laju_keausan,
    penalti_lagrange,
    turunan_eksak_keausan,
)


# ---------------------------------------------------------------------------
# Verifikasi Pemisahan Arsitektur (Headless & Tanpa Pustaka Kotak Hitam)
# ---------------------------------------------------------------------------
def test_solver_bebas_pygame_dan_pustaka_kotak_hitam() -> None:
    """solvers/numerik.py tidak boleh mengimpor pygame, numpy, atau scipy."""
    assert "pygame" not in sys.modules
    assert "numpy" not in sys.modules
    assert "scipy" not in sys.modules


# ---------------------------------------------------------------------------
# Verifikasi Modul 6 — Model Keausan W(u) & Beda Tengah (Central Difference)
# ---------------------------------------------------------------------------
def test_keausan_soft_normal_nilai_acuan() -> None:
    """Memverifikasi nilai W(6) = 25,776% dan W(10) = 66,0% pada Soft Normal."""
    c_k = config.COMPOUNDS["Soft"].c_k
    m_e = config.ENGINE_MODES["Normal"].m_e

    assert keausan(6.0, c_k, m_e) == pytest.approx(25.776, abs=1e-12)
    assert keausan(10.0, c_k, m_e) == pytest.approx(66.0, abs=1e-12)


def test_modul6_konfigurasi_a_vs_b_dan_orde_oh2() -> None:
    """Memverifikasi Konfigurasi A (h=2.0) vs B (h=0.5) pada Soft Normal u=8.

    Acuan eksak: W'(8) = 3.0 * 1.0 * (1 + 0.036 * 8^2) = 9.912 %/lap.
    - Konfigurasi A (h=2.0): r = 10.056 %/lap, galat = 0.144 %/lap.
    - Konfigurasi B (h=0.5): r = 9.921 %/lap, galat = 0.009 %/lap (<= 0.01).
    - Rasio penyusutan galat A terhadap B tepat 16x (bukti orde O(h^2)).
    """
    c_k = config.COMPOUNDS["Soft"].c_k
    m_e = config.ENGINE_MODES["Normal"].m_e
    u = 8.0

    turunan_eksak = c_k * m_e * (1.0 + 3.0 * config.CUBIC_WEAR_COEFF * (u ** 2))
    assert turunan_eksak == pytest.approx(9.912, abs=1e-12)

    r_konfig_a = laju_keausan(u, c_k, m_e, h=2.0)
    r_konfig_b = laju_keausan(u, c_k, m_e, h=0.5)

    galat_a = abs(r_konfig_a - turunan_eksak)
    galat_b = abs(r_konfig_b - turunan_eksak)

    assert r_konfig_a == pytest.approx(10.056, abs=1e-12)
    assert r_konfig_b == pytest.approx(9.921, abs=1e-12)
    assert galat_a == pytest.approx(0.144, abs=1e-12)
    assert galat_b == pytest.approx(0.009, abs=1e-12)
    assert galat_b <= 0.01
    assert (galat_a / galat_b) == pytest.approx(16.0, rel=1e-12)


def test_modul6_default_h_adalah_setengah_lap() -> None:
    """Pemanggilan laju_keausan tanpa argumen h memakai DEFAULT_H = 0.5."""
    c_k = config.COMPOUNDS["Soft"].c_k
    m_e = config.ENGINE_MODES["Normal"].m_e

    assert laju_keausan(8.0, c_k, m_e) == pytest.approx(9.921, abs=1e-12)


# ---------------------------------------------------------------------------
# Verifikasi Modul 8 — Interpolasi Polinomial Lagrange
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("r_simpul", "dt_harapan"),
    [
        (2.0, 0.10),
        (6.0, 0.55),
        (10.0, 1.60),
        (14.0, 3.55),
    ],
)
def test_modul8_tepat_di_keempat_titik_simpul(r_simpul: float, dt_harapan: float) -> None:
    """Polinomial Lagrange wajib melewati keempat titik simpul kalibrasi secara tepat."""
    assert penalti_lagrange(r_simpul) == pytest.approx(dt_harapan, abs=1e-12)


def test_modul8_konfigurasi_a_dan_b() -> None:
    """Memverifikasi nilai interpolasi pada Konfigurasi A (r=4.0) dan B (r=12.0).

    Acuan hitungan manual proposal:
    - Konfigurasi A (r = 4.0 %/lap): Delta t = 0.26875 s (selisih <= 1e-10 s).
    - Konfigurasi B (r = 12.0 %/lap): Delta t = 2.44375 s (selisih <= 1e-10 s).
    """
    dt_a = penalti_lagrange(4.0)
    dt_b = penalti_lagrange(12.0)

    assert abs(dt_a - 0.26875) <= 1e-10
    assert abs(dt_b - 2.44375) <= 1e-10


def test_clamp_laju_batas_standar() -> None:
    """clamp_laju membatasi nilai r pada rentang [2.0, 14.0]."""
    assert clamp_laju(0.5) == 2.0
    assert clamp_laju(2.0) == 2.0
    assert clamp_laju(7.5) == 7.5
    assert clamp_laju(14.0) == 14.0
    assert clamp_laju(19.2) == 14.0


# ---------------------------------------------------------------------------
# Verifikasi Validasi Edge Case & Penanganan Error
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("h_invalid", [0.0, -0.5, -2.0, math.nan, math.inf, -math.inf])
def test_laju_keausan_menolak_h_tidak_valid(h_invalid: float) -> None:
    """Langkah h <= 0 atau non-berhingga harus memicu ValueError."""
    with pytest.raises(ValueError):
        laju_keausan(8.0, 3.0, 1.0, h=h_invalid)


@pytest.mark.parametrize(
    ("u", "c_k", "m_e"),
    [
        (math.nan, 3.0, 1.0),
        (math.inf, 3.0, 1.0),
        (8.0, 0.0, 1.0),
        (8.0, -1.0, 1.0),
        (8.0, math.nan, 1.0),
        (8.0, 3.0, 0.0),
        (8.0, 3.0, -0.5),
        (8.0, 3.0, math.inf),
    ],
)
def test_keausan_menolak_masukan_tidak_valid(u: float, c_k: float, m_e: float) -> None:
    """Argumen non-berhingga atau c_k <= 0 / m_e <= 0 harus memicu ValueError."""
    with pytest.raises(ValueError):
        keausan(u, c_k, m_e)


@pytest.mark.parametrize("r_invalid", [math.nan, math.inf, -math.inf])
def test_penalti_lagrange_menolak_r_non_berhingga(r_invalid: float) -> None:
    """Masukan r bernilai NaN atau inf harus memicu ValueError."""
    with pytest.raises(ValueError):
        penalti_lagrange(r_invalid)


def test_penalti_lagrange_menolak_absis_duplikat_dan_titik_kurang() -> None:
    """Absis r_i duplikat, titik kurang dari 2, atau nilai NaN di tabel harus ValueError."""
    with pytest.raises(ValueError):
        penalti_lagrange(5.0, [(2.0, 0.1), (2.0, 0.5), (10.0, 1.6)])

    with pytest.raises(ValueError):
        penalti_lagrange(5.0, [(2.0, 0.1)])

    with pytest.raises(ValueError):
        penalti_lagrange(5.0, [(2.0, math.nan), (6.0, 0.55)])


def test_clamp_laju_menolak_input_tidak_valid() -> None:
    """clamp_laju harus memicu ValueError jika r/batas non-berhingga atau min > max."""
    with pytest.raises(ValueError):
        clamp_laju(math.nan)

    with pytest.raises(ValueError):
        clamp_laju(5.0, batas=(14.0, 2.0))


def test_turunan_eksak_dan_bobot_lagrange_fase6() -> None:
    """Verifikasi turunan_eksak_keausan(8) = 9.912 dan bobot_lagrange(12) = [1/16, -5/16, 15/16, 5/16]."""
    assert turunan_eksak_keausan(8.0, 3.0, 1.0) == pytest.approx(9.912, abs=1e-12)
    bobot = bobot_lagrange(12.0)
    assert bobot == pytest.approx((1 / 16, -5 / 16, 15 / 16, 5 / 16), abs=1e-12)
    assert math.fsum(bobot) == pytest.approx(1.0, abs=1e-12)

    with pytest.raises(ValueError):
        turunan_eksak_keausan(8.0, 0.0, 1.0)
    with pytest.raises(ValueError):
        bobot_lagrange(math.nan)
