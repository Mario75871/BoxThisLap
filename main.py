"""Entry point utama aplikasi Pygame untuk Box This Lap.

Mendukung argumen CLI untuk pengujian headless dan tangkapan layar otomatis:
    python main.py
    python main.py --autostart --frames 90 --shot preview_race.png
    python main.py --mode santai --speed 4 --autostart --frames 600 --shot preview_post.png
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

import pygame

import config
from engine.game_loop import GameApp


def build_arg_parser() -> argparse.ArgumentParser:
    """Membuat parser argumen baris perintah untuk main.py."""
    parser = argparse.ArgumentParser(
        prog="box-this-lap",
        description=f"{config.GAME_TITLE} — Simulasi Strategi Pit Formula 1 2D (15 Lap)",
    )
    parser.add_argument(
        "--frames",
        type=int,
        default=0,
        help="Jalankan tepat N frame lalu keluar bersih (0 = jalan interaktif).",
    )
    parser.add_argument(
        "--shot",
        type=str,
        default=None,
        help="Simpan frame terakhir ke berkas PNG (harus disertai --frames > 0).",
    )
    parser.add_argument(
        "--mode",
        choices=("numerik", "santai"),
        default="numerik",
        help="Mode simulasi awal: 'numerik' (Modul 6 + Modul 8) atau 'santai'.",
    )
    parser.add_argument(
        "--autostart",
        action="store_true",
        help="Langsung masuk state RACING tanpa menunggu tombol Mulai.",
    )
    parser.add_argument(
        "--speed",
        type=int,
        choices=(1, 4),
        default=1,
        help="Kecepatan animasi awal: 1 (1x) atau 4 (4x).",
    )
    parser.add_argument(
        "--post-tab",
        type=int,
        choices=(0, 1),
        default=0,
        help="Tab awal layar POST_RACE: 0 (Ringkasan) atau 1 (Rincian Numerik).",
    )
    parser.add_argument(
        "--rival",
        choices=("conservative", "balanced", "aggressive"),
        default="conservative",
        help="Strategi Rival AI: 'conservative' (0-stop), 'balanced' (1-stop), atau 'aggressive' (1-stop).",
    )
    parser.add_argument(
        "--screen",
        choices=("menu", "prerace", "about"),
        default="menu",
        help="Layar awal saat dibuka: 'menu' (default), 'prerace', atau 'about'.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Menginisialisasi Pygame, menjalankan GameApp, dan keluar bersih."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.frames < 0:
        parser.error("--frames tidak boleh bernilai negatif.")
    if args.shot and args.frames <= 0:
        parser.error("Gunakan --shot bersama --frames dengan nilai positif.")

    pygame.init()
    try:
        screen = pygame.display.set_mode(config.WINDOW_SIZE)
        pygame.display.set_caption(f"{config.GAME_TITLE} — {config.CIRCUIT_NAME}")

        app = GameApp(
            screen,
            mode_numerik=(args.mode == "numerik"),
            autostart=args.autostart,
            fast_mode=(args.speed == 4),
            initial_post_tab=args.post_tab,
            rival_preset=args.rival,
            initial_screen=args.screen,
        )
        frames = app.run(max_frames=args.frames, screenshot_path=args.shot)
        if args.frames > 0:
            print(f"RUN OK frames={frames} state={app.state.name}")
    finally:
        pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
