"""Renderer 2D top-down, HUD pit wall, mini grafik telemetri, dan TextCache.

Dirancang ringan untuk Intel Core i3-4030U (target stabil 60 FPS pada 1280 x 720):
- Lapisan statis Sirkuit Nusantara di-pre-render sekali ke satu Surface.convert().
- Seluruh teks menggunakan TextCache agar font.render() hanya dipanggil saat teks berubah.
- Hanya memakai API standar legacy pygame 2.6.1 (tanpa FRect / get_frect).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import TYPE_CHECKING

import pygame

import config
from engine.simulator import CarState, LapRecord, LiveTelemetry, RaceSimulator
from engine.track import CircuitTrack

if TYPE_CHECKING:
    from engine.game_loop import GameState


class TextCache:
    """Cache surface teks untuk mencegah panggilan font.render() berulang per frame."""

    def __init__(self, max_entries: int = 512) -> None:
        self._max_entries = max_entries
        self._fonts: dict[str, pygame.font.Font] = {
            "ui_xs": pygame.font.SysFont("segoeui,dejavusans,arial", 14),
            "ui_xs_b": pygame.font.SysFont("segoeui,dejavusans,arial", 14, bold=True),
            "ui_sm": pygame.font.SysFont("segoeui,dejavusans,arial", config.FONT_SIZES["small"]),
            "ui_sm_b": pygame.font.SysFont(
                "segoeui,dejavusans,arial", config.FONT_SIZES["small"], bold=True
            ),
            "ui_md": pygame.font.SysFont("segoeui,dejavusans,arial", config.FONT_SIZES["body"]),
            "ui_md_b": pygame.font.SysFont(
                "segoeui,dejavusans,arial", config.FONT_SIZES["body"], bold=True
            ),
            "ui_sub": pygame.font.SysFont(
                "segoeui,dejavusans,arial", config.FONT_SIZES["subtitle"], bold=True
            ),
            "ui_title": pygame.font.SysFont(
                "segoeui,dejavusans,arial", config.FONT_SIZES["title"], bold=True
            ),
            "ui_hero": pygame.font.SysFont(
                "segoeui,dejavusans,arial", config.FONT_SIZES["hero"], bold=True
            ),
            "mono_xs": pygame.font.SysFont("consolas,dejavusansmono,couriernew", 14),
            "mono_sm": pygame.font.SysFont(
                "consolas,dejavusansmono,couriernew", config.FONT_SIZES["small"]
            ),
            "mono_sm_b": pygame.font.SysFont(
                "consolas,dejavusansmono,couriernew", config.FONT_SIZES["small"], bold=True
            ),
            "mono_md": pygame.font.SysFont(
                "consolas,dejavusansmono,couriernew", config.FONT_SIZES["body"], bold=True
            ),
            "mono_lg": pygame.font.SysFont(
                "consolas,dejavusansmono,couriernew", 22, bold=True
            ),
        }
        self._cache: dict[tuple[str, str, tuple[int, int, int]], pygame.Surface] = {}

    def render(
        self,
        font_key: str,
        text: str,
        color: tuple[int, int, int],
    ) -> pygame.Surface:
        """Mengambil surface teks dari cache atau merender jika belum ada."""
        key = (font_key, text, color)
        surf = self._cache.get(key)
        if surf is None:
            if len(self._cache) >= self._max_entries:
                self._cache.clear()
            surf = self._fonts[font_key].render(text, True, color)
            self._cache[key] = surf
        return surf


@dataclass
class UIButton:
    """Definisi tombol interaktif pada HUD dan overlay."""

    action_id: str
    rect: pygame.Rect
    label: str
    active: bool = False
    enabled: bool = True
    accent: tuple[int, int, int] = config.COLORS["accent_cyan"]
    font_key: str = "ui_sm_b"


class GameRenderer:
    """Renderer lengkap untuk Box This Lap pada resolusi 1280 x 720."""

    def __init__(self, screen: pygame.Surface, track: CircuitTrack) -> None:
        self.screen = screen
        self.track = track
        self.text = TextCache()
        self.buttons: list[UIButton] = []

        self._top_bar = pygame.Rect(config.LAYOUT["top_bar"])
        self._track_rect = pygame.Rect(config.LAYOUT["track_panel"])
        self._chart_rect = pygame.Rect(config.LAYOUT["chart_panel"])
        self._telemetry_rect = pygame.Rect(config.LAYOUT["telemetry_panel"])
        self._controls_rect = pygame.Rect(config.LAYOUT["controls_panel"])
        self._history_rect = pygame.Rect(config.LAYOUT["history_panel"])

        self._track_surface = self._prerender_track_surface()
        self._dim_overlay = pygame.Surface(config.WINDOW_SIZE, pygame.SRCALPHA)
        self._dim_overlay.fill((8, 12, 20, 175))

    # ------------------------------------------------------------------
    # Pre-render Lapisan Lintasan Statis (1x saat inisialisasi)
    # ------------------------------------------------------------------
    def _prerender_track_surface(self) -> pygame.Surface:
        """Menggambar Sirkuit Nusantara ke satu Surface statis agar cepat di-blit."""
        w, h = self._track_rect.size
        surf = pygame.Surface((w, h)).convert()
        surf.fill(config.COLORS["track_grass"])

        # Grid taktis halus
        grid_color = (22, 42, 40)
        for gx in range(0, w, 40):
            pygame.draw.line(surf, grid_color, (gx, 0), (gx, h), 1)
        for gy in range(0, h, 40):
            pygame.draw.line(surf, grid_color, (0, gy), (w, gy), 1)

        pts = [(p.x, p.y) for p in self.track.points]
        pit_pts = [(p.x, p.y) for p in self.track.pit_points]

        # Area luar aspal (runoff / pembatas trek)
        self._draw_closed_ribbon(
            surf, pts, config.COLORS["track_border"], self.track.track_width + 12
        )

        # Kerb merah-putih pada tikungan
        n = len(self.track.points)
        for start_f, end_f in self.track.KERB_SEGMENTS:
            i0 = int(start_f * n)
            i1 = int(end_f * n)
            for idx in range(i0, i1, 2):
                p_a = self.track.points[idx % n]
                p_b = self.track.points[(idx + 2) % n]
                n_a = self.track.normals[idx % n]
                n_b = self.track.normals[(idx + 2) % n]
                kerb_col = (
                    config.COLORS["kerb_red"]
                    if ((idx - i0) // 2) % 2 == 0
                    else config.COLORS["kerb_white"]
                )
                offset = self.track.track_width * 0.5 + 3.0
                for side in (-1.0, 1.0):
                    a = p_a + n_a * (offset * side)
                    b = p_b + n_b * (offset * side)
                    pygame.draw.line(surf, kerb_col, (a.x, a.y), (b.x, b.y), 4)

        # Jalur Pit Lane (apron + jalur aspal)
        pygame.draw.lines(surf, config.COLORS["track_border"], False, pit_pts, 20)
        pygame.draw.lines(surf, config.COLORS["track_pit_lane"], False, pit_pts, 14)

        # Kotak Pit Box di tengah pit lane
        pb = self.track.pit_box_pos
        pit_box = pygame.Rect(int(pb.x - 28), int(pb.y - 10), 56, 20)
        pygame.draw.rect(surf, (48, 60, 82), pit_box, border_radius=3)
        pygame.draw.rect(surf, config.COLORS["accent_amber"], pit_box, width=2, border_radius=3)

        # Aspal utama lintasan
        self._draw_closed_ribbon(
            surf, pts, config.COLORS["track_asphalt"], self.track.track_width
        )

        # Garis tengah balap putus-putus halus
        dash_col = (68, 78, 96)
        for i in range(0, n, 6):
            a = self.track.points[i]
            b = self.track.points[(i + 3) % n]
            pygame.draw.line(surf, dash_col, (a.x, a.y), (b.x, b.y), 1)

        # Garis Start / Finish kotak-kotak
        sp = self.track.start_pos
        sn = self.track.start_normal
        st = self.track.start_tangent
        half_w = self.track.track_width * 0.5
        squares = 6
        for row in range(2):
            for col in range(squares):
                f0 = -half_w + (col / squares) * (2.0 * half_w)
                f1 = -half_w + ((col + 1) / squares) * (2.0 * half_w)
                t0 = (row - 1) * 4.0
                t1 = row * 4.0
                poly = [
                    sp + sn * f0 + st * t0,
                    sp + sn * f1 + st * t0,
                    sp + sn * f1 + st * t1,
                    sp + sn * f0 + st * t1,
                ]
                color = (
                    config.COLORS["kerb_white"]
                    if (row + col) % 2 == 0
                    else (18, 22, 30)
                )
                pygame.draw.polygon(surf, color, [(v.x, v.y) for v in poly])

        # Panah arah lintasan di kanan garis start
        arrow_base = sp + st * 22
        arrow_tip = sp + st * 44
        pygame.draw.line(
            surf, config.COLORS["accent_cyan"], (arrow_base.x, arrow_base.y), (arrow_tip.x, arrow_tip.y), 2
        )
        left_wing = arrow_tip - st * 8 + sn * 5
        right_wing = arrow_tip - st * 8 - sn * 5
        pygame.draw.polygon(
            surf,
            config.COLORS["accent_cyan"],
            [(arrow_tip.x, arrow_tip.y), (left_wing.x, left_wing.y), (right_wing.x, right_wing.y)],
        )

        # Label Sirkuit & Pit Lane
        lbl_circuit = self.text.render(
            "ui_sub", f"{config.CIRCUIT_NAME.upper()}  •  2D TOP-DOWN", config.COLORS["text_primary"]
        )
        surf.blit(lbl_circuit, (18, 14))

        lbl_pit = self.text.render("mono_xs", "PIT LANE (+20.0s)", config.COLORS["accent_amber"])
        surf.blit(lbl_pit, (int(pb.x - lbl_pit.get_width() // 2), int(pb.y - 28)))

        lbl_sf = self.text.render("mono_xs", "START / FINISH", config.COLORS["text_secondary"])
        surf.blit(lbl_sf, (int(sp.x - lbl_sf.get_width() // 2), int(sp.y + 24)))

        # Legenda mobil di pojok kanan atas panel lintasan
        leg_x = w - 235
        pygame.draw.circle(surf, config.COLORS["player_car"], (leg_x, 25), 6)
        surf.blit(self.text.render("ui_xs", "Pemain", config.COLORS["text_primary"]), (leg_x + 12, 17))
        pygame.draw.circle(surf, config.COLORS["rival_car"], (leg_x + 100, 25), 6)
        surf.blit(self.text.render("ui_xs", "Rival AI", config.COLORS["text_primary"]), (leg_x + 112, 17))

        # Border panel
        pygame.draw.rect(surf, config.COLORS["panel_border"], (0, 0, w, h), width=2, border_radius=8)
        return surf

    @staticmethod
    def _draw_closed_ribbon(
        surf: pygame.Surface,
        pts: list[tuple[float, float]],
        color: tuple[int, int, int],
        width: int,
    ) -> None:
        """Menggambar pita lintasan tertutup dengan sambungan bulat di tiap titik."""
        pygame.draw.lines(surf, color, True, pts, width)
        radius = max(1, width // 2)
        for idx in range(0, len(pts), 4):
            x, y = pts[idx]
            pygame.draw.circle(surf, color, (int(x), int(y)), radius)

    # ------------------------------------------------------------------
    # Hit Testing Tombol
    # ------------------------------------------------------------------
    def hit_test(self, pos: tuple[int, int]) -> str | None:
        """Mengembalikan action_id tombol teratas yang diklik, atau None."""
        for btn in reversed(self.buttons):
            if btn.enabled and btn.rect.collidepoint(pos):
                return btn.action_id
        return None

    # ------------------------------------------------------------------
    # Render Frame Lengkap
    # ------------------------------------------------------------------
    def render(
        self,
        sim: RaceSimulator,
        state: GameState,
        *,
        fast_mode: bool,
        mouse_pos: tuple[int, int],
        fps: float = 60.0,
        status_toast: str = "",
    ) -> None:
        """Merender seluruh layar 1280 x 720 dari belakang ke depan."""
        from engine.game_loop import GameState as GS

        self.buttons = []
        self.screen.fill(config.COLORS["bg"])

        telemetry = sim.get_live_telemetry(sim.player)

        # 1. Lapisan lintasan + mobil F1
        self.screen.blit(self._track_surface, self._track_rect.topleft)
        self._draw_cars_on_track(sim, telemetry)

        # 2. Panel bawah: Mini Grafik Telemetri
        self._draw_telemetry_charts(sim)

        # 3. Bilah atas (Mode, Kecepatan, Lap, Gap)
        self._draw_top_bar(sim, state, fast_mode=fast_mode, fps=fps)

        # 4. Panel kanan: Telemetri Live, Kontrol Strategi, Riwayat Lap
        self._draw_telemetry_panel(sim, telemetry)
        self._draw_controls_panel(sim, state, telemetry)
        self._draw_history_panel(sim)

        # 5. Toast singkat (jika ada pesan status)
        if status_toast:
            self._draw_status_toast(status_toast)

        # 6. Render tombol HUD dasar lebih dulu agar modal PAUSED / POST_RACE
        #    menutupi seluruh latar belakang secara bersih (focus trap visual).
        is_modal = state in (GS.PAUSED, GS.POST_RACE)
        for btn in self.buttons:
            hovered = (not is_modal) and btn.enabled and btn.rect.collidepoint(mouse_pos)
            self._draw_button(btn, hovered=hovered)

        # 7. Overlay sesuai state aktif + tombol khusus overlay
        if state == GS.PRE_RACE:
            pre_start_idx = len(self.buttons)
            self._draw_prerace_overlay(sim)
            for btn in self.buttons[pre_start_idx:]:
                self._draw_button(btn, hovered=btn.enabled and btn.rect.collidepoint(mouse_pos))
        elif state == GS.PAUSED:
            self.buttons = []
            self._draw_paused_overlay()
            for btn in self.buttons:
                self._draw_button(btn, hovered=btn.enabled and btn.rect.collidepoint(mouse_pos))
        elif state == GS.POST_RACE:
            self.buttons = []
            self._draw_postrace_overlay(sim)
            for btn in self.buttons:
                self._draw_button(btn, hovered=btn.enabled and btn.rect.collidepoint(mouse_pos))

    # ------------------------------------------------------------------
    # Gambar Mobil F1 Top-Down
    # ------------------------------------------------------------------
    def _draw_cars_on_track(self, sim: RaceSimulator, player_tel: LiveTelemetry) -> None:
        # Rival AI digambar lebih dulu agar mobil pemain tetap jelas di atasnya
        if sim.rival.in_pit_timer > 0.0:
            r_pos, r_head = self.track.get_pit_box_pose(lane_offset=-6.0, world_space=True)
        else:
            r_pos, r_head = self.track.sample_position_and_heading(
                sim.rival.lap_progress, lane_offset=6.5, world_space=True
            )
        self._draw_f1_car(
            r_pos,
            r_head,
            body_color=config.COLORS["rival_car"],
            compound=sim.rival.compound,
            tag="AI",
            in_pit_timer=sim.rival.in_pit_timer,
        )

        if sim.player.in_pit_timer > 0.0:
            p_pos, p_head = self.track.get_pit_box_pose(lane_offset=4.0, world_space=True)
        else:
            p_pos, p_head = self.track.sample_position_and_heading(
                sim.player.lap_progress, lane_offset=-6.5, world_space=True
            )
        self._draw_f1_car(
            p_pos,
            p_head,
            body_color=config.COLORS["player_car"],
            compound=sim.player.compound,
            tag="YOU",
            in_pit_timer=sim.player.in_pit_timer,
            warning=player_tel.tire_cliff_warning,
        )

    def _draw_f1_car(
        self,
        pos: pygame.Vector2,
        heading: float,
        *,
        body_color: tuple[int, int, int],
        compound: str,
        tag: str,
        in_pit_timer: float = 0.0,
        warning: bool = False,
    ) -> None:
        cos_a = math.cos(heading)
        sin_a = math.sin(heading)

        def to_world(lx: float, ly: float) -> tuple[float, float]:
            return (
                pos.x + lx * cos_a - ly * sin_a,
                pos.y + lx * sin_a + ly * cos_a,
            )

        # Halo peringatan tire cliff
        if warning:
            pygame.draw.circle(
                self.screen, config.COLORS["accent_red"], (int(pos.x), int(pos.y)), 18, width=2
            )

        # 4 Roda hitam
        wheel_color = (15, 18, 24)
        for wx, wy in ((7.0, -6.5), (7.0, 6.5), (-7.0, -7.0), (-7.0, 7.0)):
            wheel_poly = [
                to_world(wx - 3.0, wy - 2.0),
                to_world(wx + 3.0, wy - 2.0),
                to_world(wx + 3.0, wy + 2.0),
                to_world(wx - 3.0, wy + 2.0),
            ]
            pygame.draw.polygon(self.screen, wheel_color, wheel_poly)

        # Sayap depan & belakang
        front_wing = [
            to_world(11.0, -7.5),
            to_world(14.0, -7.5),
            to_world(14.0, 7.5),
            to_world(11.0, 7.5),
        ]
        rear_wing = [
            to_world(-13.5, -7.0),
            to_world(-10.5, -7.0),
            to_world(-10.5, 7.0),
            to_world(-13.5, 7.0),
        ]
        pygame.draw.polygon(self.screen, body_color, front_wing)
        pygame.draw.polygon(self.screen, body_color, rear_wing)

        # Bodi utama & hidung mobil F1
        chassis = [
            to_world(13.0, 0.0),
            to_world(5.0, -4.5),
            to_world(-10.5, -5.0),
            to_world(-10.5, 5.0),
            to_world(5.0, 4.5),
        ]
        pygame.draw.polygon(self.screen, body_color, chassis)
        pygame.draw.polygon(self.screen, (15, 23, 36), chassis, width=1)

        # Kokpit + indikator warna kompon ban
        comp_spec = config.COMPOUNDS[compound]
        cockpit = to_world(-1.0, 0.0)
        pygame.draw.circle(self.screen, (15, 20, 30), (int(cockpit[0]), int(cockpit[1])), 4)
        pygame.draw.circle(
            self.screen, comp_spec.color_rgb, (int(cockpit[0]), int(cockpit[1])), 2
        )

        # Label singkat mobil
        label_txt = f"{tag} [{comp_spec.code}]"
        if in_pit_timer > 0.0:
            label_txt = f"PIT {in_pit_timer:.1f}s"
        lbl = self.text.render("mono_xs", label_txt, config.COLORS["text_primary"])
        lx = int(pos.x - lbl.get_width() // 2)
        ly = int(pos.y - 26)
        pill = pygame.Rect(lx - 4, ly - 2, lbl.get_width() + 8, lbl.get_height() + 4)
        pygame.draw.rect(self.screen, (14, 20, 32), pill, border_radius=4)
        pygame.draw.rect(self.screen, body_color, pill, width=1, border_radius=4)
        self.screen.blit(lbl, (lx, ly))

    # ------------------------------------------------------------------
    # Bilah Atas (Top Bar)
    # ------------------------------------------------------------------
    def _draw_top_bar(
        self,
        sim: RaceSimulator,
        state: GameState,
        *,
        fast_mode: bool,
        fps: float,
    ) -> None:
        from engine.game_loop import GameState as GS

        pygame.draw.rect(self.screen, config.COLORS["panel"], self._top_bar)
        pygame.draw.line(
            self.screen,
            config.COLORS["panel_border"],
            (0, self._top_bar.bottom - 1),
            (config.WINDOW_WIDTH, self._top_bar.bottom - 1),
            2,
        )

        # Judul singkat di kiri
        title_s = self.text.render("ui_sub", config.GAME_TITLE.upper(), config.COLORS["accent_cyan"])
        self.screen.blit(title_s, (18, 15))

        # Tombol Mode Numerik / Santai
        mode_lbl = (
            "[M] Mode: Numerik (2 Modul)" if sim.mode_numerik else "[M] Mode: Santai (0 Penalti)"
        )
        mode_can_toggle = state in (GS.PRE_RACE, GS.POST_RACE)
        self.buttons.append(
            UIButton(
                action_id="toggle_mode",
                rect=pygame.Rect(195, 10, 270, 36),
                label=mode_lbl,
                active=sim.mode_numerik,
                enabled=mode_can_toggle,
                accent=config.COLORS["accent_cyan"]
                if sim.mode_numerik
                else config.COLORS["accent_amber"],
                font_key="ui_sm_b",
            )
        )

        # Tombol Kecepatan Animasi 1x / 4x
        speed_lbl = "[F] Animasi: 4x" if fast_mode else "[F] Animasi: 1x"
        self.buttons.append(
            UIButton(
                action_id="toggle_speed",
                rect=pygame.Rect(477, 10, 155, 36),
                label=speed_lbl,
                active=fast_mode,
                enabled=True,
                accent=config.COLORS["accent_green"],
                font_key="ui_sm_b",
            )
        )

        # Tombol Mulai / Pause / Lanjut
        if state == GS.PRE_RACE:
            play_lbl = "[Space] Mulai"
        elif state == GS.RACING:
            play_lbl = "[Space] Pause"
        elif state == GS.PAUSED:
            play_lbl = "[Space] Lanjut"
        else:
            play_lbl = "[R] Ulangi"
        self.buttons.append(
            UIButton(
                action_id="toggle_pause",
                rect=pygame.Rect(644, 10, 140, 36),
                label=play_lbl,
                active=(state == GS.RACING),
                enabled=True,
                accent=config.COLORS["accent_cyan"],
                font_key="ui_sm_b",
            )
        )

        # Indikator Lap & Gap ke Rival
        lap_disp = min(sim.player.current_lap, sim.total_laps)
        lap_surf = self.text.render(
            "mono_lg", f"LAP {lap_disp:02d} / {sim.total_laps:02d}", config.COLORS["text_primary"]
        )
        self.screen.blit(lap_surf, (815, 16))

        gap_s = sim.get_live_gap_s()
        gap_sign = "+" if gap_s > 0.005 else ""
        gap_col = (
            config.COLORS["accent_green"]
            if gap_s <= 0.0
            else config.COLORS["accent_red"]
        )
        gap_surf = self.text.render("mono_lg", f"GAP {gap_sign}{gap_s:.2f}s", gap_col)
        self.screen.blit(gap_surf, (995, 16))

        # FPS kecil di pojok kanan
        fps_surf = self.text.render("mono_xs", f"{fps:4.0f} FPS", config.COLORS["text_muted"])
        self.screen.blit(fps_surf, (config.WINDOW_WIDTH - fps_surf.get_width() - 16, 21))

    # ------------------------------------------------------------------
    # Panel Kanan 1: PIT WALL — TELEMETRI LIVE
    # ------------------------------------------------------------------
    def _draw_telemetry_panel(self, sim: RaceSimulator, tel: LiveTelemetry) -> None:
        r = self._telemetry_rect
        self._draw_panel_box(r, "PIT WALL — TELEMETRI LIVE")

        x_lbl = r.x + 16
        x_val = r.right - 16
        y = r.y + 42

        comp_spec = config.COMPOUNDS[tel.compound]
        # Baris 1: Kompon aktif + lencana warna + kode S/M/H
        self.screen.blit(
            self.text.render("ui_sm", "Kompon Aktif", config.COLORS["text_secondary"]), (x_lbl, y)
        )
        badge_txt = f"[{comp_spec.code}] {comp_spec.name.upper()}"
        badge_surf = self.text.render("mono_sm_b", badge_txt, (12, 16, 24))
        badge_rect = pygame.Rect(
            x_val - badge_surf.get_width() - 16, y - 2, badge_surf.get_width() + 16, 24
        )
        pygame.draw.rect(self.screen, comp_spec.color_rgb, badge_rect, border_radius=5)
        self.screen.blit(badge_surf, (badge_rect.x + 8, badge_rect.y + 3))
        y += 30

        # Baris 2: Umur Ban & Status Aturan 2 Kompon
        used_codes = "/".join(
            config.COMPOUNDS[c].code
            for c in config.COMPOUND_ORDER
            if c in sim.player.used_compounds
        )
        rule_ok = len(sim.player.used_compounds) >= config.MIN_COMPOUNDS_REQUIRED
        rule_txt = f"Pakai: {used_codes} ({'OK' if rule_ok else 'Wajib >=2'})"
        rule_col = config.COLORS["accent_green"] if rule_ok else config.COLORS["accent_amber"]
        self.screen.blit(
            self.text.render("ui_sm", f"Umur Ban (u): {tel.tire_age} lap", config.COLORS["text_primary"]),
            (x_lbl, y),
        )
        rs = self.text.render("mono_xs", rule_txt, rule_col)
        self.screen.blit(rs, (x_val - rs.get_width(), y + 3))
        y += 28

        # Baris 3: Keausan W(u) + progress bar + zona Tire Cliff 75%
        wear_label = "Keausan W(u)"
        if tel.tire_cliff_warning:
            wear_label = "Keausan W(u)  [!] CLIFF"
        wear_col = (
            config.COLORS["accent_red"]
            if tel.tire_cliff_warning
            else config.COLORS["text_secondary"]
        )
        self.screen.blit(self.text.render("ui_sm_b", wear_label, wear_col), (x_lbl, y))
        wear_val = self.text.render(
            "mono_sm_b",
            f"{tel.wear_pct:5.1f}%",
            config.COLORS["accent_red"]
            if tel.tire_cliff_warning
            else config.COLORS["text_primary"],
        )
        self.screen.blit(wear_val, (x_val - wear_val.get_width(), y))
        y += 24

        bar_rect = pygame.Rect(x_lbl, y, r.w - 32, 16)
        pygame.draw.rect(self.screen, (14, 19, 30), bar_rect, border_radius=4)
        fill_ratio = max(0.0, min(1.0, tel.wear_pct / 100.0))
        if fill_ratio > 0.0:
            fill_w = max(2, int(bar_rect.w * fill_ratio))
            if tel.wear_pct >= config.TIRE_CLIFF_WARNING_PCT:
                bar_col = config.COLORS["accent_red"]
            elif tel.wear_pct >= 45.0:
                bar_col = config.COLORS["accent_amber"]
            else:
                bar_col = config.COLORS["accent_green"]
            pygame.draw.rect(
                self.screen,
                bar_col,
                pygame.Rect(bar_rect.x, bar_rect.y, fill_w, bar_rect.h),
                border_radius=4,
            )
        # Garis penanda 75% Tire Cliff
        cliff_x = bar_rect.x + int(bar_rect.w * (config.TIRE_CLIFF_WARNING_PCT / 100.0))
        pygame.draw.line(
            self.screen, config.COLORS["kerb_white"], (cliff_x, bar_rect.y - 2), (cliff_x, bar_rect.bottom + 2), 2
        )
        pygame.draw.rect(self.screen, config.COLORS["panel_border"], bar_rect, width=1, border_radius=4)
        y += 26

        # Baris 4–7: Angka Numerik (Modul 6, Modul 8, Waktu Lap, Total)
        pen_str = (
            f"+{tel.penalty_s:.2f} s/lap" if sim.mode_numerik else "0.00 s (Santai)"
        )
        rows = [
            ("Laju r (Modul 6)", f"{tel.wear_rate:.2f} %/lap", config.COLORS["accent_cyan"]),
            ("Penalti (Modul 8)", pen_str, config.COLORS["accent_amber"] if sim.mode_numerik else config.COLORS["text_muted"]),
            ("Est. Waktu Lap", f"{tel.projected_lap_time_s:.2f} s", config.COLORS["text_primary"]),
            ("Total Waktu", f"{tel.total_time_s:.2f} s", config.COLORS["text_primary"]),
        ]
        for label, val, col in rows:
            self.screen.blit(
                self.text.render("ui_sm", label, config.COLORS["text_secondary"]), (x_lbl, y)
            )
            vs = self.text.render("mono_sm_b", val, col)
            self.screen.blit(vs, (x_val - vs.get_width(), y))
            y += 26

    # ------------------------------------------------------------------
    # Panel Kanan 2: KONTROL STRATEGI
    # ------------------------------------------------------------------
    def _draw_controls_panel(
        self,
        sim: RaceSimulator,
        state: GameState,
        tel: LiveTelemetry,
    ) -> None:
        from engine.game_loop import GameState as GS

        r = self._controls_rect
        self._draw_panel_box(r, "KONTROL STRATEGI")

        pad = 14
        inner_w = r.w - pad * 2
        gap = 8
        btn_w = (inner_w - gap * 2) // 3
        y = r.y + 38

        # Row 1: Mode Mesin [1] Eco [2] Normal [3] Push
        hotkeys_eng = ("1", "2", "3")
        for idx, mode_name in enumerate(config.ENGINE_MODE_ORDER):
            spec = config.ENGINE_MODES[mode_name]
            bx = r.x + pad + idx * (btn_w + gap)
            self.buttons.append(
                UIButton(
                    action_id=f"engine_{mode_name.lower()}",
                    rect=pygame.Rect(bx, y, btn_w, 34),
                    label=f"[{hotkeys_eng[idx]}] {mode_name}",
                    active=(sim.player.engine_mode == mode_name),
                    enabled=(state in (GS.PRE_RACE, GS.RACING)),
                    accent=spec.color_rgb,
                    font_key="ui_sm_b",
                )
            )
        y += 42

        # Row 2: Kompon Ban (Start saat PRE_RACE, Pit Berikutnya saat RACING)
        comp_hint = (
            "Kompon Start [Q/W/E]:" if state == GS.PRE_RACE else "Kompon Pit Berikutnya [Q/W/E]:"
        )
        self.screen.blit(
            self.text.render("ui_xs", comp_hint, config.COLORS["text_secondary"]),
            (r.x + pad, y - 2),
        )
        y += 18

        hotkeys_comp = ("Q", "W", "E")
        short_names = {"Soft": "Soft", "Medium": "Med", "Hard": "Hard"}
        selected_comp = (
            sim.player.compound if state == GS.PRE_RACE else sim.player.next_compound
        )
        for idx, comp_name in enumerate(config.COMPOUND_ORDER):
            spec = config.COMPOUNDS[comp_name]
            bx = r.x + pad + idx * (btn_w + gap)
            self.buttons.append(
                UIButton(
                    action_id=f"compound_{comp_name.lower()}",
                    rect=pygame.Rect(bx, y, btn_w, 32),
                    label=f"[{hotkeys_comp[idx]}] {spec.code} {short_names[comp_name]}",
                    active=(selected_comp == comp_name),
                    enabled=(state in (GS.PRE_RACE, GS.RACING)),
                    accent=spec.color_rgb,
                    font_key="ui_xs_b",
                )
            )
        y += 38

        # Row 3: Tombol BOX THIS LAP
        pit_enabled = (
            state == GS.RACING
            and not sim.player.finished
            and sim.player.current_lap < sim.total_laps
            and not tel.in_pit
        )
        if tel.in_pit:
            box_label = f"SEDANG PIT STOP ({tel.in_pit_timer:.1f}s)"
        elif tel.pit_requested:
            next_c = config.COMPOUNDS[sim.player.next_compound].code
            box_label = f"[B] BOX AKTIF -> [{next_c}] (KLIK BATAL)"
        else:
            box_label = f"[B] BOX THIS LAP (+{config.PIT_STOP_TIME:.1f}s)"

        self.buttons.append(
            UIButton(
                action_id="toggle_pit",
                rect=pygame.Rect(r.x + pad, y, inner_w, 34),
                label=box_label,
                active=(tel.pit_requested or tel.in_pit),
                enabled=pit_enabled,
                accent=config.COLORS["accent_amber"]
                if not tel.in_pit
                else config.COLORS["accent_red"],
                font_key="ui_sm_b",
            )
        )

    # ------------------------------------------------------------------
    # Panel Kanan 3: RIWAYAT LAP TERKUNCI
    # ------------------------------------------------------------------
    def _draw_history_panel(self, sim: RaceSimulator) -> None:
        r = self._history_rect
        self._draw_panel_box(r, "RIWAYAT LAP (TERKUNCI)")

        hist = sim.player.history
        if not hist:
            empty = self.text.render(
                "ui_sm", "Belum ada lap terkunci.", config.COLORS["text_muted"]
            )
            self.screen.blit(empty, (r.x + 16, r.y + 52))
            return

        # Tampilkan 6 lap terakhir (terbaru di atas)
        recent = list(reversed(hist[-6:]))
        y = r.y + 38
        for rec in recent:
            self._draw_history_row(r.x + 14, y, r.w - 28, rec)
            y += 22

    def _draw_history_row(self, x: int, y: int, width: int, rec: LapRecord) -> None:
        comp_spec = config.COMPOUNDS[rec.compound]
        tag = f"L{rec.lap:02d} [{comp_spec.code}]"
        self.screen.blit(self.text.render("mono_xs", tag, comp_spec.color_rgb), (x, y))

        info = f"{rec.lap_time_s:5.2f}s  W:{rec.wear_pct:4.1f}%  r:{rec.wear_rate:4.1f}"
        self.screen.blit(
            self.text.render("mono_xs", info, config.COLORS["text_primary"]), (x + 76, y)
        )

        if rec.puncture:
            note = self.text.render("mono_xs", "PECAH!", config.COLORS["accent_red"])
            self.screen.blit(note, (x + width - note.get_width(), y))
        elif rec.pit_s > 0.0:
            note = self.text.render("mono_xs", "+PIT", config.COLORS["accent_amber"])
            self.screen.blit(note, (x + width - note.get_width(), y))

    # ------------------------------------------------------------------
    # Panel Bawah Kiri: MINI GRAFIK TELEMETRI (Waktu Lap & Keausan W(u))
    # ------------------------------------------------------------------
    def _draw_telemetry_charts(self, sim: RaceSimulator) -> None:
        r = self._chart_rect
        self._draw_panel_box(r, "GRAFIK TELEMETRI REAL-TIME (LAP 1 – 15)")

        pad = 14
        gap = 18
        chart_w = (r.w - pad * 2 - gap) // 2
        chart_h = r.h - 46
        y0 = r.y + 34

        left_rect = pygame.Rect(r.x + pad, y0, chart_w, chart_h)
        right_rect = pygame.Rect(r.x + pad + chart_w + gap, y0, chart_w, chart_h)

        self._draw_lap_time_chart(left_rect, sim)
        self._draw_wear_chart(right_rect, sim)

    def _draw_lap_time_chart(self, rect: pygame.Rect, sim: RaceSimulator) -> None:
        pygame.draw.rect(self.screen, (14, 19, 30), rect, border_radius=6)
        pygame.draw.rect(self.screen, config.COLORS["panel_border"], rect, width=1, border_radius=6)

        hdr = self.text.render("ui_xs", "Waktu Lap (s) — Pemain vs Rival", config.COLORS["text_secondary"])
        self.screen.blit(hdr, (rect.x + 10, rect.y + 6))

        plot = pygame.Rect(rect.x + 44, rect.y + 34, rect.w - 56, rect.h - 46)
        y_min, y_max = 79.0, 86.0

        # Grid horizontal & label sumbu Y
        for val in (80.0, 82.0, 84.0, 86.0):
            py = self._map_y(val, y_min, y_max, plot)
            pygame.draw.line(self.screen, (28, 36, 52), (plot.left, py), (plot.right, py), 1)
            lbl = self.text.render("mono_xs", f"{val:.0f}", config.COLORS["text_muted"])
            self.screen.blit(lbl, (rect.x + 8, py - 7))

        if not sim.player.history and not sim.rival.history:
            wait_s = self.text.render("ui_xs", "Menunggu lap pertama selesai...", config.COLORS["text_muted"])
            self.screen.blit(wait_s, (plot.centerx - wait_s.get_width() // 2, plot.centery - 7))
            return

        # Kurva Rival AI
        self._plot_series(
            plot,
            [(rec.lap, rec.lap_time_s) for rec in sim.rival.history],
            y_min,
            y_max,
            config.COLORS["rival_car"],
            width=2,
            total_laps=sim.total_laps,
        )
        # Kurva Pemain
        self._plot_series(
            plot,
            [(rec.lap, rec.lap_time_s) for rec in sim.player.history],
            y_min,
            y_max,
            config.COLORS["player_car"],
            width=3,
            total_laps=sim.total_laps,
        )

    def _draw_wear_chart(self, rect: pygame.Rect, sim: RaceSimulator) -> None:
        pygame.draw.rect(self.screen, (14, 19, 30), rect, border_radius=6)
        pygame.draw.rect(self.screen, config.COLORS["panel_border"], rect, width=1, border_radius=6)

        hdr = self.text.render("ui_xs", "Keausan Ban W(u) (%) — Batas Cliff 100%", config.COLORS["text_secondary"])
        self.screen.blit(hdr, (rect.x + 10, rect.y + 6))

        plot = pygame.Rect(rect.x + 48, rect.y + 34, rect.w - 60, rect.h - 46)
        y_min, y_max = 0.0, 105.0

        for val in (0.0, 50.0, 75.0, 100.0):
            py = self._map_y(val, y_min, y_max, plot)
            line_col = (
                config.COLORS["accent_red"]
                if val == 100.0
                else (config.COLORS["accent_amber"] if val == 75.0 else (28, 36, 52))
            )
            pygame.draw.line(self.screen, line_col, (plot.left, py), (plot.right, py), 1)
            lbl = self.text.render("mono_xs", f"{val:.0f}%", config.COLORS["text_muted"])
            self.screen.blit(lbl, (rect.x + 4, py - 7))

        if not sim.player.history and not sim.rival.history:
            wait_s = self.text.render("ui_xs", "Menunggu lap pertama selesai...", config.COLORS["text_muted"])
            self.screen.blit(wait_s, (plot.centerx - wait_s.get_width() // 2, plot.centery - 7))
            return

        self._plot_series(
            plot,
            [(rec.lap, rec.wear_pct) for rec in sim.rival.history],
            y_min,
            y_max,
            config.COLORS["rival_car"],
            width=2,
            total_laps=sim.total_laps,
        )
        self._plot_series(
            plot,
            [(rec.lap, rec.wear_pct) for rec in sim.player.history],
            y_min,
            y_max,
            config.COLORS["player_car"],
            width=3,
            total_laps=sim.total_laps,
        )

    @staticmethod
    def _map_y(val: float, y_min: float, y_max: float, plot: pygame.Rect) -> int:
        clamped = max(y_min, min(y_max, val))
        ratio = (clamped - y_min) / (y_max - y_min)
        return int(plot.bottom - ratio * plot.h)

    def _plot_series(
        self,
        plot: pygame.Rect,
        series: list[tuple[int, float]],
        y_min: float,
        y_max: float,
        color: tuple[int, int, int],
        *,
        width: int,
        total_laps: int,
    ) -> None:
        if not series:
            return
        pts: list[tuple[int, int]] = []
        denom = max(1, total_laps - 1)
        for lap, val in series:
            px = int(plot.left + ((lap - 1) / denom) * plot.w)
            py = self._map_y(val, y_min, y_max, plot)
            pts.append((px, py))
        if len(pts) >= 2:
            pygame.draw.lines(self.screen, color, False, pts, width)
        for pt in pts:
            pygame.draw.circle(self.screen, color, pt, 3)

    # ------------------------------------------------------------------
    # Overlays: PRE_RACE, PAUSED, POST_RACE, & Status Toast
    # ------------------------------------------------------------------
    def _draw_prerace_overlay(self, sim: RaceSimulator) -> None:
        # Kartu berada di tengah-atas panel lintasan agar pit lane & garis start tetap terlihat
        card = pygame.Rect(0, 0, 560, 244)
        card.center = (self._track_rect.centerx, self._track_rect.centery - 34)

        panel = pygame.Surface(card.size, pygame.SRCALPHA)
        panel.fill((14, 20, 32, 232))
        self.screen.blit(panel, card.topleft)
        pygame.draw.rect(self.screen, config.COLORS["accent_cyan"], card, width=2, border_radius=12)

        y = card.y + 20
        title = self.text.render("ui_title", f"{config.GAME_TITLE.upper()}", config.COLORS["text_primary"])
        self.screen.blit(title, (card.centerx - title.get_width() // 2, y))
        y += 36

        sub = self.text.render(
            "ui_sm",
            f"Simulasi Strategi Pit F1 • {config.CIRCUIT_NAME} ({sim.total_laps} Lap)",
            config.COLORS["accent_cyan"],
        )
        self.screen.blit(sub, (card.centerx - sub.get_width() // 2, y))
        y += 30

        lines = [
            "Target: Finis lebih cepat dari Rival AI (Hard 15 lap) + pakai >= 2 kompon ban.",
            "Pilih kompon start [Q/W/E], mode mesin [1/2/3], & Mode [M] di panel HUD.",
            "Tekan [B] saat balapan untuk BOX THIS LAP (+20.0 s) sebelum Tire Cliff!",
        ]
        for line in lines:
            ls = self.text.render("ui_xs", line, config.COLORS["text_secondary"])
            self.screen.blit(ls, (card.centerx - ls.get_width() // 2, y))
            y += 22

        y += 6
        mode_txt = "Numerik (Modul 6 + Modul 8)" if sim.mode_numerik else "Mode Santai (Pembanding)"
        cfg_line = f"Start: {sim.player.compound}  |  Mesin: {sim.player.engine_mode}  |  {mode_txt}"
        cs = self.text.render("mono_xs", cfg_line, config.COLORS["accent_amber"])
        self.screen.blit(cs, (card.centerx - cs.get_width() // 2, y))

        start_btn = pygame.Rect(card.centerx - 130, card.bottom - 56, 260, 40)
        self.buttons.append(
            UIButton(
                action_id="start_race",
                rect=start_btn,
                label="[Space] MULAI BALAPAN",
                active=True,
                enabled=True,
                accent=config.COLORS["accent_green"],
                font_key="ui_md_b",
            )
        )

    def _draw_paused_overlay(self) -> None:
        self.screen.blit(self._dim_overlay, (0, 0))
        card = pygame.Rect(0, 0, 420, 230)
        card.center = (config.WINDOW_WIDTH // 2, config.WINDOW_HEIGHT // 2)
        pygame.draw.rect(self.screen, config.COLORS["panel"], card, border_radius=12)
        pygame.draw.rect(self.screen, config.COLORS["accent_cyan"], card, width=2, border_radius=12)

        title = self.text.render("ui_title", "BALAPAN DIJEDA", config.COLORS["text_primary"])
        self.screen.blit(title, (card.centerx - title.get_width() // 2, card.y + 24))

        self.buttons.append(
            UIButton(
                action_id="resume_race",
                rect=pygame.Rect(card.x + 40, card.y + 78, card.w - 80, 38),
                label="[Space] Lanjutkan Balapan",
                active=True,
                enabled=True,
                accent=config.COLORS["accent_green"],
                font_key="ui_md_b",
            )
        )
        self.buttons.append(
            UIButton(
                action_id="restart_race",
                rect=pygame.Rect(card.x + 40, card.y + 126, card.w - 80, 36),
                label="[R] Ulangi dari Awal",
                active=False,
                enabled=True,
                accent=config.COLORS["accent_amber"],
                font_key="ui_sm_b",
            )
        )
        self.buttons.append(
            UIButton(
                action_id="quit_game",
                rect=pygame.Rect(card.x + 40, card.y + 172, card.w - 80, 36),
                label="[Esc] Keluar",
                active=False,
                enabled=True,
                accent=config.COLORS["accent_red"],
                font_key="ui_sm_b",
            )
        )

    def _draw_postrace_overlay(self, sim: RaceSimulator) -> None:
        self.screen.blit(self._dim_overlay, (0, 0))
        res = sim.evaluate_result()

        card = pygame.Rect(0, 0, 620, 370)
        card.center = (config.WINDOW_WIDTH // 2, config.WINDOW_HEIGHT // 2)
        border_col = (
            config.COLORS["accent_green"] if res.player_won else config.COLORS["accent_red"]
        )
        pygame.draw.rect(self.screen, config.COLORS["panel"], card, border_radius=12)
        pygame.draw.rect(self.screen, border_col, card, width=3, border_radius=12)

        y = card.y + 22
        headline = "MENANG — STRATEGI PIT SUKSES!" if res.player_won else "BALAPAN SELESAI — GAGAL / KALAH"
        hl = self.text.render("ui_title", headline, border_col)
        self.screen.blit(hl, (card.centerx - hl.get_width() // 2, y))
        y += 40

        rs = self.text.render("ui_sm", res.reason, config.COLORS["text_primary"])
        self.screen.blit(rs, (card.centerx - rs.get_width() // 2, y))
        y += 34

        # Tabel ringkasan perbandingan
        table = pygame.Rect(card.x + 32, y, card.w - 64, 174)
        pygame.draw.rect(self.screen, config.COLORS["panel_alt"], table, border_radius=8)
        pygame.draw.rect(self.screen, config.COLORS["panel_border"], table, width=1, border_radius=8)

        mode_str = "Numerik (Modul 6 + Modul 8)" if sim.mode_numerik else "Mode Santai (Tanpa Penalti)"
        gap_sign = "+" if res.time_gap_s > 0.0 else ""
        comp_str = ", ".join(res.used_compounds) + (
            "  [OK >= 2]" if res.compound_rule_met else "  [MELANGGAR < 2]"
        )
        rows = [
            ("Mode Simulasi", mode_str, config.COLORS["accent_cyan"]),
            ("Total Waktu Pemain", f"{res.player_time_s:.2f} s", config.COLORS["text_primary"]),
            ("Total Waktu Rival AI", f"{res.rival_time_s:.2f} s", config.COLORS["text_primary"]),
            (
                "Selisih (Pemain - Rival)",
                f"{gap_sign}{res.time_gap_s:.2f} s",
                config.COLORS["accent_green"] if res.time_gap_s < 0.0 else config.COLORS["accent_red"],
            ),
            (
                "Kompon Terpakai",
                comp_str,
                config.COLORS["accent_green"] if res.compound_rule_met else config.COLORS["accent_red"],
            ),
            (
                "Pecah Ban (Puncture)",
                f"Pemain: {res.player_punctures}x   |   Rival AI: {res.rival_punctures}x",
                config.COLORS["accent_amber"] if res.player_punctures > 0 else config.COLORS["text_secondary"],
            ),
        ]
        ry = table.y + 12
        for lbl, val, col in rows:
            self.screen.blit(
                self.text.render("ui_sm", lbl, config.COLORS["text_secondary"]), (table.x + 16, ry)
            )
            vs = self.text.render("mono_sm_b", val, col)
            self.screen.blit(vs, (table.right - vs.get_width() - 16, ry))
            ry += 26

        # Tombol aksi bawah
        by = card.bottom - 58
        self.buttons.append(
            UIButton(
                action_id="restart_race",
                rect=pygame.Rect(card.x + 32, by, 180, 40),
                label="[R] Balapan Lagi",
                active=True,
                enabled=True,
                accent=config.COLORS["accent_green"],
                font_key="ui_sm_b",
            )
        )
        self.buttons.append(
            UIButton(
                action_id="switch_mode_restart",
                rect=pygame.Rect(card.x + 224, by, 232, 40),
                label="[M] Ganti Mode & Ulangi",
                active=False,
                enabled=True,
                accent=config.COLORS["accent_cyan"],
                font_key="ui_sm_b",
            )
        )
        self.buttons.append(
            UIButton(
                action_id="quit_game",
                rect=pygame.Rect(card.x + 468, by, 120, 40),
                label="[Esc] Keluar",
                active=False,
                enabled=True,
                accent=config.COLORS["accent_red"],
                font_key="ui_sm_b",
            )
        )

    def _draw_status_toast(self, message: str) -> None:
        surf = self.text.render("ui_sm_b", message, config.COLORS["text_primary"])
        rect = pygame.Rect(0, 0, surf.get_width() + 28, 32)
        rect.midbottom = (self._track_rect.centerx, self._track_rect.bottom - 14)
        pygame.draw.rect(self.screen, (18, 28, 44), rect, border_radius=6)
        pygame.draw.rect(self.screen, config.COLORS["accent_amber"], rect, width=2, border_radius=6)
        self.screen.blit(surf, (rect.x + 14, rect.y + 6))

    # ------------------------------------------------------------------
    # Utilitas Gambar Panel & Tombol
    # ------------------------------------------------------------------
    def _draw_panel_box(self, rect: pygame.Rect, title: str) -> None:
        pygame.draw.rect(self.screen, config.COLORS["panel"], rect, border_radius=8)
        pygame.draw.rect(self.screen, config.COLORS["panel_border"], rect, width=2, border_radius=8)
        hdr = self.text.render("ui_sm_b", title, config.COLORS["text_secondary"])
        self.screen.blit(hdr, (rect.x + 14, rect.y + 10))
        pygame.draw.line(
            self.screen,
            config.COLORS["panel_border"],
            (rect.x + 12, rect.y + 32),
            (rect.right - 12, rect.y + 32),
            1,
        )

    def _draw_button(self, btn: UIButton, *, hovered: bool) -> None:
        if not btn.enabled:
            bg = (24, 30, 42)
            border = (48, 58, 76)
            txt_col = config.COLORS["text_muted"]
        elif btn.active:
            bg = config.COLORS["button_active"]
            border = btn.accent
            txt_col = config.COLORS["text_primary"]
        elif hovered:
            bg = config.COLORS["button_hover"]
            border = btn.accent
            txt_col = config.COLORS["text_primary"]
        else:
            bg = config.COLORS["button_bg"]
            border = config.COLORS["panel_border"]
            txt_col = config.COLORS["text_primary"]

        pygame.draw.rect(self.screen, bg, btn.rect, border_radius=6)
        pygame.draw.rect(self.screen, border, btn.rect, width=2, border_radius=6)
        lbl = self.text.render(btn.font_key, btn.label, txt_col)
        self.screen.blit(
            lbl,
            (
                btn.rect.centerx - lbl.get_width() // 2,
                btn.rect.centery - lbl.get_height() // 2,
            ),
        )
