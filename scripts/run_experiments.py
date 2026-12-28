"""Runner tabel eksperimen Konfigurasi A vs B (Modul 6 & 8) dan Uji Integrasi 15 Lap."""

from __future__ import annotations

from pathlib import Path
import sys

# Pastikan impor paket lokal tetap bekerja saat dipanggil via `python scripts/run_experiments.py`
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from engine.simulator import StintSpec, simulate_plan
from solvers.numerik import keausan, laju_keausan, penalti_lagrange


def _print_table(title: str, headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> None:
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    sep = "+-" + "-+-".join("-" * w for w in widths) + "-+"
    fmt = lambda cols: "| " + " | ".join(c.ljust(w) for c, w in zip(cols, widths)) + " |"

    print(f"\n=== {title} ===")
    print(sep)
    print(fmt(headers))
    print(sep)
    for row in rows:
        print(fmt(row))
    print(sep)


def run_modul6_table() -> None:
    c_k = config.COMPOUNDS["Soft"].c_k
    m_e = config.ENGINE_MODES["Normal"].m_e
    u = 8.0
    exact = c_k * m_e * (1.0 + 3.0 * config.CUBIC_WEAR_COEFF * (u ** 2))

    r_a = laju_keausan(u, c_k, m_e, h=2.0)
    r_b = laju_keausan(u, c_k, m_e, h=0.5)
    err_a = abs(r_a - exact)
    err_b = abs(r_b - exact)

    rows = [
        ("Konfig A (h = 2.0 lap)", f"{r_a:.6f}", f"{exact:.6f}", f"{err_a:.6f}", "-"),
        ("Konfig B (h = 0.5 lap)", f"{r_b:.6f}", f"{exact:.6f}", f"{err_b:.6f}", f"{err_a / err_b:.2f}x"),
    ]
    _print_table(
        "Modul 6 — Beda Tengah (Soft, Normal, u = 8 lap)",
        ("Konfigurasi", "r Numerik (%/lap)", "W'(8) Eksak", "Galat Absolut", "Rasio A/B"),
        rows,
    )
    print(f"Acuan keausan Soft Normal: W(6) = {keausan(6.0, c_k, m_e):.3f}%, W(10) = {keausan(10.0, c_k, m_e):.3f}%")


def run_modul8_table() -> None:
    cases = [
        ("Simpul 0 (r = 2.0)", 2.0, 0.10),
        ("Konfig A (r = 4.0)", 4.0, 0.26875),
        ("Simpul 1 (r = 6.0)", 6.0, 0.55),
        ("Simpul 2 (r = 10.0)", 10.0, 1.60),
        ("Konfig B (r = 12.0)", 12.0, 2.44375),
        ("Simpul 3 (r = 14.0)", 14.0, 3.55),
    ]
    rows = []
    for label, r, manual in cases:
        val = penalti_lagrange(r)
        rows.append((label, f"{r:.1f}", f"{val:.5f}", f"{manual:.5f}", f"{abs(val - manual):.2e}"))

    _print_table(
        "Modul 8 — Interpolasi Polinomial Lagrange (4 Titik Kalibrasi)",
        ("Kasus Uji", "r (%/lap)", "Delta t (s)", "Acuan Manual (s)", "Galat Absolut"),
        rows,
    )


def run_integration_table() -> None:
    scenarios = [
        ("Soft 6 + Med 9 (Numerik)", [StintSpec("Soft", 6), StintSpec("Medium", 9)], True),
        ("Soft 6 + Med 9 (Santai)", [StintSpec("Soft", 6), StintSpec("Medium", 9)], False),
        ("Hard 15 (Rival AI, Numerik)", [StintSpec("Hard", 15)], True),
        ("Soft 15 (0-stop, Numerik)", [StintSpec("Soft", 15)], True),
    ]
    results = [(name, simulate_plan(plan, mode_numerik=num, h=config.DEFAULT_H)) for name, plan, num in scenarios]
    rival_time = results[2][1].total_time_s

    rows = []
    for name, car in results:
        last = car.history[-1]
        gap = car.total_time_s - rival_time
        gap_str = f"{gap:+.2f} s" if name != "Hard 15 (Rival AI, Numerik)" else "Acuan AI"
        comps = "+".join(c[0] for c in config.COMPOUND_ORDER if c in car.used_compounds)
        if name == "Hard 15 (Rival AI, Numerik)":
            status = "Rival AI"
        elif car.total_time_s < rival_time and len(car.used_compounds) >= config.MIN_COMPOUNDS_REQUIRED:
            status = "MENANG"
        else:
            status = "KALAH/GAGAL"
        rows.append(
            (name, f"{car.total_time_s:.2f} s", gap_str, f"{last.wear_pct:.2f}%", f"{car.punctures}x", comps, status)
        )

    _print_table(
        "Uji Integrasi — Sirkuit Nusantara (15 Lap, Normal, h = 0.5 lap)",
        ("Strategi", "Total Finis", "vs Rival AI", "Aus Akhir", "Pecah", "Kompon", "Hasil"),
        rows,
    )
    one_stop = results[0][1]
    s1 = sum(r.lap_time_s for r in one_stop.history[:6])
    s2 = sum(r.lap_time_s for r in one_stop.history[6:])
    print(
        f"Detail 1-Stop Numerik: Stint 1 = {s1:.2f} s (W={one_stop.history[5].wear_pct:.2f}%, "
        f"r={one_stop.history[5].wear_rate:.2f} %/lap) | Pit = {config.PIT_STOP_TIME:.1f} s | "
        f"Stint 2 = {s2:.2f} s (W={one_stop.history[-1].wear_pct:.2f}%, "
        f"r={one_stop.history[-1].wear_rate:.2f} %/lap)"
    )


def main() -> int:
    run_modul6_table()
    run_modul8_table()
    run_integration_table()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
