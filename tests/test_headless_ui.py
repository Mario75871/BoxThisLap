"""Smoke test headless UI untuk Box This Lap menggunakan SDL_VIDEODRIVER=dummy."""

from __future__ import annotations

import os
from pathlib import Path
import struct
import subprocess
import sys

import config

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _read_png_dimensions(png_path: Path) -> tuple[int, int]:
    """Membaca lebar dan tinggi gambar dari header IHDR berkas PNG."""
    data = png_path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "Berkas bukan PNG yang valid."
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def _headless_env() -> dict[str, str]:
    env = os.environ.copy()
    env["SDL_VIDEODRIVER"] = "dummy"
    env["SDL_AUDIODRIVER"] = "dummy"
    return env


def test_headless_racing_smoke_dan_screenshot_1280x720(tmp_path: Path) -> None:
    """main.py --autostart --frames 90 harus lulus tanpa error dan menghasilkan PNG 1280x720."""
    shot_path = tmp_path / "race_preview.png"
    proc = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "main.py"),
            "--autostart",
            "--frames",
            "90",
            "--shot",
            str(shot_path),
        ],
        cwd=str(PROJECT_ROOT),
        env=_headless_env(),
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
    assert "RUN OK frames=90" in proc.stdout
    assert shot_path.exists()
    assert _read_png_dimensions(shot_path) == config.WINDOW_SIZE


def test_headless_main_menu_dan_about(tmp_path: Path) -> None:
    """Default main.py membuka MAIN_MENU, dan --screen about membuka ABOUT (1280x720)."""
    for extra_args, expected_state, fname in (
        ([], "state=MAIN_MENU", "main_menu.png"),
        (["--screen", "about"], "state=ABOUT", "about.png"),
    ):
        shot_path = tmp_path / fname
        proc = subprocess.run(
            [
                sys.executable,
                str(PROJECT_ROOT / "main.py"),
                *extra_args,
                "--frames",
                "5",
                "--shot",
                str(shot_path),
            ],
            cwd=str(PROJECT_ROOT),
            env=_headless_env(),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
        assert expected_state in proc.stdout
        assert shot_path.exists()
        assert _read_png_dimensions(shot_path) == config.WINDOW_SIZE


def test_headless_prerace_mode_santai(tmp_path: Path) -> None:
    """main.py --screen prerace --mode santai --frames 10 harus lulus pada state PRE_RACE."""
    shot_path = tmp_path / "prerace_santai.png"
    proc = subprocess.run(
        [
            sys.executable,
            str(PROJECT_ROOT / "main.py"),
            "--screen",
            "prerace",
            "--mode",
            "santai",
            "--frames",
            "10",
            "--shot",
            str(shot_path),
        ],
        cwd=str(PROJECT_ROOT),
        env=_headless_env(),
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
    assert "state=PRE_RACE" in proc.stdout
    assert shot_path.exists()
    assert _read_png_dimensions(shot_path) == config.WINDOW_SIZE


def test_headless_postrace_selesai_penuh(tmp_path: Path) -> None:
    """Pada kecepatan 4x, 1950 frame sudah menyelesaikan 15 lap hingga POST_RACE Tab 1 & Tab 2."""
    for tab in (0, 1):
        shot_path = tmp_path / f"postrace_tab{tab}.png"
        proc = subprocess.run(
            [
                sys.executable,
                str(PROJECT_ROOT / "main.py"),
                "--autostart",
                "--speed",
                "4",
                "--post-tab",
                str(tab),
                "--frames",
                "1950",
                "--shot",
                str(shot_path),
            ],
            cwd=str(PROJECT_ROOT),
            env=_headless_env(),
            capture_output=True,
            text=True,
            timeout=60,
        )

        assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
        assert "state=POST_RACE" in proc.stdout
        assert shot_path.exists()
        assert _read_png_dimensions(shot_path) == config.WINDOW_SIZE


def test_shot_tanpa_frames_ditolak_cli() -> None:
    """Memberi --shot tanpa --frames positif harus mengembalikan exit code != 0."""
    proc = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "main.py"), "--shot", "invalid.png"],
        cwd=str(PROJECT_ROOT),
        env=_headless_env(),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode != 0


def test_solvers_dan_simulator_tidak_pernah_impor_pygame() -> None:
    """Memastikan dalam proses Python bersih, solvers dan simulator bebas pygame."""
    script = (
        "import sys, config, solvers.numerik, engine.simulator; "
        "assert 'pygame' not in sys.modules, 'pygame terimpor di modul headless!'; "
        "print('HEADLESS_OK')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0, proc.stderr
    assert "HEADLESS_OK" in proc.stdout
