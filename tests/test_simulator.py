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


def test_skrip_eksperimen_berjalan_dan_mencetak_angka_acuan() -> None:
    """scripts/run_experiments.py berjalan bersih dan mencetak angka utama proposal."""
    from pathlib import Path
    import subprocess

    root = Path(__file__).resolve().parent.parent
    proc = subprocess.run(
        [sys.executable, str(root / "scripts" / "run_experiments.py")],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0, proc.stderr
    for angka in ("10.056000", "9.921000", "16.00x", "0.26875", "2.44375", "1232.66 s", "1227.20 s", "1234.97 s", "1243.40 s"):
        assert angka in proc.stdout


def test_jejak_perhitungan_lap_record_dan_pembanding_mode_santai() -> None:
    """Setiap LapRecord menyimpan jejak Modul 6 & 8 konsisten dan evaluate_result menghitung pembanding Santai."""
    plan = [StintSpec("Soft", 6, "Normal"), StintSpec("Medium", 9, "Normal")]
    sim = RaceSimulator(mode_numerik=True, h=0.5, player_plan=plan, rival_preset="conservative")
    while not sim.is_finished:
        sim.step(1.0)

    for rec in sim.player.history:
        assert len(rec.lagrange_weights) == 4
        assert sum(rec.lagrange_weights) == pytest.approx(1.0, abs=1e-12)
        assert (rec.wear_plus_h - rec.wear_minus_h) / (2.0 * sim.h) == pytest.approx(rec.wear_rate, abs=1e-12)
        assert rec.abs_error_rate == pytest.approx(abs(rec.wear_rate - rec.exact_rate), abs=1e-12)
        assert rec.abs_error_rate <= 0.01
        assert rec.base_lap_time_s + rec.engine_delta_s + rec.penalty_s == pytest.approx(rec.lap_time_s, abs=1e-12)

    res = sim.evaluate_result()
    assert res.player_pit_stops == 1
    assert res.casual_comparison_time_s == pytest.approx(1227.20, abs=0.01)
    assert res.numeric_impact_s == pytest.approx(5.46, abs=0.01)



def test_ganti_mesin_dikunci_saat_di_pit_box() -> None:
    """Mengubah mode mesin saat mobil di pit box ditolak agar tidak keluar pit."""
    sim = RaceSimulator(mode_numerik=True, h=0.5)
    sim.set_player_starting_compound("Soft")
    sim.set_player_next_compound("Medium")
    sim.set_player_engine_mode("Push")
    assert sim.toggle_player_pit() is True

    while sim.player.in_pit_timer <= 0.0:
        sim.step(0.5)

    timer_sebelum = sim.player.in_pit_timer
    assert sim.set_player_engine_mode("Eco") is False
    assert sim.player.engine_mode == "Push"
    assert sim.player.lap_progress == 1.0
    assert sim.player.in_pit_timer == pytest.approx(timer_sebelum, abs=1e-12)


def test_pecah_ban_bersamaan_pit_tidak_ganti_kompon_atau_reset_ganda() -> None:
    """Jika pit diminta tepat di lap pecah ban (lap 13 Soft), pit darurat tetap di kompon lama."""
    plan = [StintSpec("Soft", 13, "Normal"), StintSpec("Medium", 2, "Normal")]
    batch_car = simulate_plan(plan, mode_numerik=True, h=0.5)

    sim = RaceSimulator(mode_numerik=True, h=0.5, player_plan=plan)
    while not sim.is_finished:
        sim.step(1.0)

    for car in (batch_car, sim.player):
        assert car.punctures == 1
        assert car.used_compounds == {"Soft"}
        assert car.history[12].puncture is True
        assert car.history[12].tire_age == 1
        assert car.history[13].compound == "Soft"
        assert car.history[13].tire_age == 2


def test_telemetri_live_saat_lap_pecah_ban_menampilkan_cliff() -> None:
    """Selama lap 13 Soft berjalan, telemetri tetap menunjukkan keausan kritis (>=100%)."""
    sim = RaceSimulator(
        mode_numerik=True,
        h=0.5,
        player_plan=[StintSpec("Soft", 15, "Normal")],
    )
    while sim.player.current_lap < 13:
        sim.step(1.0)
    sim.step(1.0)  # Masuk ke tengah lap 13 sebelum pecah ban selesai

    tel = sim.get_live_telemetry(sim.player)
    assert tel.lap == 13
    assert tel.wear_pct >= config.PUNCTURE_THRESHOLD
    assert tel.tire_cliff_warning is True


def test_live_gap_stabil_setelah_pemain_finis_lebih_dulu() -> None:
    """Setelah pemain finis lebih dulu, live gap tidak menyusut ke 0 sebelum rival finis."""
    sim = RaceSimulator(
        mode_numerik=True,
        h=0.5,
        player_plan=[StintSpec("Soft", 6, "Normal"), StintSpec("Medium", 9, "Normal")],
        rival_preset="conservative",
    )
    while not sim.player.finished:
        sim.step(0.5)

    assert not sim.rival.finished
    gap_tengah = sim.get_live_gap_s()
    assert gap_tengah == pytest.approx(-2.31, abs=0.02)

    while not sim.is_finished:
        sim.step(0.5)
    assert sim.get_live_gap_s() == pytest.approx(gap_tengah, abs=1e-9)
