"""Uji integrasi simulator balapan 15 lap (Sirkuit Nusantara) Box This Lap.

Seluruh angka acuan disinkronkan 100% dengan:
- PROPOSAL_TUGAS_BESAR_APEX_PIT_WALL_241524014.docx
- AGENTS.md (Bagian 5.3 — Uji Integrasi Sirkuit Nusantara)
"""

from __future__ import annotations

import sys

import pytest

import config
from engine.simulator import (
    RaceSimulator,
    StintSpec,
    simulate_plan,
)


# ---------------------------------------------------------------------------
# Verifikasi Pemisahan Arsitektur (Headless, Tanpa pygame)
# ---------------------------------------------------------------------------
def test_simulator_bebas_pygame() -> None:
    """engine/simulator.py tidak boleh mengimpor pygame."""
    assert "pygame" not in sys.modules


# ---------------------------------------------------------------------------
# Uji Integrasi — Sirkuit Nusantara (15 Lap, Mode Normal, h = 0.5 lap)
# ---------------------------------------------------------------------------
def test_integrasi_1stop_soft6_medium9_mode_numerik() -> None:
    """Strategi 1-stop Soft 6 + Pit 20s + Medium 9 pada Mode Numerik.

    Acuan proposal:
    - Stint 1 selesai (lap 6): keausan 25.78%, r = 6.90 %/lap, durasi 482.24 s.
    - Stint 2 selesai (lap 15): keausan 35.50%, r = 7.84 %/lap, durasi 730.42 s.
    - Total finis: 1232.66 s (0 pecah ban).
    """
    plan = [StintSpec("Soft", 6, "Normal"), StintSpec("Medium", 9, "Normal")]
    car = simulate_plan(plan, mode_numerik=True, h=0.5)

    assert car.finished
    assert len(car.history) == 15
    assert car.punctures == 0
    assert car.used_compounds == {"Soft", "Medium"}

    stint1 = car.history[:6]
    stint2 = car.history[6:]

    durasi_stint1 = sum(rec.lap_time_s for rec in stint1)
    durasi_stint2 = sum(rec.lap_time_s for rec in stint2)

    assert stint1[-1].wear_pct == pytest.approx(25.78, abs=0.01)
    assert stint1[-1].wear_rate == pytest.approx(6.90, abs=0.01)
    assert stint1[-1].pit_s == pytest.approx(config.PIT_STOP_TIME, abs=1e-12)
    assert durasi_stint1 == pytest.approx(482.24, abs=0.01)

    assert stint2[-1].wear_pct == pytest.approx(35.50, abs=0.01)
    assert stint2[-1].wear_rate == pytest.approx(7.84, abs=0.01)
    assert stint2[-1].pit_s == 0.0
    assert durasi_stint2 == pytest.approx(730.42, abs=0.01)

    assert car.total_time_s == pytest.approx(1232.66, abs=0.01)


def test_integrasi_mode_santai_vs_numerik() -> None:
    """Strategi 1-stop sama pada Mode Santai: 1227.20 s (selisih 5.46 s)."""
    plan = [StintSpec("Soft", 6, "Normal"), StintSpec("Medium", 9, "Normal")]
    car_numerik = simulate_plan(plan, mode_numerik=True, h=0.5)
    car_santai = simulate_plan(plan, mode_numerik=False, h=0.5)

    assert car_santai.total_time_s == pytest.approx(1227.20, abs=0.01)
    assert (car_numerik.total_time_s - car_santai.total_time_s) == pytest.approx(
        5.46, abs=0.01
    )
    assert all(rec.penalty_s == 0.0 for rec in car_santai.history)


def test_integrasi_menang_melawan_rival_hard15() -> None:
    """Pemain (Soft 6 + Medium 9) mengalahkan Rival AI (Hard 15) sebesar 2.31 s."""
    player_plan = [StintSpec("Soft", 6, "Normal"), StintSpec("Medium", 9, "Normal")]
    sim = RaceSimulator(
        mode_numerik=True,
        h=0.5,
        player_plan=player_plan,
        rival_preset="conservative",
    )

    # Jalankan hingga kedua mobil finis
    while not sim.is_finished:
        sim.step(1.0)

    assert sim.rival.total_time_s == pytest.approx(1234.97, abs=0.01)
    assert sim.rival.history[-1].wear_pct == pytest.approx(77.70, abs=0.01)
    assert sim.rival.punctures == 0

    hasil = sim.evaluate_result()
    assert hasil.finished
    assert hasil.player_won
    assert hasil.compound_rule_met
    assert hasil.player_time_s == pytest.approx(1232.66, abs=0.01)
    assert hasil.rival_time_s == pytest.approx(1234.97, abs=0.01)
    assert abs(hasil.time_gap_s) == pytest.approx(2.31, abs=0.01)
    assert hasil.time_gap_s < 0.0


def test_integrasi_strategi_nekat_soft15_pecah_ban_dan_kalah() -> None:
    """Strategi 0-stop Soft 15 lap: 1x pecah ban, total 1243.40 s, dan Kalah."""
    sim = RaceSimulator(
        mode_numerik=True,
        h=0.5,
        player_plan=[StintSpec("Soft", 15, "Normal")],
        rival_preset="conservative",
    )
    while not sim.is_finished:
        sim.step(1.0)

    assert sim.player.punctures == 1
    assert sim.player.total_time_s == pytest.approx(1243.40, abs=0.01)

    lap_pecah = [rec.lap for rec in sim.player.history if rec.puncture]
    assert lap_pecah == [13]

    hasil = sim.evaluate_result()
    assert hasil.finished
    assert not hasil.player_won
    assert not hasil.compound_rule_met


def test_aturan_wajib_minimal_dua_kompon_menggagalkan_kemenangan() -> None:
    """Strategi 1-stop dengan 1 jenis kompon saja (Soft 7 + Soft 8) wajib gagal
    meskipun waktu finisnya lebih cepat dari Rival AI."""
    plan_satu_kompon = [
        StintSpec("Soft", 7, "Normal"),
        StintSpec("Soft", 8, "Normal"),
    ]
    sim = RaceSimulator(
        mode_numerik=True,
        h=0.5,
        player_plan=plan_satu_kompon,
        rival_preset="conservative",
    )
    while not sim.is_finished:
        sim.step(1.0)

    hasil = sim.evaluate_result()
    assert hasil.finished
    assert hasil.player_time_s < hasil.rival_time_s
    assert not hasil.compound_rule_met
    assert not hasil.player_won
    assert "minimal 2 kompon" in hasil.reason.lower()


# ---------------------------------------------------------------------------
# Verifikasi Independensi Kecepatan Animasi (1x vs 4x) & Kontrol Interaktif
# ---------------------------------------------------------------------------
def test_independensi_kecepatan_animasi_1x_vs_4x() -> None:
    """Kecepatan animasi 1x dan 4x harus menghasilkan history dan total waktu identik."""
    player_plan = [StintSpec("Soft", 6, "Normal"), StintSpec("Medium", 9, "Normal")]

    sim_1x = RaceSimulator(mode_numerik=True, h=0.5, player_plan=player_plan)
    sim_4x = RaceSimulator(mode_numerik=True, h=0.5, player_plan=player_plan)

    dt_frame = 1.0 / config.FPS
    sim_dt_1x = dt_frame * config.BASE_SIM_SPEED
    sim_dt_4x = dt_frame * config.BASE_SIM_SPEED * config.FAST_SPEED_MULT

    while not sim_1x.is_finished:
        sim_1x.step(sim_dt_1x)
    while not sim_4x.is_finished:
        sim_4x.step(sim_dt_4x)

    assert sim_1x.player.total_time_s == pytest.approx(
        sim_4x.player.total_time_s, abs=1e-12
    )
    assert sim_1x.rival.total_time_s == pytest.approx(
        sim_4x.rival.total_time_s, abs=1e-12
    )
    assert sim_1x.player.history == sim_4x.player.history
    assert sim_1x.rival.history == sim_4x.rival.history


def test_kontrol_interaktif_pit_dan_mode_mesin_saat_balapan() -> None:
    """Menguji alur kontrol pemain (start Soft, BOX di lap 6 ganti Medium)."""
    sim = RaceSimulator(mode_numerik=True, h=0.5)
    assert sim.set_player_starting_compound("Soft")
    sim.set_player_next_compound("Medium")
    sim.set_player_engine_mode("Normal")

    # Mode numerik tidak bisa diubah setelah balapan mulai
    sim.step(0.5)
    assert not sim.set_mode_numerik(False)

    # Majukan sampai masuk lap 6 lalu jadwalkan BOX THIS LAP
    while sim.player.current_lap < 6:
        sim.step(1.0)
    assert sim.toggle_player_pit() is True

    # Selesaikan balapan
    while not sim.is_finished:
        sim.step(1.0)

    hasil = sim.evaluate_result()
    assert hasil.player_won
    assert hasil.player_time_s == pytest.approx(1232.66, abs=0.01)
    assert hasil.used_compounds == ("Soft", "Medium")
