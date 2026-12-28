"""Implementasi solver numerik murni untuk Box This Lap.

Modul ini berisi dua metode numerik utama yang wajib diimplementasikan secara
eksplisit menggunakan aritmetika dasar dan pustaka standar ``math`` (tanpa
``pygame``, ``numpy``, maupun ``scipy``):

- **Modul 6 — Turunan Numerik (Beda Tengah / Central Difference):**
  Menghitung keausan ban kumulatif ``W(u)`` dan laju keausan sesaat ``r = W'(u)``.
- **Modul 8 — Interpolasi Polinomial Lagrange:**
  Mengonversi laju keausan ban ``r`` (% per lap) menjadi penalti waktu lap
  ``Delta t(r)`` (detik) berdasarkan tabel titik kalibrasi ban.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from config import (
    CALIBRATION_POINTS,
    CUBIC_WEAR_COEFF,
    DEFAULT_H,
    RATE_CLAMP_BOUNDS,
)


def _validasi_berhingga(nama: str, nilai: float) -> float:
    """Memastikan nilai bertipe numerik berhingga (bukan NaN atau tak hingga)."""
    if isinstance(nilai, bool) or not isinstance(nilai, (int, float)):
        raise TypeError(f"Parameter '{nama}' harus bertipe bilangan riil.")
    hasil = float(nilai)
    if not math.isfinite(hasil):
        raise ValueError(f"Parameter '{nama}' harus berhingga (bukan NaN/inf).")
    return hasil


def keausan(u: float, c_k: float, m_e: float) -> float:
    """Menghitung keausan ban kumulatif W(u) dalam persen (%).

    Rumus model keausan non-linear (cubic wear / efek tire cliff):
        W(u) = c_k * m_e * (u + 0.012 * u^3)

    Args:
        u: Umur ban pada stint berjalan (lap).
        c_k: Faktor keausan kompon ban (%/lap), harus > 0.
        m_e: Pengali mode mesin (tak berdimensi), harus > 0.

    Returns:
        Keausan ban kumulatif W(u) dalam persen (%).

    Raises:
        ValueError: Jika ada argumen tidak berhingga atau c_k <= 0 / m_e <= 0.
    """
    u_val = _validasi_berhingga("u", u)
    ck_val = _validasi_berhingga("c_k", c_k)
    me_val = _validasi_berhingga("m_e", m_e)

    if ck_val <= 0.0:
        raise ValueError("Faktor kompon 'c_k' harus lebih besar dari 0.")
    if me_val <= 0.0:
        raise ValueError("Pengali mode mesin 'm_e' harus lebih besar dari 0.")

    hasil = ck_val * me_val * (u_val + CUBIC_WEAR_COEFF * (u_val ** 3))
    if not math.isfinite(hasil):
        raise ValueError("Hasil perhitungan keausan W(u) tidak berhingga.")
    return hasil


def laju_keausan(
    u: float,
    c_k: float,
    m_e: float,
    h: float = DEFAULT_H,
) -> float:
    """Menghitung laju keausan ban sesaat r ~= W'(u) dengan Beda Tengah (Modul 6).

    Rumus Beda Tengah (Central Difference) berorde ketelitian O(h^2):
        r ~= (W(u + h) - W(u - h)) / (2 * h)

    Args:
        u: Umur ban pada stint berjalan (lap).
        c_k: Faktor keausan kompon ban (%/lap), harus > 0.
        m_e: Pengali mode mesin (tak berdimensi), harus > 0.
        h: Ukuran langkah beda tengah (lap), harus > 0 (standar: 0.5).

    Returns:
        Aproksimasi laju keausan ban sesaat r dalam %/lap.

    Raises:
        ValueError: Jika h <= 0, c_k <= 0, m_e <= 0, atau ada nilai tidak berhingga.
    """
    u_val = _validasi_berhingga("u", u)
    ck_val = _validasi_berhingga("c_k", c_k)
    me_val = _validasi_berhingga("m_e", m_e)
    h_val = _validasi_berhingga("h", h)

    if h_val <= 0.0:
        raise ValueError("Langkah beda tengah 'h' harus lebih besar dari 0.")

    w_plus = keausan(u_val + h_val, ck_val, me_val)
    w_minus = keausan(u_val - h_val, ck_val, me_val)
    hasil = (w_plus - w_minus) / (2.0 * h_val)
    if not math.isfinite(hasil):
        raise ValueError("Hasil perhitungan laju keausan tidak berhingga.")
    return hasil


def clamp_laju(
    r: float,
    batas: tuple[float, float] = RATE_CLAMP_BOUNDS,
) -> float:
    """Membatasi nilai laju keausan r agar berada dalam rentang interpolasi valid.

    Args:
        r: Laju keausan ban sesaat (%/lap).
        batas: Pasangan (batas_bawah, batas_atas), standar (2.0, 14.0).

    Returns:
        Nilai r yang sudah dibatasi pada selang tertutup [batas_bawah, batas_atas].

    Raises:
        ValueError: Jika r atau batas tidak berhingga, atau batas_bawah > batas_atas.
    """
    r_val = _validasi_berhingga("r", r)
    if len(batas) != 2:
        raise ValueError("Parameter 'batas' harus berupa pasangan (min, max).")
    bawah = _validasi_berhingga("batas[0]", batas[0])
    atas = _validasi_berhingga("batas[1]", batas[1])
    if bawah > atas:
        raise ValueError("Batas bawah tidak boleh lebih besar dari batas atas.")

    if r_val < bawah:
        return bawah
    if r_val > atas:
        return atas
    return r_val


def turunan_eksak_keausan(u: float, c_k: float, m_e: float) -> float:
    """Menghitung turunan eksak W'(u) = c_k * m_e * (1 + 0.036 * u^2) untuk acuan galat."""
    u_val = _validasi_berhingga("u", u)
    ck_val = _validasi_berhingga("c_k", c_k)
    me_val = _validasi_berhingga("m_e", m_e)
    if ck_val <= 0.0:
        raise ValueError("Faktor kompon 'c_k' harus lebih besar dari 0.")
    if me_val <= 0.0:
        raise ValueError("Pengali mode mesin 'm_e' harus lebih besar dari 0.")

    hasil = ck_val * me_val * (1.0 + 3.0 * CUBIC_WEAR_COEFF * (u_val ** 2))
    if not math.isfinite(hasil):
        raise ValueError("Hasil turunan eksak keausan tidak berhingga.")
    return hasil


def _validasi_titik_kalibrasi(
    titik_kalibrasi: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    if len(titik_kalibrasi) < 2:
        raise ValueError("Interpolasi Lagrange memerlukan minimal 2 titik kalibrasi.")
    simpul: list[tuple[float, float]] = []
    absis_terpakai: set[float] = set()
    for idx, pasangan in enumerate(titik_kalibrasi):
        if len(pasangan) != 2:
            raise ValueError(f"Titik kalibrasi ke-{idx} harus berupa pasangan (r_i, dt_i).")
        ri = _validasi_berhingga(f"titik_kalibrasi[{idx}][0]", pasangan[0])
        dti = _validasi_berhingga(f"titik_kalibrasi[{idx}][1]", pasangan[1])
        if ri in absis_terpakai:
            raise ValueError(
                f"Terdapat absis r_i duplikat ({ri}) pada titik kalibrasi; "
                "penyebut polinomial Lagrange tidak boleh bernilai nol."
            )
        absis_terpakai.add(ri)
        simpul.append((ri, dti))
    return simpul


def bobot_lagrange(
    r: float,
    titik_kalibrasi: Sequence[tuple[float, float]] = CALIBRATION_POINTS,
) -> tuple[float, ...]:
    """Mengembalikan bobot basis Lagrange (L_0(r), ..., L_{n-1}(r)) untuk titik kalibrasi."""
    r_val = _validasi_berhingga("r", r)
    simpul = _validasi_titik_kalibrasi(titik_kalibrasi)
    n = len(simpul)

    bobot: list[float] = []
    for i in range(n):
        ri = simpul[i][0]
        basis = 1.0
        for j in range(n):
            if i == j:
                continue
            basis *= (r_val - simpul[j][0]) / (ri - simpul[j][0])
        if not math.isfinite(basis):
            raise ValueError("Bobot basis Lagrange tidak berhingga.")
        bobot.append(basis)
    return tuple(bobot)


def penalti_lagrange(
    r: float,
    titik_kalibrasi: Sequence[tuple[float, float]] = CALIBRATION_POINTS,
) -> float:
    """Menghitung penalti waktu lap Delta t(r) dengan Interpolasi Lagrange (Modul 8).

    Rumus Polinomial Lagrange untuk n titik kalibrasi (r_i, dt_i):
        Delta t(r) = sum_{i=0}^{n-1} dt_i * prod_{j=0, j!=i}^{n-1} ((r - r_j) / (r_i - r_j))

    Args:
        r: Laju keausan ban (%/lap) yang akan diinterpolasi.
        titik_kalibrasi: Urutan pasangan (r_i, dt_i) dengan minimal 2 titik dan
            seluruh nilai absis r_i saling berbeda.

    Returns:
        Estimasi penalti waktu lap Delta t(r) dalam detik (s).

    Raises:
        ValueError: Jika jumlah titik < 2, terdapat r_i duplikat (penyebut nol),
            atau terdapat nilai tidak berhingga.
    """
    bobot = bobot_lagrange(r, titik_kalibrasi)
    hasil = math.fsum(float(pasangan[1]) * w for pasangan, w in zip(titik_kalibrasi, bobot))
    if not math.isfinite(hasil):
        raise ValueError("Hasil interpolasi Lagrange tidak berhingga.")
    return hasil
