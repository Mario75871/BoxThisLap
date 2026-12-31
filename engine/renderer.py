"""Renderer 2D top-down Sirkuit Nusantara, HUD pit wall Carbon, grafik telemetri, & efek ringan.

/* Hallmark · macrostructure: Motorsport Workbench · genre: technical-broadcast
 * theme: Carbon Pit-Wall · accent: Racing Red (#E63946) + semantic F1 compounds
 * locked-tokens: config.COLORS & config.SPACING (zero inline raw RGB tuples)
 * pre-emit critique target: P5 H5 E5 S5 R5 V5
 */

Dirancang ringan untuk Intel Core i3-4030U (target stabil 60 FPS pada 1280 x 720):
- Seluruh lapisan statis Sirkuit Nusantara (rumput, kontur, gravel trap, garasi pit,
  racing line, kerb, marka sektor/tikungan) di-pre-render 1x ke satu Surface.convert().
- Seluruh teks menggunakan TextCache agar font.render() hanya dipanggil saat teks berubah.
- Efek dinamis (partikel tire cliff / percikan pecah ban) memakai ring-buffer berkapasitas kecil.
- Hanya memakai API standar legacy pygame 2.6.1 (tanpa FRect / get_frect).
"""

from __future__ import annotations

from dataclasses import dataclass
import math

import pygame

import config
from config import GameState
from engine.simulator import CarState, LapRecord, LiveTelemetry, RaceSimulator
from engine.track import CircuitTrack
from solvers.numerik import clamp_laju, penalti_lagrange


class TextCache:
    """Cache surface teks untuk mencegah panggilan font.render() berulang per frame."""

    def __init__(self, max_entries: int = 640) -> None:
        self._max_entries = max_entries
        ui_family = "segoeui,dejavusans,arial"
        mono_family = "consolas,dejavusansmono,couriernew"
        self._fonts: dict[str, pygame.font.Font] = {
            "ui_micro": pygame.font.SysFont(ui_family, 11),
            "ui_xxs": pygame.font.SysFont(ui_family, 12, bold=True),
            "ui_xs": pygame.font.SysFont(ui_family, 13),
            "ui_xs_b": pygame.font.SysFont(ui_family, 13, bold=True),
            "ui_sm": pygame.font.SysFont(ui_family, config.FONT_SIZES["small"]),
            "ui_sm_b": pygame.font.SysFont(ui_family, config.FONT_SIZES["small"], bold=True),
            "ui_md": pygame.font.SysFont(ui_family, config.FONT_SIZES["body"]),
            "ui_md_b": pygame.font.SysFont(ui_family, config.FONT_SIZES["body"], bold=True),
            "ui_sub": pygame.font.SysFont(ui_family, config.FONT_SIZES["subtitle"], bold=True),
            "ui_title": pygame.font.SysFont(ui_family, config.FONT_SIZES["title"], bold=True),
            "ui_hero": pygame.font.SysFont(ui_family, config.FONT_SIZES["hero"] + 6, bold=True),
            "mono_xxs": pygame.font.SysFont(mono_family, 12, bold=True),
            "mono_xs": pygame.font.SysFont(mono_family, 13),
            "mono_xs_b": pygame.font.SysFont(mono_family, 13, bold=True),
            "mono_sm": pygame.font.SysFont(mono_family, config.FONT_SIZES["small"]),
            "mono_sm_b": pygame.font.SysFont(mono_family, config.FONT_SIZES["small"], bold=True),
            "mono_md": pygame.font.SysFont(mono_family, config.FONT_SIZES["body"], bold=True),
            "mono_lg": pygame.font.SysFont(mono_family, 21, bold=True),
            "mono_xl": pygame.font.SysFont(mono_family, 26, bold=True),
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
    accent: tuple[int, int, int] = config.COLORS["accent_racing"]
    font_key: str = "ui_sm_b"
    dot_color: tuple[int, int, int] | None = None
    solid_when_active: bool = False
    sublabel: str = ""


@dataclass
class _TrackParticle:
    """Partikel visual ringan untuk efek tire cliff / percikan pecah ban."""

    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    radius: float
    color: tuple[int, int, int]


class GameRenderer:
    """Renderer Hallmark Carbon Pit-Wall untuk Box This Lap (1280 x 720)."""

    MAX_PARTICLES = 28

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

        # State animasi visual ringan (independen dari perhitungan numerik)
        self._fx_time: float = 0.0
        self._particle_emit_accum: float = 0.0
        self._particles: list[_TrackParticle] = []
        self._prev_punctures: int = 0
        self._puncture_flash: float = 0.0

        self._track_surface = self._prerender_track_surface()
        self._track_overpass = self._prerender_track_overpass()
        self._menu_scrim = self._prerender_menu_scrim()
        self._dim_overlay = pygame.Surface(config.WINDOW_SIZE, pygame.SRCALPHA)
        self._dim_overlay.fill((*config.COLORS["overlay_bg"], 188))

        self._timing_tower_bg = pygame.Surface((188, 72), pygame.SRCALPHA)
        self._timing_tower_bg.fill((*config.COLORS["panel"], 226))

        self._prerace_card_bg = pygame.Surface((528, 214), pygame.SRCALPHA)
        self._prerace_card_bg.fill((*config.COLORS["panel"], 238))

        # Surface kecil reuse untuk arsir area grafik keausan
        self._chart_fill_surf = pygame.Surface(self._chart_rect.size, pygame.SRCALPHA)

        # Precompute 49 titik kurva polinomial Lagrange Modul 8 (r in [2, 14]) sekali saat start
        r_lo, r_hi = config.RATE_CLAMP_BOUNDS
        self._lagrange_curve: list[tuple[float, float]] = [
            (r_lo + (i / 48.0) * (r_hi - r_lo), penalti_lagrange(r_lo + (i / 48.0) * (r_hi - r_lo)))
            for i in range(49)
        ]

    # ------------------------------------------------------------------
    # Pembaruan Efek Visual Ringan (Dipanggil 1x per frame dari GameApp)
    # ------------------------------------------------------------------
    def reset_fx(self) -> None:
        """Mengatur ulang efek visual saat balapan direset."""
        self._particles.clear()
        self._particle_emit_accum = 0.0
        self._prev_punctures = 0
        self._puncture_flash = 0.0

    def update_fx(self, dt: float, sim: RaceSimulator, state: GameState) -> None:
        """Memperbarui partikel tire cliff dan kilatan pecah ban (tanpa beban CPU)."""
        self._fx_time += dt
        if self._puncture_flash > 0.0:
            self._puncture_flash = max(0.0, self._puncture_flash - dt * 1.4)

        # Perbarui partikel aktif
        alive: list[_TrackParticle] = []
        for p in self._particles:
            p.life -= dt
            if p.life > 0.0:
                p.x += p.vx * dt
                p.y += p.vy * dt
                alive.append(p)
        self._particles = alive

        if state != GameState.RACING:
            return

        tel = sim.get_live_telemetry(sim.player)
        p_pos, p_head = self._resolve_car_pose(sim, sim.player, lane_offset=-6.5)

        # Kilatan percikan jika baru saja terjadi pecah ban
        if sim.player.punctures > self._prev_punctures:
            self._prev_punctures = sim.player.punctures
            self._puncture_flash = 1.0
            for k in range(10):
                ang = p_head + math.pi + (k - 4.5) * 0.28
                spd = 26.0 + (k % 3) * 14.0
                self._spawn_particle(
                    p_pos.x,
                    p_pos.y,
                    math.cos(ang) * spd,
                    math.sin(ang) * spd,
                    0.55,
                    2.4,
                    config.COLORS["accent_orange"] if k % 2 == 0 else config.COLORS["accent_amber"],
                )

        # Asap/karet halus saat tire cliff (>= 75%) dan mobil sedang di trek
        if tel.tire_cliff_warning and not tel.in_pit and not sim.player.finished:
            self._particle_emit_accum += dt
            if self._particle_emit_accum >= 0.09:
                self._particle_emit_accum = 0.0
                back_x = p_pos.x - math.cos(p_head) * 12.0
                back_y = p_pos.y - math.sin(p_head) * 12.0
                side = 4.5 if (int(self._fx_time * 12) % 2 == 0) else -4.5
                nx = -math.sin(p_head) * side
                ny = math.cos(p_head) * side
                self._spawn_particle(
                    back_x + nx,
                    back_y + ny,
                    -math.cos(p_head) * 12.0,
                    -math.sin(p_head) * 12.0,
                    0.48,
                    2.6,
                    config.COLORS["smoke_particle"],
                )

    def _spawn_particle(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        life: float,
        radius: float,
        color: tuple[int, int, int],
    ) -> None:
        if len(self._particles) >= self.MAX_PARTICLES:
            self._particles.pop(0)
        self._particles.append(_TrackParticle(x, y, vx, vy, life, life, radius, color))

    # ------------------------------------------------------------------
    # Pre-render Sirkuit Nusantara 2.5D Sunlit Diorama (1x saat start)
    # ------------------------------------------------------------------
    def _prerender_track_surface(self) -> pygame.Surface:
        """Menggambar lingkungan Sirkuit Nusantara bergaya diorama siang hari 2.5D."""
        c = config.COLORS
        w, h = self._track_rect.size
        surf = pygame.Surface((w, h)).convert()
        surf.fill(c["track_grass"])

        # 1. Pola rumput bergaris siang hari + tekstur bintik organik deterministik
        stripe_w = 26
        for sx in range(0, w, stripe_w * 2):
            pygame.draw.rect(surf, c["track_grass_stripe"], (sx, 0, stripe_w, h))
        for gy in range(8, h, 14):
            offset = (gy // 14) % 3 * 7
            for gx in range(8 + offset, w, 23):
                surf.fill(c["track_grass_speckle"], (gx, gy, 2, 2))

        # Kontur topografi infield tipis
        for rx, ry, rw, rh in (
            (178, 152, 464, 156),
            (236, 178, 348, 102),
        ):
            pygame.draw.ellipse(surf, c["track_contour"], (rx, ry, rw, rh), width=1)

        # Surface bayangan terpadu (arah matahari kiri-atas -> bayangan jatuh kanan-bawah)
        shadow_layer = pygame.Surface((w, h), pygame.SRCALPHA)
        sh_col = (*c["diorama_shadow"], 108)

        pts = [(p.x, p.y) for p in self.track.points]
        pit_pts = [(p.x, p.y) for p in self.track.pit_points]
        n = len(self.track.points)

        # 2. Gravel traps hangat di luar tikungan pengereman berat
        for start_f, end_f, side, depth in self.track.GRAVEL_ZONES:
            poly = self.track.build_gravel_polygon(start_f, end_f, side, depth)
            if len(poly) >= 3:
                pygame.draw.polygon(surf, c["track_gravel"], poly)
                pygame.draw.polygon(surf, c["track_gravel_edge"], poly, width=1)
                for idx in range(0, len(poly) // 2, 2):
                    ax, ay = poly[idx]
                    bx, by = poly[len(poly) - 1 - idx]
                    surf.fill(c["track_gravel_edge"], (int((ax + bx) * 0.5), int((ay + by) * 0.5), 2, 2))

        # 3. Strip runoff terakota hangat (khas diorama C4D) & bahu lintasan
        self._draw_closed_ribbon(surf, pts, c["track_runoff"], self.track.track_width + 20)
        self._draw_closed_ribbon(surf, pts, c["track_border"], self.track.track_width + 10)

        # 4. Dinding ban (tire barriers) sepanjang tepi luar tikungan & apex dalam
        for start_f, end_f, side in self.track.TIRE_WALL_SEGMENTS:
            i0 = int(start_f * n)
            i1 = int(end_f * n)
            wall_off = self.track.track_width * 0.5 + 11.5
            for idx in range(i0, i1 + 1, 2):
                p = self.track.points[idx % n]
                nrm = self.track.normals[idx % n]
                tp = p + nrm * (side * wall_off)
                pygame.draw.circle(shadow_layer, sh_col, (int(tp.x + 3), int(tp.y + 4)), 4)
                pygame.draw.circle(surf, c["tire_wall_base"], (int(tp.x), int(tp.y)), 4)
                pygame.draw.circle(surf, c["tire_wall_rim"], (int(tp.x - 1), int(tp.y - 1)), 1)

        # 5. Kerb merah-putih FIA di tikungan
        for start_f, end_f in self.track.KERB_SEGMENTS:
            i0 = int(start_f * n)
            i1 = int(end_f * n)
            for idx in range(i0, i1, 2):
                p_a = self.track.points[idx % n]
                p_b = self.track.points[(idx + 2) % n]
                n_a = self.track.normals[idx % n]
                n_b = self.track.normals[(idx + 2) % n]
                kerb_col = c["kerb_red"] if ((idx - i0) // 2) % 2 == 0 else c["kerb_white"]
                offset = self.track.track_width * 0.5 + 3.0
                for side in (-1.0, 1.0):
                    a = p_a + n_a * (offset * side)
                    b = p_b + n_b * (offset * side)
                    pygame.draw.line(surf, kerb_col, (a.x, a.y), (b.x, b.y), 4)

        # 6. Jalur Pit Lane & Garasi Pit beratap putih
        pygame.draw.lines(surf, c["track_border"], False, pit_pts, 20)
        pygame.draw.lines(surf, c["track_pit_lane"], False, pit_pts, 14)

        garage_rect = pygame.Rect(298, 266, 264, 28)
        pygame.draw.rect(shadow_layer, sh_col, garage_rect.move(7, 9), border_radius=3)

        # Tembok pit wall pemisah pit lane dan lurus utama
        pygame.draw.line(shadow_layer, sh_col, (298, 342), (564, 342), 4)
        pygame.draw.line(surf, c["track_pit_wall"], (296, 339), (562, 339), 4)
        pygame.draw.line(surf, c["accent_racing"], (404, 339), (456, 339), 2)

        # Kotak Pit Box
        pb = self.track.pit_box_pos
        pit_box = pygame.Rect(int(pb.x - 28), int(pb.y - 9), 56, 18)
        pygame.draw.rect(surf, c["pit_box_fill"], pit_box, border_radius=2)
        pygame.draw.rect(surf, c["accent_amber"], pit_box, width=1, border_radius=2)
        pygame.draw.line(
            surf, c["accent_amber"], (pit_box.right - 6, pit_box.top - 2), (pit_box.right - 6, pit_box.bottom + 2), 2
        )

        # 7. Aspal utama berdimensi (base + glossy center sheen + rubbered groove + white edge lines)
        self._draw_closed_ribbon(surf, pts, c["track_asphalt"], self.track.track_width)
        pygame.draw.lines(surf, c["track_asphalt_sheen"], True, pts, 18)
        pygame.draw.lines(surf, c["track_racing_line"], True, pts, 8)

        edge_off = self.track.track_width * 0.5 - 2.0
        inner_edge = [(self.track.points[i] - self.track.normals[i] * edge_off) for i in range(n)]
        outer_edge = [(self.track.points[i] + self.track.normals[i] * edge_off) for i in range(n)]
        pygame.draw.lines(surf, c["track_white_line"], True, [(p.x, p.y) for p in inner_edge], 1)
        pygame.draw.lines(surf, c["track_white_line"], True, [(p.x, p.y) for p in outer_edge], 1)

        # Bayangan jembatan ban di atas aspal back straight
        b_pos, b_head = self.track.sample_position_and_heading(self.track.BRIDGE_PROGRESS, world_space=False)
        b_tan = pygame.Vector2(math.cos(b_head), math.sin(b_head))
        b_nrm = pygame.Vector2(-b_tan.y, b_tan.x)
        half_span = self.track.track_width * 0.5 + 8.0
        sh_shift = pygame.Vector2(9.0, 11.0)
        bridge_sh = [
            b_pos + sh_shift - b_nrm * half_span - b_tan * 11.0,
            b_pos + sh_shift + b_nrm * half_span - b_tan * 11.0,
            b_pos + sh_shift + b_nrm * half_span + b_tan * 11.0,
            b_pos + sh_shift - b_nrm * half_span + b_tan * 11.0,
        ]
        pygame.draw.polygon(shadow_layer, (*c["shadow"], 125), [(v.x, v.y) for v in bridge_sh])

        # 8. Kotak Starting Grid (6 slot bergantian)
        for slot in range(1, 7):
            gx = int(self.track.start_pos.x - 22 - slot * 22)
            gy = int(self.track.start_pos.y + (-7 if slot % 2 == 1 else 7))
            pygame.draw.line(surf, c["track_grid_box"], (gx, gy - 4), (gx, gy + 4), 1)
            pygame.draw.line(surf, c["track_grid_box"], (gx, gy - 4), (gx - 9, gy - 4), 1)
            pygame.draw.line(surf, c["track_grid_box"], (gx, gy + 4), (gx - 9, gy + 4), 1)

        # 9. Marka batas Sektor 2 / 3
        sector_cols = (c["track_sector_1"], c["track_sector_2"], c["track_sector_3"])
        for idx_s, frac in enumerate(self.track.SECTOR_SPLITS):
            if idx_s == 0:
                continue
            s_idx = int(frac * n) % n
            sp_s = self.track.points[s_idx]
            sn_s = self.track.normals[s_idx]
            p_a = sp_s - sn_s * (self.track.track_width * 0.5 + 1.0)
            p_b = sp_s + sn_s * (self.track.track_width * 0.5 + 6.0)
            pygame.draw.line(surf, sector_cols[idx_s], (p_a.x, p_a.y), (p_b.x, p_b.y), 2)

        # 10. Garis Start / Finish kotak-kotak + panah arah
        sp = self.track.start_pos
        sn = self.track.start_normal
        st = self.track.start_tangent
        half_w = self.track.track_width * 0.5 - 2.0
        squares = 8
        for row in range(2):
            for col in range(squares):
                f0 = -half_w + (col / squares) * (2.0 * half_w)
                f1 = -half_w + ((col + 1) / squares) * (2.0 * half_w)
                t0 = (row - 1) * 3.5
                t1 = row * 3.5
                poly = [
                    sp + sn * f0 + st * t0,
                    sp + sn * f1 + st * t0,
                    sp + sn * f1 + st * t1,
                    sp + sn * f0 + st * t1,
                ]
                sq_col = c["kerb_white"] if (row + col) % 2 == 0 else c["car_cockpit"]
                pygame.draw.polygon(surf, sq_col, [(v.x, v.y) for v in poly])

        arrow_base = sp + st * 18
        arrow_tip = sp + st * 38
        pygame.draw.line(
            surf, c["accent_racing"], (arrow_base.x, arrow_base.y), (arrow_tip.x, arrow_tip.y), 2
        )
        left_wing = arrow_tip - st * 7 + sn * 4
        right_wing = arrow_tip - st * 7 - sn * 4
        pygame.draw.polygon(
            surf,
            c["accent_racing"],
            [(arrow_tip.x, arrow_tip.y), (left_wing.x, left_wing.y), (right_wing.x, right_wing.y)],
        )

        # 11. Kumpulkan bayangan properti 2.5D lalu blit 1x di bawah objek
        for gx, gy, gw, gh, _ in self.track.GRANDSTANDS:
            pygame.draw.rect(shadow_layer, sh_col, (gx + 7, gy + 8, gw, gh), border_radius=4)
        for bx, by, br in self.track.BOULDERS:
            pygame.draw.circle(shadow_layer, sh_col, (int(bx + 4), int(by + 5)), int(br))
        for tx, ty, tr in self.track.PINE_TREES:
            pygame.draw.ellipse(
                shadow_layer,
                sh_col,
                (int(tx - tr * 0.4 + 6), int(ty - tr * 0.5 + 8), int(tr * 1.9), int(tr * 1.5)),
            )
        for bbx, bby, _, _ in self.track.BILLBOARDS:
            pygame.draw.rect(shadow_layer, sh_col, (bbx + 5, bby + 8, 36, 14), border_radius=2)

        surf.blit(shadow_layer, (0, 0))

        # 12. Bangunan Garasi Pit & Menara Race Control (atap putih sunlit)
        pygame.draw.rect(surf, c["track_garage"], garage_rect, border_radius=3)
        pygame.draw.rect(surf, c["track_garage_roof"], (300, 268, 260, 12), border_radius=2)
        pygame.draw.rect(surf, c["panel_border"], garage_rect, width=1, border_radius=3)
        for bay in range(1, 6):
            bx = garage_rect.x + bay * 44
            pygame.draw.line(surf, c["panel_border"], (bx, garage_rect.y + 12), (bx, garage_rect.bottom), 1)
        tower = pygame.Rect(416, 256, 28, 12)
        pygame.draw.rect(surf, c["track_garage_roof"], tower, border_radius=2)
        pygame.draw.rect(surf, c["accent_racing"], (416, 256, 28, 3))

        # 13. Tribun Penonton 2.5D (bangku + titik penonton + atap kanopi putih)
        crowd_cols = (c["accent_racing"], c["accent_amber"], c["accent_cyan"], c["kerb_white"])
        for gx, gy, gw, gh, orient in self.track.GRANDSTANDS:
            pygame.draw.rect(surf, c["grandstand_tier"], (gx, gy, gw, gh), border_radius=3)
            if orient == "horizontal_north":
                # Baris penonton di sisi utara (menghadap lintasan)
                for row_i in range(2):
                    for col_i in range(gx + 6, gx + gw - 6, 6):
                        cc = crowd_cols[(col_i + row_i) % len(crowd_cols)]
                        surf.fill(cc, (col_i, gy + 3 + row_i * 4, 3, 2))
                # Kanopi atap putih di sisi selatan dengan garis rangka
                roof = pygame.Rect(gx - 2, gy + gh // 2 - 1, gw + 4, gh // 2 + 2)
                pygame.draw.rect(surf, c["grandstand_roof"], roof, border_radius=3)
                for rib in range(gx + 14, gx + gw, 18):
                    pygame.draw.line(surf, c["track_border"], (rib, roof.top + 1), (rib, roof.bottom - 1), 1)
            else:
                # Tribun vertikal di luar T1–T2 (penonton di sisi barat, atap putih di timur)
                for col_i in range(2):
                    for row_i in range(gy + 6, gy + gh - 6, 6):
                        cc = crowd_cols[(row_i + col_i) % len(crowd_cols)]
                        surf.fill(cc, (gx + 3 + col_i * 4, row_i, 2, 3))
                roof = pygame.Rect(gx + gw // 2 - 1, gy - 2, gw // 2 + 2, gh + 4)
                pygame.draw.rect(surf, c["grandstand_roof"], roof, border_radius=3)
                for rib in range(gy + 14, gy + gh, 18):
                    pygame.draw.line(surf, c["track_border"], (roof.left + 1, rib), (roof.right - 1, rib), 1)

        # 14. Batu taman & Pohon Pinus 2.5D berlapis
        for bx, by, br in self.track.BOULDERS:
            pygame.draw.circle(surf, c["boulder_base"], (int(bx), int(by)), int(br))
            pygame.draw.circle(surf, c["boulder_light"], (int(bx - 2), int(by - 2)), max(2, int(br * 0.55)))

        for tx, ty, tr in self.track.PINE_TREES:
            pygame.draw.circle(surf, c["pine_dark"], (int(tx), int(ty)), int(tr))
            pygame.draw.circle(
                surf, c["pine_mid"], (int(tx - tr * 0.14), int(ty - tr * 0.14)), max(3, int(tr * 0.72))
            )
            pygame.draw.circle(
                surf, c["pine_light"], (int(tx - tr * 0.28), int(ty - tr * 0.28)), max(2, int(tr * 0.40))
            )

        # 15. Papan Sponsor Miniatur (M6 / M8 / F1)
        for bbx, bby, bblbl, acc_key in self.track.BILLBOARDS:
            board = pygame.Rect(bbx, bby, 36, 16)
            pygame.draw.rect(surf, c["panel"], board, border_radius=2)
            pygame.draw.rect(surf, c[acc_key], (bbx, bby, 36, 3), border_radius=1)
            pygame.draw.rect(surf, c["grandstand_roof"], board, width=1, border_radius=2)
            ts = self.text.render("mono_xxs", bblbl, c["text_primary"])
            surf.blit(ts, (board.centerx - ts.get_width() // 2, board.centery - ts.get_height() // 2 + 1))

        # 16. Semburat cahaya matahari hangat halus dari pojok kiri-atas
        sun = pygame.Surface((w, h), pygame.SRCALPHA)
        for r_idx, rad in enumerate((340, 220, 120)):
            pygame.draw.circle(sun, (*c["sun_wash"], 10 + r_idx * 6), (40, 20), rad)
        surf.blit(sun, (0, 0))

        # 17. Label tikungan T1–T9 & Sektor (dengan drop shadow agar tajam di atas rumput cerah)
        for label, frac, n_off in self.track.TURN_MARKERS:
            t_idx = int(frac * n) % n
            tp = self.track.points[t_idx] + self.track.normals[t_idx] * n_off
            ts_sh = self.text.render("mono_xxs", label, c["shadow"])
            ts = self.text.render("mono_xxs", label, c["text_primary"])
            tx = max(8, min(w - ts.get_width() - 8, int(tp.x - ts.get_width() // 2)))
            ty = max(54, min(h - ts.get_height() - 8, int(tp.y - ts.get_height() // 2)))
            surf.blit(ts_sh, (tx + 1, ty + 1))
            surf.blit(ts, (tx, ty))

        for idx_s, frac in enumerate(self.track.SECTOR_SPLITS):
            if idx_s == 0:
                continue
            s_idx = int(frac * n) % n
            sp_s = self.track.points[s_idx]
            sn_s = self.track.normals[s_idx]
            tp = sp_s + sn_s * (self.track.track_width * 0.5 + 18.0)
            slbl = self.text.render("mono_xxs", f"S{idx_s + 1}", sector_cols[idx_s])
            pill = pygame.Rect(
                int(tp.x - slbl.get_width() // 2) - 4,
                int(tp.y - slbl.get_height() // 2) - 2,
                slbl.get_width() + 8,
                slbl.get_height() + 4,
            )
            pygame.draw.rect(surf, c["panel"], pill, border_radius=3)
            surf.blit(slbl, (pill.x + 4, pill.y + 2))

        # 18. Header Sirkuit & Label Pit/Start dalam pill karbon kontras tinggi (>= 7:1)
        hdr_pill = pygame.Surface((238, 44), pygame.SRCALPHA)
        hdr_pill.fill((*c["panel"], 224))
        surf.blit(hdr_pill, (12, 10))
        pygame.draw.rect(surf, c["panel_border"], (12, 10, 238, 44), width=1, border_radius=5)
        pygame.draw.rect(surf, c["accent_racing"], (18, 17, 4, 28), border_radius=1)
        lbl_circuit = self.text.render("ui_sub", config.CIRCUIT_NAME.upper(), c["text_primary"])
        surf.blit(lbl_circuit, (30, 13))
        lbl_sub = self.text.render(
            "mono_xxs",
            f"15 LAP · 9 TIKUNGAN · PIT +{config.PIT_STOP_TIME:.0f}s",
            c["text_secondary"],
        )
        surf.blit(lbl_sub, (30, 36))

        for txt, col, cx, cy in (
            ("PIT GARAGE / BOX", c["accent_amber"], int(pb.x), 243),
            ("START / FINISH", c["text_primary"], int(sp.x), int(sp.y + 34)),
        ):
            ls = self.text.render("mono_xxs", txt, col)
            p_rect = pygame.Rect(cx - ls.get_width() // 2 - 6, cy - 2, ls.get_width() + 12, ls.get_height() + 4)
            p_bg = pygame.Surface(p_rect.size, pygame.SRCALPHA)
            p_bg.fill((*c["panel"], 214))
            surf.blit(p_bg, p_rect.topleft)
            surf.blit(ls, (p_rect.x + 6, p_rect.y + 2))

        # Bingkai hairline 1 px
        pygame.draw.rect(surf, c["panel_border"], (0, 0, w, h), width=1, border_radius=6)
        return surf

    def _prerender_track_overpass(self) -> pygame.Surface:
        """Merender jembatan ban (tire arch) 2.5D di layer atas mobil (1x saat start)."""
        c = config.COLORS
        w, h = self._track_rect.size
        surf = pygame.Surface((w, h), pygame.SRCALPHA)

        b_pos, b_head = self.track.sample_position_and_heading(
            self.track.BRIDGE_PROGRESS, world_space=False
        )
        b_tan = pygame.Vector2(math.cos(b_head), math.sin(b_head))
        b_nrm = pygame.Vector2(-b_tan.y, b_tan.x)
        half_span = self.track.track_width * 0.5 + 10.0

        # Dua pilar tumpuan ban di tepi lintasan
        for side in (-1.0, 1.0):
            base = b_pos + b_nrm * (side * (half_span + 1.0))
            pygame.draw.circle(surf, c["tire_arch_body"], (int(base.x), int(base.y)), 9)

        # Badan lengkungan ban raksasa (melintang di atas aspal)
        arch_poly = [
            b_pos - b_nrm * half_span - b_tan * 10.0,
            b_pos + b_nrm * half_span - b_tan * 10.0,
            b_pos + b_nrm * half_span + b_tan * 10.0,
            b_pos - b_nrm * half_span + b_tan * 10.0,
        ]
        pygame.draw.polygon(surf, c["tire_arch_body"], [(v.x, v.y) for v in arch_poly])

        # Sisi terang matahari (kiri-atas jembatan) untuk efek lengkung 3D
        hi_poly = [
            b_pos - b_nrm * (half_span - 2.0) - b_tan * 9.0,
            b_pos + b_nrm * (half_span - 2.0) - b_tan * 9.0,
            b_pos + b_nrm * (half_span - 2.0) - b_tan * 2.0,
            b_pos - b_nrm * (half_span - 2.0) - b_tan * 2.0,
        ]
        pygame.draw.polygon(surf, c["tire_arch_highlight"], [(v.x, v.y) for v in hi_poly])

        # Garis tapak ban halus melintang & strip kuning balap di puncak lengkungan
        for k in (-0.65, -0.32, 0.32, 0.65):
            pa = b_pos + b_nrm * (half_span * k) - b_tan * 9.0
            pb = b_pos + b_nrm * (half_span * k) + b_tan * 9.0
            pygame.draw.line(surf, c["car_wheel"], (pa.x, pa.y), (pb.x, pb.y), 2)

        stripe_a = b_pos - b_nrm * (half_span - 5.0)
        stripe_b = b_pos + b_nrm * (half_span - 5.0)
        pygame.draw.line(surf, c["tire_arch_stripe"], (stripe_a.x, stripe_a.y), (stripe_b.x, stripe_b.y), 3)
        return surf

    def _prerender_menu_scrim(self) -> pygame.Surface:
        """Lapisan scrim karbon bertahap untuk Main Menu (pre-rendered 1x)."""
        bg = config.COLORS["bg"]
        w, h = config.WINDOW_SIZE
        scrim = pygame.Surface((w, h), pygame.SRCALPHA)
        scrim.fill((*bg, 96))
        # Zona editorial kiri padat lalu memudar halus ke kanan (siluet sirkuit)
        pygame.draw.rect(scrim, (*bg, 248), (0, 0, 440, h))
        fade_steps = 44
        step_w = 6
        for i in range(fade_steps):
            alpha = int(248 - (i / fade_steps) * 152)
            pygame.draw.rect(scrim, (*bg, alpha), (440 + i * step_w, 0, step_w, h))
        return scrim

    @staticmethod
    def _draw_closed_ribbon(
        surf: pygame.Surface,
        pts: list[tuple[float, float]],
        color: tuple[int, int, int],
        width: int,
    ) -> None:
        """Menggambar pita lintasan tertutup dengan sambungan bulat mulus."""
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
        post_race_tab: int = 0,
        selected_lap_idx: int = 0,
        show_lagrange_chart: bool = True,
    ) -> None:
        """Merender seluruh layar 1280 x 720 secara berlapis."""
        self.buttons = []
        self.screen.fill(config.COLORS["bg"])

        if state == GameState.MAIN_MENU:
            self._draw_main_menu()
            for btn in self.buttons:
                self._draw_button(btn, hovered=btn.enabled and btn.rect.collidepoint(mouse_pos))
            return

        if state == GameState.ABOUT:
            self._draw_about_screen()
            for btn in self.buttons:
                self._draw_button(btn, hovered=btn.enabled and btn.rect.collidepoint(mouse_pos))
            return

        telemetry = sim.get_live_telemetry(sim.player)

        # 1. Lapisan lintasan + partikel + mobil F1 + overpass jembatan ban + timing tower & banner misi
        self.screen.blit(self._track_surface, self._track_rect.topleft)
        self._draw_particles()
        self._draw_cars_on_track(sim, telemetry)
        self.screen.blit(self._track_overpass, self._track_rect.topleft)
        if state != GameState.PRE_RACE:
            self._draw_live_timing_tower(sim)
        if state == GameState.RACING:
            self._draw_mission_banner(sim, telemetry)

        # 2. Panel bawah: Grafik Telemetri & Kurva Lagrange Real-Time (tanpa card-in-card)
        self._draw_telemetry_charts(sim, telemetry, show_lagrange_chart=show_lagrange_chart)

        # 3. Bilah atas siaran F1
        self._draw_top_bar(sim, state, fast_mode=fast_mode, fps=fps)

        # 4. Panel kanan: Telemetri Pit Wall, Kontrol Strategi, Riwayat Lap
        self._draw_telemetry_panel(sim, telemetry)
        self._draw_controls_panel(sim, state, telemetry)
        self._draw_history_panel(sim)

        # 5. Toast singkat (di atas trek saat racing / pre-race)
        if status_toast and state in (GameState.PRE_RACE, GameState.RACING):
            self._draw_status_toast(status_toast)

        # 6. Render tombol HUD dasar
        is_modal = state in (GameState.PAUSED, GameState.POST_RACE)
        for btn in self.buttons:
            hovered = (not is_modal) and btn.enabled and btn.rect.collidepoint(mouse_pos)
            self._draw_button(btn, hovered=hovered)

        # 7. Overlay sesuai state aktif
        if state == GameState.PRE_RACE:
            pre_start_idx = len(self.buttons)
            self._draw_prerace_overlay(sim)
            for btn in self.buttons[pre_start_idx:]:
                self._draw_button(btn, hovered=btn.enabled and btn.rect.collidepoint(mouse_pos))
        elif state == GameState.PAUSED:
            self.buttons = []
            self._draw_paused_overlay()
            for btn in self.buttons:
                self._draw_button(btn, hovered=btn.enabled and btn.rect.collidepoint(mouse_pos))
        elif state == GameState.POST_RACE:
            self.buttons = []
            self._draw_postrace_overlay(
                sim,
                post_race_tab=post_race_tab,
                selected_lap_idx=selected_lap_idx,
            )
            for btn in self.buttons:
                self._draw_button(btn, hovered=btn.enabled and btn.rect.collidepoint(mouse_pos))

    # ------------------------------------------------------------------
    # Posisi Mobil Kontinu (Lintasan Utama + Masuk/Keluar Pit Lane)
    # ------------------------------------------------------------------
    def _resolve_car_pose(
        self,
        sim: RaceSimulator,
        car: CarState,
        *,
        lane_offset: float,
    ) -> tuple[pygame.Vector2, float]:
        """Menghitung pose mobil yang halus saat di trek, masuk pit, pit box, atau keluar pit."""
        if car.in_pit_timer > 0.0:
            pit_off = 3.0 if lane_offset < 0.0 else -3.0
            return self.track.get_pit_box_pose(lane_offset=pit_off, world_space=True)

        # Fase masuk pit lane pada akhir lap pit
        entry_start = self.track.pit_entry_start_progress
        if (
            car.pit_requested
            and car.current_lap < sim.total_laps
            and car.lap_progress >= entry_start
            and entry_start < 0.999
        ):
            t_in = (car.lap_progress - entry_start) / (1.0 - entry_start)
            # Ease-out mendekati pit box
            eased = 1.0 - (1.0 - max(0.0, min(1.0, t_in))) ** 2
            return self.track.sample_pit_entry_pose(eased, world_space=True)

        # Fase keluar pit lane pada awal lap tepat setelah selesai pit stop
        exit_end = self.track.pit_exit_end_progress
        if (
            car.history
            and car.history[-1].pit_s > 0.0
            and not car.finished
            and car.lap_progress <= exit_end
            and exit_end > 0.001
        ):
            t_out = car.lap_progress / exit_end
            return self.track.sample_pit_exit_pose(t_out, world_space=True)

        return self.track.sample_position_and_heading(
            car.lap_progress, lane_offset=lane_offset, world_space=True
        )

    def _draw_particles(self) -> None:
        for p in self._particles:
            ratio = max(0.0, p.life / p.max_life)
            rad = max(1, int(p.radius * (0.4 + 0.6 * ratio)))
            pygame.draw.circle(self.screen, p.color, (int(p.x), int(p.y)), rad)

    def _draw_cars_on_track(self, sim: RaceSimulator, player_tel: LiveTelemetry) -> None:
        c = config.COLORS
        # Rival AI digambar lebih dulu
        r_pos, r_head = self._resolve_car_pose(sim, sim.rival, lane_offset=6.5)
        if sim.rival.in_pit_timer > 0.0:
            self._draw_pit_service_fx(r_pos, sim.rival)
        self._draw_f1_car(
            r_pos,
            r_head,
            body_color=c["rival_car"],
            body_dark=c["rival_car_dark"],
            helmet_color=c["car_helmet_rival"],
            compound=sim.rival.compound,
            engine_mode=sim.rival.engine_mode,
            tag="AI",
            in_pit_timer=sim.rival.in_pit_timer,
            label_below=True,
        )

        # Mobil Pemain
        p_pos, p_head = self._resolve_car_pose(sim, sim.player, lane_offset=-6.5)
        if sim.player.in_pit_timer > 0.0:
            self._draw_pit_service_fx(p_pos, sim.player)
        self._draw_f1_car(
            p_pos,
            p_head,
            body_color=c["player_car"],
            body_dark=c["player_car_dark"],
            helmet_color=c["car_helmet_player"],
            compound=sim.player.compound,
            engine_mode=sim.player.engine_mode,
            tag="YOU",
            in_pit_timer=sim.player.in_pit_timer,
            warning=player_tel.tire_cliff_warning,
            label_below=False,
        )

    def _draw_pit_service_fx(self, pos: pygame.Vector2, car: CarState) -> None:
        """Menggambar kru pit (4 roda) dan cincin hitung mundur servis di pit box."""
        c = config.COLORS
        pit_total = max(config.PIT_STOP_TIME, car._current_pit_time_s)
        frac = max(0.0, min(1.0, car.in_pit_timer / pit_total))
        ring_col = c["accent_red"] if pit_total > config.PIT_STOP_TIME else c["accent_amber"]

        # Cincin progres servis radial
        ring_rect = pygame.Rect(int(pos.x - 24), int(pos.y - 24), 48, 48)
        pygame.draw.arc(
            self.screen,
            ring_col,
            ring_rect,
            math.pi * 0.5,
            math.pi * 0.5 + (2.0 * math.pi * frac),
            3,
        )
        # 4 titik kru pit di sekitar ban
        crew_pulse = 1.2 * math.sin(self._fx_time * 10.0)
        for dx, dy in ((-9.0, -13.0), (9.0, -13.0), (-9.0, 13.0), (9.0, 13.0)):
            cy = dy + (crew_pulse if dy < 0 else -crew_pulse)
            pygame.draw.circle(
                self.screen, c["accent_amber"], (int(pos.x + dx), int(pos.y + cy)), 3
            )

    def _draw_f1_car(
        self,
        pos: pygame.Vector2,
        heading: float,
        *,
        body_color: tuple[int, int, int],
        body_dark: tuple[int, int, int],
        helmet_color: tuple[int, int, int],
        compound: str,
        engine_mode: str,
        tag: str,
        in_pit_timer: float = 0.0,
        warning: bool = False,
        label_below: bool = False,
    ) -> None:
        c = config.COLORS
        cos_a = math.cos(heading)
        sin_a = math.sin(heading)

        def to_world(lx: float, ly: float, sx: float = 0.0, sy: float = 0.0) -> tuple[float, float]:
            return (
                pos.x + sx + lx * cos_a - ly * sin_a,
                pos.y + sy + lx * sin_a + ly * cos_a,
            )

        # Halo peringatan tire cliff (denyut tenang)
        if warning:
            pulse_r = 19 + int(2.0 * math.sin(self._fx_time * 6.0))
            pygame.draw.circle(
                self.screen, c["accent_red"], (int(pos.x), int(pos.y)), pulse_r, width=2
            )

        # Kilatan knalpot hangat halus saat Push mode
        if engine_mode == "Push" and in_pit_timer <= 0.0:
            flame_len = 4.0 + 2.5 * abs(math.sin(self._fx_time * 18.0))
            flame_poly = [
                to_world(-13.5, -1.8),
                to_world(-13.5 - flame_len, 0.0),
                to_world(-13.5, 1.8),
            ]
            pygame.draw.polygon(self.screen, c["accent_orange"], flame_poly)

        # Bayangan jatuh lembut searah cahaya matahari diorama (+4, +5)
        shadow_poly = [
            to_world(14.0, 0.0, 4.0, 5.0),
            to_world(5.0, -6.5, 4.0, 5.0),
            to_world(-13.5, -7.0, 4.0, 5.0),
            to_world(-13.5, 7.0, 4.0, 5.0),
            to_world(5.0, 6.5, 4.0, 5.0),
        ]
        pygame.draw.polygon(self.screen, c["shadow"], shadow_poly)

        # 4 Roda hitam + garis warna kompon ban pada sidewall
        comp_spec = config.COMPOUNDS[compound]
        for wx, wy in ((7.5, -6.8), (7.5, 6.8), (-7.2, -7.2), (-7.2, 7.2)):
            wheel_poly = [
                to_world(wx - 3.2, wy - 2.2),
                to_world(wx + 3.2, wy - 2.2),
                to_world(wx + 3.2, wy + 2.2),
                to_world(wx - 3.2, wy + 2.2),
            ]
            pygame.draw.polygon(self.screen, c["car_wheel"], wheel_poly)
            # Strip kompon Pirelli di sisi ban
            stripe_a = to_world(wx - 2.0, wy)
            stripe_b = to_world(wx + 2.0, wy)
            pygame.draw.line(self.screen, comp_spec.color_rgb, stripe_a, stripe_b, 2)

        # Sayap depan & endplates
        front_wing = [
            to_world(11.0, -7.8),
            to_world(14.5, -7.2),
            to_world(14.5, 7.2),
            to_world(11.0, 7.8),
        ]
        pygame.draw.polygon(self.screen, body_color, front_wing)
        pygame.draw.line(self.screen, body_dark, to_world(10.8, -7.8), to_world(14.8, -7.8), 2)
        pygame.draw.line(self.screen, body_dark, to_world(10.8, 7.8), to_world(14.8, 7.8), 2)

        # Sayap belakang
        rear_wing = [
            to_world(-14.0, -7.2),
            to_world(-10.8, -7.2),
            to_world(-10.8, 7.2),
            to_world(-14.0, 7.2),
        ]
        pygame.draw.polygon(self.screen, body_dark, rear_wing)
        pygame.draw.line(self.screen, body_color, to_world(-12.5, -7.0), to_world(-12.5, 7.0), 2)

        # Sidepods (lapisan warna lebih gelap untuk kedalaman 2D)
        sidepods = [
            to_world(4.0, -5.2),
            to_world(-9.5, -5.6),
            to_world(-9.5, 5.6),
            to_world(4.0, 5.2),
        ]
        pygame.draw.polygon(self.screen, body_dark, sidepods)

        # Monocoque & hidung mobil F1
        chassis = [
            to_world(14.2, 0.0),
            to_world(6.5, -3.2),
            to_world(-10.5, -3.8),
            to_world(-10.5, 3.8),
            to_world(6.5, 3.2),
        ]
        pygame.draw.polygon(self.screen, body_color, chassis)

        # Kokpit + helm pembalap
        cockpit = to_world(-0.8, 0.0)
        pygame.draw.circle(self.screen, c["car_cockpit"], (int(cockpit[0]), int(cockpit[1])), 3)
        helmet = to_world(-1.2, 0.0)
        pygame.draw.circle(self.screen, helmet_color, (int(helmet[0]), int(helmet[1])), 2)

        # Label singkat ala siaran F1 dengan strip warna tim
        label_txt = f"{tag} [{comp_spec.code}]"
        if in_pit_timer > 0.0:
            label_txt = f"PIT {in_pit_timer:.1f}s"
        lbl = self.text.render("mono_xxs", label_txt, c["text_primary"])
        lx = int(pos.x - lbl.get_width() // 2)
        ly = int(pos.y + 13) if label_below else int(pos.y - 28)
        pill = pygame.Rect(lx - 6, ly - 2, lbl.get_width() + 12, lbl.get_height() + 4)
        pygame.draw.rect(self.screen, c["panel"], pill, border_radius=3)
        pygame.draw.rect(self.screen, body_color, (pill.x, pill.y, 3, pill.h), border_radius=1)
        pygame.draw.rect(self.screen, c["panel_border"], pill, width=1, border_radius=3)
        self.screen.blit(lbl, (lx + 1, ly))

    def _draw_live_timing_tower(self, sim: RaceSimulator) -> None:
        """Menara urutan posisi mini ala F1 TV di pojok kanan atas panel lintasan."""
        c = config.COLORS
        tw_rect = pygame.Rect(self._track_rect.right - 200, self._track_rect.y + 12, 188, 72)
        self.screen.blit(self._timing_tower_bg, tw_rect.topleft)
        pygame.draw.rect(self.screen, c["panel_border"], tw_rect, width=1, border_radius=4)

        hdr = self.text.render("ui_xxs", "POSISI LIVE", c["text_muted"])
        self.screen.blit(hdr, (tw_rect.x + 10, tw_rect.y + 5))

        gap_s = sim.get_live_gap_s()
        player_ahead = gap_s <= 0.0
        rows = [
            ("YOU", sim.player.compound, c["player_car"], "LEADER" if player_ahead else f"+{abs(gap_s):.2f}s"),
            ("AI ", sim.rival.compound, c["rival_car"], "LEADER" if not player_ahead else f"+{abs(gap_s):.2f}s"),
        ]
        if not player_ahead:
            rows.reverse()

        ry = tw_rect.y + 23
        for idx, (code, comp, team_col, delta_str) in enumerate(rows, start=1):
            comp_spec = config.COMPOUNDS[comp]
            # Strip warna tim
            pygame.draw.rect(self.screen, team_col, (tw_rect.x + 10, ry + 2, 3, 14), border_radius=1)
            pos_s = self.text.render("mono_xs_b", f"P{idx}", c["text_secondary"])
            self.screen.blit(pos_s, (tw_rect.x + 18, ry + 1))
            name_s = self.text.render("mono_xs_b", code, c["text_primary"])
            self.screen.blit(name_s, (tw_rect.x + 42, ry + 1))
            # Lencana huruf kompon
            cs = self.text.render("mono_xxs", comp_spec.code, comp_spec.color_rgb)
            self.screen.blit(cs, (tw_rect.x + 78, ry + 2))
            # Gap
            d_col = c["accent_green"] if delta_str == "LEADER" else c["text_secondary"]
            ds = self.text.render("mono_xxs", delta_str, d_col)
            self.screen.blit(ds, (tw_rect.right - ds.get_width() - 10, ry + 2))
            ry += 22

    def _draw_mission_banner(self, sim: RaceSimulator, tel: LiveTelemetry) -> None:
        """Strip arahan Race Engineer 1 baris di ruang atas-tengah lintasan (bebas overlap)."""
        c = config.COLORS
        rule_ok = len(sim.player.used_compounds) >= config.MIN_COMPOUNDS_REQUIRED
        gap_s = sim.get_live_gap_s()

        if tel.in_pit:
            msg = f"SEDANG PIT STOP ({tel.in_pit_timer:.1f}s) — ganti ke {sim.player.next_compound}"
            accent = c["accent_amber"]
        elif tel.tire_cliff_warning:
            msg = "[!] TIRE CLIFF (>=75%) — tekan [B] BOX sebelum pecah ban!"
            accent = c["accent_red"]
        elif tel.pit_requested:
            msg = f"BOX AKTIF -> Ganti ke {sim.player.next_compound} di akhir Lap {tel.lap}"
            accent = c["accent_amber"]
        elif not rule_ok and tel.lap >= 5:
            msg = "[!] Wajib >=2 kompon — tekan [B] BOX sebelum Lap 15"
            accent = c["accent_amber"]
        elif gap_s <= 0.0 and rule_ok:
            msg = "POSISI MENANG — pertahankan keausan ban < 75%"
            accent = c["accent_green"]
        elif gap_s <= 0.0:
            msg = "Di depan Rival AI · Ingat: wajib pit ganti kompon ke-2"
            accent = c["accent_cyan"]
        else:
            msg = "Tertinggal dari AI — atur Push [3] atau strategi pit [B]"
            accent = c["accent_racing"]

        surf = self.text.render("ui_xxs", msg, c["text_primary"])
        pill_w = min(374, surf.get_width() + 24)
        pill = pygame.Rect(self._track_rect.x + 258, self._track_rect.y + 12, pill_w, 28)
        bg = pygame.Surface(pill.size, pygame.SRCALPHA)
        bg.fill((*c["panel"], 228))
        self.screen.blit(bg, pill.topleft)
        pygame.draw.rect(self.screen, accent, (pill.x, pill.y, 4, pill.h), border_radius=2)
        pygame.draw.rect(self.screen, c["panel_border"], pill, width=1, border_radius=4)
        self.screen.blit(surf, (pill.x + 12, pill.centery - surf.get_height() // 2))

    # ------------------------------------------------------------------
    # Bilah Atas Siaran F1 (Top Bar)
    # ------------------------------------------------------------------
    def _draw_top_bar(
        self,
        sim: RaceSimulator,
        state: GameState,
        *,
        fast_mode: bool,
        fps: float,
    ) -> None:
        c = config.COLORS
        pygame.draw.rect(self.screen, c["panel"], self._top_bar)
        pygame.draw.line(
            self.screen,
            c["panel_border"],
            (0, self._top_bar.bottom - 1),
            (config.WINDOW_WIDTH, self._top_bar.bottom - 1),
            1,
        )

        # Wordmark dengan strip merah balap
        pygame.draw.rect(self.screen, c["accent_racing"], (16, 15, 4, 26), border_radius=1)
        title_s = self.text.render("ui_sub", config.GAME_TITLE.upper(), c["text_primary"])
        self.screen.blit(title_s, (28, 15))

        # Tombol Mode Numerik / Santai
        mode_lbl = (
            "[M] Mode: Numerik / 2 Modul" if sim.mode_numerik else "[M] Mode: Santai (0 Penalti)"
        )
        mode_can_toggle = state in (GameState.PRE_RACE, GameState.POST_RACE)
        self.buttons.append(
            UIButton(
                action_id="toggle_mode",
                rect=pygame.Rect(196, 10, 264, 36),
                label=mode_lbl,
                active=sim.mode_numerik,
                enabled=mode_can_toggle,
                accent=c["accent_racing"] if sim.mode_numerik else c["accent_amber"],
                font_key="ui_sm_b",
            )
        )

        # Tombol Kecepatan Animasi 1x / 4x
        speed_lbl = "[F] Animasi 4x" if fast_mode else "[F] Animasi 1x"
        self.buttons.append(
            UIButton(
                action_id="toggle_speed",
                rect=pygame.Rect(470, 10, 146, 36),
                label=speed_lbl,
                active=fast_mode,
                enabled=True,
                accent=c["accent_green"],
                font_key="ui_sm_b",
            )
        )

        # Tombol Mulai / Pause / Lanjut
        if state == GameState.PRE_RACE:
            play_lbl = "[Space] Mulai"
        elif state == GameState.RACING:
            play_lbl = "[Space] Pause"
        elif state == GameState.PAUSED:
            play_lbl = "[Space] Lanjut"
        else:
            play_lbl = "[R] Ulangi"
        self.buttons.append(
            UIButton(
                action_id="toggle_pause",
                rect=pygame.Rect(626, 10, 142, 36),
                label=play_lbl,
                active=(state == GameState.RACING),
                enabled=True,
                accent=c["accent_cyan"],
                font_key="ui_sm_b",
            )
        )

        # Indikator Lap + progress bar mikro di bawahnya
        lap_disp = min(sim.player.current_lap, sim.total_laps)
        lap_surf = self.text.render("mono_lg", f"LAP {lap_disp:02d} / {sim.total_laps:02d}", c["text_primary"])
        lap_x = 798
        self.screen.blit(lap_surf, (lap_x, 12))
        prog_bar = pygame.Rect(lap_x, 40, lap_surf.get_width(), 4)
        pygame.draw.rect(self.screen, c["panel_recessed"], prog_bar, border_radius=2)
        race_frac = min(1.0, (len(sim.player.history) + sim.player.lap_progress) / sim.total_laps)
        if race_frac > 0.0:
            pygame.draw.rect(
                self.screen,
                c["accent_racing"],
                (prog_bar.x, prog_bar.y, max(2, int(prog_bar.w * race_frac)), prog_bar.h),
                border_radius=2,
            )

        # Status posisi bahasa manusia (DI DEPAN / TERTINGGAL)
        gap_s = sim.get_live_gap_s()
        if abs(gap_s) <= 0.005:
            gap_txt = "SEJAJAR 0.00s"
            gap_col = c["text_secondary"]
        elif gap_s < 0.0:
            gap_txt = f"DI DEPAN {abs(gap_s):.2f}s"
            gap_col = c["accent_green"]
        else:
            gap_txt = f"TERTINGGAL {gap_s:.2f}s"
            gap_col = c["accent_red"]
        gap_surf = self.text.render("mono_sm_b", gap_txt, gap_col)
        self.screen.blit(gap_surf, (966, 18))

        # FPS redup di pojok kanan
        fps_surf = self.text.render("mono_xxs", f"{fps:3.0f} FPS", c["text_muted"])
        self.screen.blit(fps_surf, (config.WINDOW_WIDTH - fps_surf.get_width() - 16, 21))

    # ------------------------------------------------------------------
    # Panel Kanan 1: PIT WALL — TELEMETRI LIVE (Hierarki F1 Broadcast)
    # ------------------------------------------------------------------
    def _draw_telemetry_panel(self, sim: RaceSimulator, tel: LiveTelemetry) -> None:
        c = config.COLORS
        r = self._telemetry_rect
        self._draw_panel_box(r, "PIT WALL  ·  TELEMETRI LIVE")

        x_lbl = r.x + 14
        x_val = r.right - 14

        # Status aturan 2 kompon di kanan header panel
        used_codes = "+".join(
            config.COMPOUNDS[k].code for k in config.COMPOUND_ORDER if k in sim.player.used_compounds
        )
        rule_ok = len(sim.player.used_compounds) >= config.MIN_COMPOUNDS_REQUIRED
        rule_txt = f"{used_codes} · {'OK >=2' if rule_ok else 'Wajib >=2'}"
        rule_col = c["accent_green"] if rule_ok else c["accent_amber"]
        rs = self.text.render("mono_xxs", rule_txt, rule_col)
        self.screen.blit(rs, (x_val - rs.get_width(), r.y + 11))

        # Hero Row: Ikon ban kompon melingkar + angka besar Keausan W(u)
        comp_spec = config.COMPOUNDS[tel.compound]
        tire_cx, tire_cy = x_lbl + 22, r.y + 66
        pygame.draw.circle(self.screen, c["car_wheel"], (tire_cx, tire_cy), 21)
        pygame.draw.circle(self.screen, comp_spec.color_rgb, (tire_cx, tire_cy), 18, width=3)
        tire_code_s = self.text.render("mono_md", comp_spec.code, comp_spec.color_rgb)
        self.screen.blit(
            tire_code_s,
            (tire_cx - tire_code_s.get_width() // 2, tire_cy - tire_code_s.get_height() // 2),
        )

        # Nama kompon + umur ban
        self.screen.blit(
            self.text.render("ui_md_b", comp_spec.name.upper(), c["text_primary"]),
            (x_lbl + 52, r.y + 46),
        )
        self.screen.blit(
            self.text.render("mono_xs", f"Umur u: {tel.tire_age} lap", c["text_secondary"]),
            (x_lbl + 52, r.y + 70),
        )

        # Angka besar Keausan W(u) di sisi kanan Hero Row
        wear_col = c["accent_red"] if tel.tire_cliff_warning else c["text_primary"]
        wear_big = self.text.render("mono_xl", f"{tel.wear_pct:5.1f}%", wear_col)
        self.screen.blit(wear_big, (x_val - wear_big.get_width(), r.y + 42))
        cliff_caption = "[!] TIRE CLIFF" if tel.tire_cliff_warning else "KEAUSAN W(u)"
        cap_s = self.text.render(
            "ui_xxs", cliff_caption, c["accent_red"] if tel.tire_cliff_warning else c["text_muted"]
        )
        self.screen.blit(cap_s, (x_val - cap_s.get_width(), r.y + 72))

        # Thermal / Wear Gauge Bar dengan penanda 75% CLIFF
        bar_rect = pygame.Rect(x_lbl, r.y + 92, r.w - 28, 11)
        pygame.draw.rect(self.screen, c["panel_recessed"], bar_rect, border_radius=3)
        fill_ratio = max(0.0, min(1.0, tel.wear_pct / 100.0))
        if fill_ratio > 0.0:
            if tel.wear_pct >= config.TIRE_CLIFF_WARNING_PCT:
                bar_col = c["accent_red"]
            elif tel.wear_pct >= 45.0:
                bar_col = c["accent_amber"]
            else:
                bar_col = c["accent_green"]
            pygame.draw.rect(
                self.screen,
                bar_col,
                (bar_rect.x, bar_rect.y, max(2, int(bar_rect.w * fill_ratio)), bar_rect.h),
                border_radius=3,
            )
        for pct in (25, 50, 75):
            tx = bar_rect.x + int(bar_rect.w * (pct / 100.0))
            tcol = c["kerb_white"] if pct == 75 else c["panel_border"]
            tw = 2 if pct == 75 else 1
            pygame.draw.line(self.screen, tcol, (tx, bar_rect.y - 1), (tx, bar_rect.bottom + 1), tw)
        pygame.draw.rect(self.screen, c["panel_border"], bar_rect, width=1, border_radius=3)

        # Blok Rantai Numerik Hidup: Modul 6 (r) -> Modul 8 (Delta t)
        strip = pygame.Rect(x_lbl, r.y + 111, r.w - 28, 66)
        pygame.draw.rect(self.screen, c["panel_recessed"], strip, border_radius=5)
        mid_x = strip.centerx
        pygame.draw.line(self.screen, c["panel_divider"], (mid_x, strip.y + 8), (mid_x, strip.bottom - 8), 1)

        # Lencana panah kecil '->' di tengah pemisah (menunjukkan output M6 menjadi input M8)
        arrow_s = self.text.render("mono_xxs", "->", c["accent_amber"])
        arr_rect = pygame.Rect(mid_x - 10, strip.centery - 8, 20, 16)
        pygame.draw.rect(self.screen, c["panel"], arr_rect, border_radius=3)
        self.screen.blit(arrow_s, (arr_rect.centerx - arrow_s.get_width() // 2, arr_rect.y + 1))

        # Kolom kiri: Modul 6 Beda Tengah
        self.screen.blit(
            self.text.render("ui_xxs", "MODUL 6 · BEDA TENGAH", c["text_muted"]), (strip.x + 10, strip.y + 6)
        )
        m6_val = self.text.render("mono_md", f"{tel.wear_rate:.2f} %/lap", c["accent_cyan"])
        self.screen.blit(m6_val, (strip.x + 10, strip.y + 24))
        self.screen.blit(
            self.text.render("ui_micro", "r = (W+ - W-) / 2h", c["text_muted"]), (strip.x + 10, strip.y + 47)
        )

        # Kolom kanan: Modul 8 Interpolasi Lagrange
        self.screen.blit(
            self.text.render("ui_xxs", "MODUL 8 · LAGRANGE", c["text_muted"]), (mid_x + 14, strip.y + 6)
        )
        pen_txt = f"+{tel.penalty_s:.2f} s/lap" if sim.mode_numerik else "0.00 s (Santai)"
        pen_col = c["accent_amber"] if sim.mode_numerik else c["text_muted"]
        m8_val = self.text.render("mono_md", pen_txt, pen_col)
        self.screen.blit(m8_val, (mid_x + 14, strip.y + 24))
        r_clamped = clamp_laju(tel.wear_rate, config.RATE_CLAMP_BOUNDS)
        m8_sub = f"r={r_clamped:.1f} -> penalti lap" if sim.mode_numerik else "penalti dinonaktifkan"
        self.screen.blit(self.text.render("ui_micro", m8_sub, c["text_muted"]), (mid_x + 14, strip.y + 47))

        # Persamaan hidup waktu lap (T_dasar + mesin + M8 = Est. Waktu Lap) & Total Waktu
        mode_spec = config.ENGINE_MODES[tel.engine_mode]
        eq_lbl = f"Lap: {comp_spec.base_lap_time:.1f} {mode_spec.lap_time_delta:+.1f} +{tel.penalty_s:.2f}"
        y = r.y + 188
        self.screen.blit(self.text.render("mono_xs", eq_lbl, c["text_secondary"]), (x_lbl, y + 1))
        vs1 = self.text.render("mono_sm_b", f"= {tel.projected_lap_time_s:.2f} s", c["text_primary"])
        self.screen.blit(vs1, (x_val - vs1.get_width(), y))

        y += 26
        self.screen.blit(self.text.render("ui_sm", "Total Waktu Terkunci", c["text_secondary"]), (x_lbl, y))
        vs2 = self.text.render("mono_sm_b", f"{tel.total_time_s:.2f} s", c["text_primary"])
        self.screen.blit(vs2, (x_val - vs2.get_width(), y))

    # ------------------------------------------------------------------
    # Panel Kanan 2: KONTROL STRATEGI (Spasi 4-pt rapi, 12px margin bawah)
    # ------------------------------------------------------------------
    def _draw_controls_panel(
        self,
        sim: RaceSimulator,
        state: GameState,
        tel: LiveTelemetry,
    ) -> None:
        c = config.COLORS
        r = self._controls_rect
        self._draw_panel_box(r, "KONTROL STRATEGI")

        pad = config.SPACING["md"]  # 12 px simetris kiri/kanan/bawah
        inner_w = r.w - pad * 2
        gap = config.SPACING["sm"]  # 8 px
        btn_w = (inner_w - gap * 2) // 3
        y = r.y + 37

        # Row 1: Mode Mesin dengan sublabel trade-off langsung di tombol
        hotkeys_eng = ("1", "2", "3")
        eng_subs = {"Eco": "+0.7s · Awet", "Normal": "0.0s · Stabil", "Push": "-0.6s · Boros"}
        eng_enabled = (state in (GameState.PRE_RACE, GameState.RACING)) and not tel.in_pit
        for idx, mode_name in enumerate(config.ENGINE_MODE_ORDER):
            spec = config.ENGINE_MODES[mode_name]
            bx = r.x + pad + idx * (btn_w + gap)
            self.buttons.append(
                UIButton(
                    action_id=f"engine_{mode_name.lower()}",
                    rect=pygame.Rect(bx, y, btn_w, 38),
                    label=f"[{hotkeys_eng[idx]}] {mode_name}",
                    sublabel=eng_subs[mode_name],
                    active=(sim.player.engine_mode == mode_name),
                    enabled=eng_enabled,
                    accent=spec.color_rgb,
                    font_key="ui_xs_b",
                )
            )
        y += 42

        # Row 2: Kompon Ban dengan sublabel kecepatan & ketahanan
        comp_hint = (
            "Kompon Start [Q/W/E]:"
            if state == GameState.PRE_RACE
            else "Kompon Pit Berikutnya [Q/W/E]:"
        )
        self.screen.blit(self.text.render("ui_xxs", comp_hint, c["text_secondary"]), (r.x + pad, y))
        y += 16

        hotkeys_comp = ("Q", "W", "E")
        short_names = {"Soft": "Soft", "Medium": "Med", "Hard": "Hard"}
        comp_subs = {"Soft": "80.0s · Tipis", "Medium": "80.8s · Stabil", "Hard": "81.6s · Awet"}
        selected_comp = (
            sim.player.compound if state == GameState.PRE_RACE else sim.player.next_compound
        )
        for idx, comp_name in enumerate(config.COMPOUND_ORDER):
            spec = config.COMPOUNDS[comp_name]
            bx = r.x + pad + idx * (btn_w + gap)
            self.buttons.append(
                UIButton(
                    action_id=f"compound_{comp_name.lower()}",
                    rect=pygame.Rect(bx, y, btn_w, 38),
                    label=f"[{hotkeys_comp[idx]}] {short_names[comp_name]}",
                    sublabel=comp_subs[comp_name],
                    active=(selected_comp == comp_name),
                    enabled=(state in (GameState.PRE_RACE, GameState.RACING)),
                    accent=spec.color_rgb,
                    font_key="ui_xs_b",
                    dot_color=spec.color_rgb,
                )
            )
        y += 44

        # Row 3: CTA penuh BOX THIS LAP (bottom = r.y + 174 -> 12 px margin bawah!)
        pit_enabled = (
            state == GameState.RACING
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
                accent=c["accent_amber"] if not tel.in_pit else c["accent_red"],
                font_key="ui_sm_b",
                solid_when_active=True,
            )
        )

    # ------------------------------------------------------------------
    # Panel Kanan 3: RIWAYAT LAP TERKUNCI
    # ------------------------------------------------------------------
    def _draw_history_panel(self, sim: RaceSimulator) -> None:
        c = config.COLORS
        r = self._history_rect
        self._draw_panel_box(r, "RIWAYAT LAP TERKUNCI")

        # Sub-header kolom rapi di bawah garis pemisah (bebas tumpang tindih judul)
        sub_y = r.y + 37
        self.screen.blit(self.text.render("mono_xxs", "LAP", c["text_muted"]), (r.x + 14, sub_y))
        self.screen.blit(
            self.text.render("mono_xxs", "WAKTU     W(u)     r", c["text_muted"]),
            (r.x + 88, sub_y),
        )

        hist = sim.player.history
        if not hist:
            empty = self.text.render("ui_sm", "Belum ada lap terkunci.", c["text_muted"])
            self.screen.blit(empty, (r.x + 14, r.y + 66))
            return

        recent = list(reversed(hist[-6:]))
        y = r.y + 54
        for idx, rec in enumerate(recent):
            if idx % 2 == 1:
                pygame.draw.rect(
                    self.screen, c["panel_recessed"], (r.x + 10, y - 1, r.w - 20, 19), border_radius=3
                )
            self._draw_history_row(r.x + 14, y, r.w - 28, rec)
            y += 20

    def _draw_history_row(self, x: int, y: int, width: int, rec: LapRecord) -> None:
        c = config.COLORS
        comp_spec = config.COMPOUNDS[rec.compound]
        tag = f"L{rec.lap:02d} [{comp_spec.code}]"
        self.screen.blit(self.text.render("mono_xs_b", tag, comp_spec.color_rgb), (x, y))

        info = f"{rec.lap_time_s:5.2f}s  {rec.wear_pct:5.1f}%  {rec.wear_rate:4.1f}"
        self.screen.blit(self.text.render("mono_xs", info, c["text_primary"]), (x + 74, y))

        if rec.puncture:
            note = self.text.render("mono_xxs", "PECAH!", c["accent_red"])
            self.screen.blit(note, (x + width - note.get_width(), y + 1))
        elif rec.pit_s > 0.0:
            note = self.text.render("mono_xxs", "+PIT", c["accent_amber"])
            self.screen.blit(note, (x + width - note.get_width(), y + 1))

    # ------------------------------------------------------------------
    # Panel Bawah Kiri: GRAFIK TELEMETRI (Zero Card-in-Card!)
    # ------------------------------------------------------------------
    def _draw_telemetry_charts(
        self,
        sim: RaceSimulator,
        tel: LiveTelemetry,
        *,
        show_lagrange_chart: bool = True,
    ) -> None:
        c = config.COLORS
        r = self._chart_rect
        self._draw_panel_box(r, "GRAFIK TELEMETRI & NUMERIK LIVE")

        # Legenda inline + tombol toggle [G] Lagrange / Waktu Lap di kanan header
        lx = r.right - 418
        ly = r.y + 15
        pygame.draw.line(self.screen, c["player_car"], (lx, ly), (lx + 12, ly), 3)
        self.screen.blit(self.text.render("ui_xxs", "Pemain", c["text_secondary"]), (lx + 16, ly - 7))
        pygame.draw.line(self.screen, c["rival_car"], (lx + 72, ly), (lx + 84, ly), 2)
        self.screen.blit(self.text.render("ui_xxs", "Rival", c["text_secondary"]), (lx + 88, ly - 7))
        pygame.draw.line(self.screen, c["accent_amber"], (lx + 132, ly - 5), (lx + 132, ly + 5), 2)
        self.screen.blit(self.text.render("ui_xxs", "Pit", c["text_secondary"]), (lx + 138, ly - 7))

        toggle_lbl = "[G] Kanan: Lagrange M8" if show_lagrange_chart else "[G] Kanan: Waktu Lap"
        self.buttons.append(
            UIButton(
                action_id="toggle_chart",
                rect=pygame.Rect(r.right - 196, r.y + 5, 184, 23),
                label=toggle_lbl,
                active=show_lagrange_chart,
                enabled=True,
                accent=c["accent_amber"],
                font_key="ui_xxs",
            )
        )

        # Satu area plot terpadu dengan garis pemisah vertikal 1 px (tanpa kotak bersarang)
        inner = pygame.Rect(r.x + 12, r.y + 36, r.w - 24, r.h - 46)
        pygame.draw.rect(self.screen, c["panel_recessed"], inner, border_radius=5)

        half_w = inner.w // 2
        mid_x = inner.x + half_w
        pygame.draw.line(self.screen, c["panel_divider"], (mid_x, inner.y + 8), (mid_x, inner.bottom - 8), 1)

        left_rect = pygame.Rect(inner.x, inner.y, half_w - 6, inner.h)
        right_rect = pygame.Rect(mid_x + 6, inner.y, inner.w - half_w - 6, inner.h)

        # Kiri selalu Keausan Ban W(u) (Modul 6); kanan Kurva Lagrange (Modul 8) atau Waktu Lap
        self._draw_wear_chart(left_rect, sim)
        if show_lagrange_chart:
            self._draw_lagrange_chart(right_rect, sim, tel)
        else:
            self._draw_lap_time_chart(right_rect, sim)

    def _draw_lagrange_chart(self, rect: pygame.Rect, sim: RaceSimulator, tel: LiveTelemetry) -> None:
        """Memvisualkan kurva Interpolasi Lagrange 4 titik & titik (r, Delta t) aktif real-time."""
        c = config.COLORS
        hdr_txt = "Kurva Lagrange Delta t(r) — Modul 8 (4 Titik Kalibrasi)"
        self.screen.blit(self.text.render("ui_xs", hdr_txt, c["text_secondary"]), (rect.x + 10, rect.y + 5))

        plot = pygame.Rect(rect.x + 42, rect.y + 26, rect.w - 56, rect.h - 44)
        r_min, r_max = config.RATE_CLAMP_BOUNDS
        y_min, y_max = 0.0, 4.0

        def map_r(r_val: float) -> int:
            ratio = (max(r_min, min(r_max, r_val)) - r_min) / (r_max - r_min)
            return int(plot.left + ratio * plot.w)

        # Grid Y (detik penalti)
        for val in (0.0, 1.0, 2.0, 3.0, 4.0):
            py = self._map_y(val, y_min, y_max, plot)
            pygame.draw.line(self.screen, c["chart_grid"], (plot.left, py), (plot.right, py), 1)
            lbl = self.text.render("mono_xxs", f"{val:.0f}s", c["text_muted"])
            self.screen.blit(lbl, (rect.x + 10, py - 6))

        # Sumbu X (4 nilai absis kalibrasi r = 2, 6, 10, 14 %/lap)
        for r_node, _ in config.CALIBRATION_POINTS:
            px = map_r(r_node)
            lbl = self.text.render("mono_xxs", f"r={r_node:.0f}", c["text_muted"])
            self.screen.blit(lbl, (px - lbl.get_width() // 2, plot.bottom + 3))

        # Kurva kubik Lagrange asli dari solvers.numerik.penalti_lagrange
        curve_pts = [(map_r(rv), self._map_y(dtv, y_min, y_max, plot)) for rv, dtv in self._lagrange_curve]
        curve_col = c["accent_amber"] if sim.mode_numerik else c["text_muted"]
        pygame.draw.lines(self.screen, curve_col, False, curve_pts, 2)

        # 4 titik simpul kalibrasi
        for r_node, dt_node in config.CALIBRATION_POINTS:
            nx = map_r(r_node)
            ny = self._map_y(dt_node, y_min, y_max, plot)
            pygame.draw.circle(self.screen, c["panel_recessed"], (nx, ny), 4)
            pygame.draw.circle(self.screen, curve_col, (nx, ny), 4, width=2)

        # Titik aktif pemain saat ini (r_clamp, penalty_s) + proyeksi putus-putus ke sumbu
        r_active = clamp_laju(tel.wear_rate, config.RATE_CLAMP_BOUNDS)
        dt_active = tel.penalty_s if sim.mode_numerik else 0.0
        ax = map_r(r_active)
        ay = self._map_y(dt_active, y_min, y_max, plot)

        for sy in range(ay, plot.bottom, 5):
            pygame.draw.line(self.screen, c["player_car"], (ax, sy), (ax, min(plot.bottom, sy + 2)), 1)
        for sx in range(plot.left, ax, 5):
            pygame.draw.line(self.screen, c["player_car"], (sx, ay), (min(ax, sx + 2), ay), 1)

        pygame.draw.circle(self.screen, c["player_car"], (ax, ay), 5)
        pygame.draw.circle(self.screen, c["kerb_white"], (ax, ay), 2)

        # Label nilai titik aktif (geser sedikit turun saat penalti tinggi agar bebas garis proyeksi)
        tag = f"r={r_active:.1f} -> +{dt_active:.2f}s" if sim.mode_numerik else "Mode Santai: +0.00s"
        tag_s = self.text.render("mono_xxs", tag, c["player_car"] if sim.mode_numerik else c["text_muted"])
        tag_y = plot.top + 22 if dt_active > 2.6 else plot.top + 2
        self.screen.blit(tag_s, (plot.left + 6, tag_y))

    def _draw_lap_time_chart(self, rect: pygame.Rect, sim: RaceSimulator) -> None:
        c = config.COLORS
        hdr = self.text.render("ui_xs", "Waktu Lap (s)", c["text_secondary"])
        self.screen.blit(hdr, (rect.x + 10, rect.y + 5))

        plot = pygame.Rect(rect.x + 40, rect.y + 26, rect.w - 52, rect.h - 44)
        y_min, y_max = 79.0, 86.0

        for val in (80.0, 82.0, 84.0, 86.0):
            py = self._map_y(val, y_min, y_max, plot)
            pygame.draw.line(self.screen, c["chart_grid"], (plot.left, py), (plot.right, py), 1)
            lbl = self.text.render("mono_xxs", f"{val:.0f}", c["text_muted"])
            self.screen.blit(lbl, (rect.x + 10, py - 6))

        self._draw_chart_x_ticks(plot, sim.total_laps)

        if not sim.player.history and not sim.rival.history:
            wait_s = self.text.render("ui_xs", "Menunggu lap pertama selesai...", c["text_muted"])
            self.screen.blit(wait_s, (plot.centerx - wait_s.get_width() // 2, plot.centery - 7))
            return

        self._draw_pit_markers(plot, sim.player.history, sim.total_laps)
        self._plot_series(
            plot,
            [(rec.lap, rec.lap_time_s) for rec in sim.rival.history],
            y_min,
            y_max,
            c["rival_car"],
            width=2,
            total_laps=sim.total_laps,
        )
        self._plot_series(
            plot,
            [(rec.lap, rec.lap_time_s) for rec in sim.player.history],
            y_min,
            y_max,
            c["player_car"],
            width=3,
            total_laps=sim.total_laps,
        )

    def _draw_wear_chart(self, rect: pygame.Rect, sim: RaceSimulator) -> None:
        c = config.COLORS
        hdr = self.text.render("ui_xs", "Keausan Ban W(u) (%) — Batas Cliff 75% / 100%", c["text_secondary"])
        self.screen.blit(hdr, (rect.x + 10, rect.y + 5))

        plot = pygame.Rect(rect.x + 44, rect.y + 26, rect.w - 56, rect.h - 44)
        y_min, y_max = 0.0, 105.0

        for val in (0.0, 50.0, 75.0, 100.0):
            py = self._map_y(val, y_min, y_max, plot)
            if val == 100.0:
                line_col = c["accent_red"]
            elif val == 75.0:
                line_col = c["accent_amber"]
            else:
                line_col = c["chart_grid"]
            pygame.draw.line(self.screen, line_col, (plot.left, py), (plot.right, py), 1)
            lbl = self.text.render("mono_xxs", f"{val:.0f}%", c["text_muted"])
            self.screen.blit(lbl, (rect.x + 6, py - 6))

        self._draw_chart_x_ticks(plot, sim.total_laps)

        if not sim.player.history and not sim.rival.history:
            wait_s = self.text.render("ui_xs", "Menunggu lap pertama selesai...", c["text_muted"])
            self.screen.blit(wait_s, (plot.centerx - wait_s.get_width() // 2, plot.centery - 7))
            return

        # Arsir area transparan tipis di bawah kurva keausan pemain
        player_wear = [(rec.lap, rec.wear_pct) for rec in sim.player.history]
        if len(player_wear) >= 2:
            self._chart_fill_surf.fill((0, 0, 0, 0))
            denom = max(1, sim.total_laps - 1)
            local_pts: list[tuple[int, int]] = []
            for lap, val in player_wear:
                px = int(plot.left + ((lap - 1) / denom) * plot.w) - self._chart_rect.x
                py = self._map_y(val, y_min, y_max, plot) - self._chart_rect.y
                local_pts.append((px, py))
            base_y = plot.bottom - self._chart_rect.y
            area_poly = [(local_pts[0][0], base_y), *local_pts, (local_pts[-1][0], base_y)]
            pygame.draw.polygon(self._chart_fill_surf, (*c["player_car"], 32), area_poly)
            self.screen.blit(self._chart_fill_surf, self._chart_rect.topleft)

        self._draw_pit_markers(plot, sim.player.history, sim.total_laps)
        self._plot_series(
            plot,
            [(rec.lap, rec.wear_pct) for rec in sim.rival.history],
            y_min,
            y_max,
            c["rival_car"],
            width=2,
            total_laps=sim.total_laps,
        )
        self._plot_series(
            plot,
            player_wear,
            y_min,
            y_max,
            c["player_car"],
            width=3,
            total_laps=sim.total_laps,
        )

    def _draw_chart_x_ticks(self, plot: pygame.Rect, total_laps: int) -> None:
        c = config.COLORS
        denom = max(1, total_laps - 1)
        for lap in (1, 5, 10, total_laps):
            px = int(plot.left + ((lap - 1) / denom) * plot.w)
            lbl = self.text.render("mono_xxs", f"L{lap}", c["text_muted"])
            self.screen.blit(lbl, (px - lbl.get_width() // 2, plot.bottom + 3))

    def _draw_pit_markers(self, plot: pygame.Rect, history: list[LapRecord], total_laps: int) -> None:
        c = config.COLORS
        denom = max(1, total_laps - 1)
        for rec in history:
            if rec.pit_s <= 0.0:
                continue
            px = int(plot.left + ((rec.lap - 1) / denom) * plot.w)
            col = c["accent_red"] if rec.puncture else c["accent_amber"]
            for sy in range(plot.top, plot.bottom, 6):
                pygame.draw.line(self.screen, col, (px, sy), (px, min(plot.bottom, sy + 3)), 1)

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
    # Overlays: PRE_RACE (ringkas), PAUSED, POST_RACE (Klasifikasi F1)
    # ------------------------------------------------------------------
    def _draw_prerace_overlay(self, sim: RaceSimulator) -> None:
        c = config.COLORS
        # Kartu briefing ringkas di area tengah (header sirkuit, grid, mobil, & pit complex tetap jelas)
        card = pygame.Rect(0, 0, 528, 214)
        card.midtop = (self._track_rect.centerx, self._track_rect.y + 56)

        self.screen.blit(self._prerace_card_bg, card.topleft)
        pygame.draw.rect(self.screen, c["accent_racing"], (card.x, card.y, card.w, 3), border_radius=2)
        pygame.draw.rect(self.screen, c["panel_border"], card, width=1, border_radius=8)

        y = card.y + 14
        title = self.text.render("ui_sub", f"{config.GAME_TITLE.upper()}  ·  BRIEFING PIT WALL", c["text_primary"])
        self.screen.blit(title, (card.centerx - title.get_width() // 2, y))
        y += 28

        lines = [
            "Mobil melaju otomatis — Anda Race Engineer! Atur mesin, kompon, & pit.",
            "Menang: finis lebih cepat dari Rival AI + pakai minimal 2 kompon berbeda.",
        ]
        for line in lines:
            ls = self.text.render("ui_xs", line, c["text_secondary"])
            self.screen.blit(ls, (card.centerx - ls.get_width() // 2, y))
            y += 18

        y += 6
        # Pilihan Strategi Rival AI (Konservatif / Seimbang / Agresif)
        r_lbl = self.text.render("ui_xxs", "STRATEGI RIVAL AI:", c["text_muted"])
        self.screen.blit(r_lbl, (card.x + 20, y + 6))
        presets = (
            ("conservative", "Konservatif (H15)"),
            ("balanced", "Seimbang (M8+S7)"),
            ("aggressive", "Agresif (S5P+M10)"),
        )
        rx = card.x + 136
        rb_w = (card.w - 156 - 12) // 3
        for p_key, p_lbl in presets:
            self.buttons.append(
                UIButton(
                    action_id=f"rival_{p_key}",
                    rect=pygame.Rect(rx, y, rb_w, 26),
                    label=p_lbl,
                    active=(sim.rival_preset == p_key),
                    enabled=True,
                    accent=c["rival_car"],
                    font_key="ui_xxs",
                )
            )
            rx += rb_w + 6
        y += 34

        mode_txt = "Numerik (M6+M8)" if sim.mode_numerik else "Mode Santai"
        cfg_line = f"START: {sim.player.compound.upper()}  |  MESIN: {sim.player.engine_mode.upper()}  |  {mode_txt}"
        cs = self.text.render("mono_xs_b", cfg_line, c["accent_amber"])
        self.screen.blit(cs, (card.centerx - cs.get_width() // 2, y))

        start_btn = pygame.Rect(card.centerx - 130, card.bottom - 46, 260, 34)
        self.buttons.append(
            UIButton(
                action_id="start_race",
                rect=start_btn,
                label="[Space] MULAI BALAPAN",
                active=True,
                enabled=True,
                accent=c["accent_green"],
                font_key="ui_md_b",
                solid_when_active=True,
            )
        )

    def _draw_paused_overlay(self) -> None:
        c = config.COLORS
        self.screen.blit(self._dim_overlay, (0, 0))
        card = pygame.Rect(0, 0, 420, 232)
        card.center = (config.WINDOW_WIDTH // 2, config.WINDOW_HEIGHT // 2)
        pygame.draw.rect(self.screen, c["panel"], card, border_radius=8)
        pygame.draw.rect(self.screen, c["accent_racing"], (card.x, card.y, card.w, 3), border_radius=2)
        pygame.draw.rect(self.screen, c["panel_border"], card, width=1, border_radius=8)

        title = self.text.render("ui_title", "BALAPAN DIJEDA", c["text_primary"])
        self.screen.blit(title, (card.centerx - title.get_width() // 2, card.y + 22))

        self.buttons.append(
            UIButton(
                action_id="resume_race",
                rect=pygame.Rect(card.x + 36, card.y + 76, card.w - 72, 38),
                label="[Space] Lanjutkan Balapan",
                active=True,
                enabled=True,
                accent=c["accent_green"],
                font_key="ui_md_b",
                solid_when_active=True,
            )
        )
        self.buttons.append(
            UIButton(
                action_id="restart_race",
                rect=pygame.Rect(card.x + 36, card.y + 124, card.w - 72, 36),
                label="[R] Ulangi dari Awal",
                active=False,
                enabled=True,
                accent=c["accent_amber"],
                font_key="ui_sm_b",
            )
        )
        self.buttons.append(
            UIButton(
                action_id="quit_game",
                rect=pygame.Rect(card.x + 36, card.y + 170, card.w - 72, 36),
                label="[Esc] Keluar",
                active=False,
                enabled=True,
                accent=c["accent_red"],
                font_key="ui_sm_b",
            )
        )

    def _draw_postrace_overlay(
        self,
        sim: RaceSimulator,
        *,
        post_race_tab: int = 0,
        selected_lap_idx: int = 0,
    ) -> None:
        c = config.COLORS
        self.screen.blit(self._dim_overlay, (0, 0))
        res = sim.evaluate_result()

        card = pygame.Rect(0, 0, 760, 488)
        card.center = (config.WINDOW_WIDTH // 2, config.WINDOW_HEIGHT // 2)
        accent_col = c["accent_green"] if res.player_won else c["accent_racing"]
        pygame.draw.rect(self.screen, c["panel"], card, border_radius=8)
        pygame.draw.rect(self.screen, accent_col, (card.x, card.y, card.w, 4), border_radius=2)
        pygame.draw.rect(self.screen, c["panel_border"], card, width=1, border_radius=8)

        # Strip kotak-kotak finis kecil di kiri header
        for col_i in range(6):
            for row_i in range(2):
                sq = c["kerb_white"] if (col_i + row_i) % 2 == 0 else c["panel_recessed"]
                pygame.draw.rect(self.screen, sq, (card.x + 24 + col_i * 5, card.y + 22 + row_i * 5, 5, 5))

        y = card.y + 16
        headline = "KLASIFIKASI AKHIR — MENANG" if res.player_won else "KLASIFIKASI AKHIR — KALAH / GAGAL"
        hl = self.text.render("ui_title", headline, accent_col)
        self.screen.blit(hl, (card.centerx - hl.get_width() // 2, y))
        y += 36

        rs = self.text.render("ui_sm", res.reason, c["text_primary"])
        self.screen.blit(rs, (card.centerx - rs.get_width() // 2, y))
        y += 30

        # Tab switcher: [Tab] Ringkasan | Rincian Numerik (Modul 6 & 8)
        tab_w = (card.w - 56 - 10) // 2
        self.buttons.append(
            UIButton(
                action_id="post_tab_summary",
                rect=pygame.Rect(card.x + 28, y, tab_w, 32),
                label="[Tab] Ringkasan Klasifikasi",
                active=(post_race_tab == 0),
                enabled=True,
                accent=c["accent_racing"],
                font_key="ui_sm_b",
            )
        )
        self.buttons.append(
            UIButton(
                action_id="post_tab_math",
                rect=pygame.Rect(card.x + 28 + tab_w + 10, y, tab_w, 32),
                label="[Tab] Rincian Numerik (M6 & M8)",
                active=(post_race_tab == 1),
                enabled=True,
                accent=c["accent_cyan"],
                font_key="ui_sm_b",
            )
        )
        y += 42

        body = pygame.Rect(card.x + 28, y, card.w - 56, 294)
        pygame.draw.rect(self.screen, c["panel_recessed"], body, border_radius=6)

        if post_race_tab == 0:
            self._draw_postrace_summary_tab(body, sim, res)
        else:
            self._draw_postrace_math_tab(body, sim, selected_lap_idx)

        # Tombol aksi bawah
        by = card.bottom - 52
        self.buttons.append(
            UIButton(
                action_id="restart_race",
                rect=pygame.Rect(card.x + 28, by, 214, 36),
                label="[R] Balapan Lagi",
                active=True,
                enabled=True,
                accent=c["accent_green"],
                font_key="ui_sm_b",
                solid_when_active=True,
            )
        )
        self.buttons.append(
            UIButton(
                action_id="switch_mode_restart",
                rect=pygame.Rect(card.x + 254, by, 294, 36),
                label="[M] Ganti Mode & Ulangi",
                active=False,
                enabled=True,
                accent=c["accent_cyan"],
                font_key="ui_sm_b",
            )
        )
        self.buttons.append(
            UIButton(
                action_id="quit_game",
                rect=pygame.Rect(card.x + 560, by, 172, 36),
                label="[Esc] Keluar",
                active=False,
                enabled=True,
                accent=c["accent_red"],
                font_key="ui_sm_b",
            )
        )

    def _draw_postrace_summary_tab(self, body: pygame.Rect, sim: RaceSimulator, res: object) -> None:
        c = config.COLORS
        mode_str = "Numerik (Modul 6 + Modul 8)" if sim.mode_numerik else "Mode Santai (0 Penalti)"
        gap_sign = "+" if res.time_gap_s > 0.0 else ""
        comp_str = ", ".join(res.used_compounds) + (
            "  [OK >= 2]" if res.compound_rule_met else "  [MELANGGAR < 2]"
        )
        rival_lbl = {
            "conservative": "Konservatif (Hard 15 lap)",
            "balanced": "Seimbang (Med 8 + Soft 7)",
            "aggressive": "Agresif (Soft 5 Push + Med 10)",
        }.get(sim.rival_preset, sim.rival_preset)

        rows = [
            ("Mode Simulasi", mode_str, c["accent_cyan"]),
            ("Strategi Rival AI", rival_lbl, c["text_secondary"]),
            ("Total Waktu Pemain", f"{res.player_time_s:.2f} s", c["text_primary"]),
            ("Total Waktu Rival AI", f"{res.rival_time_s:.2f} s", c["text_primary"]),
            (
                "Selisih (Pemain - Rival)",
                f"{gap_sign}{res.time_gap_s:.2f} s",
                c["accent_green"] if res.time_gap_s < 0.0 else c["accent_red"],
            ),
            (
                "Kompon Terpakai",
                comp_str,
                c["accent_green"] if res.compound_rule_met else c["accent_red"],
            ),
            (
                "Pit Stop & Pecah Ban",
                f"Pit: {getattr(res, 'player_pit_stops', 0)}x   |   Pecah Pemain: {res.player_punctures}x   |   AI: {res.rival_punctures}x",
                c["accent_amber"] if res.player_punctures > 0 else c["text_secondary"],
            ),
        ]
        ry = body.y + 16
        for idx, (lbl, val, col) in enumerate(rows):
            if idx > 0:
                pygame.draw.line(
                    self.screen, c["panel_divider"], (body.x + 16, ry - 7), (body.right - 16, ry - 7), 1
                )
            self.screen.blit(self.text.render("ui_sm", lbl, c["text_secondary"]), (body.x + 18, ry))
            vs = self.text.render("mono_sm_b", val, col)
            self.screen.blit(vs, (body.right - vs.get_width() - 18, ry))
            ry += 38

    def _draw_postrace_math_tab(
        self,
        body: pygame.Rect,
        sim: RaceSimulator,
        selected_lap_idx: int,
    ) -> None:
        c = config.COLORS
        hist = sim.player.history
        if not hist:
            return

        sel_idx = max(0, min(len(hist) - 1, selected_lap_idx))
        rec = hist[sel_idx]

        # Kolom kiri: daftar 15 lap (klik atau panah Atas/Bawah)
        list_w = 198
        pygame.draw.line(
            self.screen, c["panel_divider"], (body.x + list_w, body.y + 8), (body.x + list_w, body.bottom - 8), 1
        )
        hdr_l = self.text.render("ui_xxs", "PILIH LAP [ATAS/BAWAH]", c["text_muted"])
        self.screen.blit(hdr_l, (body.x + 12, body.y + 8))

        row_h = 16
        ly = body.y + 24
        for idx, item in enumerate(hist[:15]):
            comp_spec = config.COMPOUNDS[item.compound]
            r_rect = pygame.Rect(body.x + 8, ly, list_w - 16, row_h)
            tag_flag = " !" if item.puncture else (" P" if item.pit_s > 0.0 else "")
            self.buttons.append(
                UIButton(
                    action_id=f"select_lap_{idx}",
                    rect=r_rect,
                    label=f"L{item.lap:02d} [{comp_spec.code}] {item.lap_time_s:5.2f}s{tag_flag}",
                    active=(idx == sel_idx),
                    enabled=True,
                    accent=comp_spec.color_rgb,
                    font_key="mono_xxs",
                )
            )
            ly += row_h + 1

        # Kolom kanan: jejak perhitungan Modul 6 & Modul 8 untuk lap terpilih
        rx = body.x + list_w + 16
        rw = body.right - rx - 14
        ry = body.y + 10
        comp_spec = config.COMPOUNDS[rec.compound]
        mode_spec = config.ENGINE_MODES[rec.engine_mode]

        title = (
            f"LAP {rec.lap:02d}  ·  {rec.compound.upper()} (c_k={comp_spec.c_k:.1f})  ·  "
            f"{rec.engine_mode.upper()} (m_e={mode_spec.m_e:.2f})  ·  u = {rec.tire_age} lap"
        )
        self.screen.blit(self.text.render("mono_xs_b", title, comp_spec.color_rgb), (rx, ry))
        ry += 24

        # Blok Modul 6
        self.screen.blit(
            self.text.render("ui_xxs", "MODUL 6 — BEDA TENGAH (CENTRAL DIFFERENCE, h = 0.5 lap)", c["accent_cyan"]),
            (rx, ry),
        )
        ry += 18
        m6_lines = [
            f"W(u) = {rec.wear_pct:6.3f}%   |   W(u-h) = {rec.wear_minus_h:6.3f}%   |   W(u+h) = {rec.wear_plus_h:6.3f}%",
            f"r    = ({rec.wear_plus_h:.3f} - {rec.wear_minus_h:.3f}) / (2 * {sim.h:.1f}) = {rec.wear_rate:.4f} %/lap",
            f"W'(u) eksak = {rec.exact_rate:.4f} %/lap   |   Galat |r - W'| = {rec.abs_error_rate:.6f} %/lap",
        ]
        for line in m6_lines:
            self.screen.blit(self.text.render("mono_xxs", line, c["text_primary"]), (rx, ry))
            ry += 18

        ry += 6
        pygame.draw.line(self.screen, c["panel_divider"], (rx, ry), (rx + rw, ry), 1)
        ry += 8

        # Blok Modul 8
        self.screen.blit(
            self.text.render("ui_xxs", "MODUL 8 — INTERPOLASI POLINOMIAL LAGRANGE (4 TITIK)", c["accent_amber"]),
            (rx, ry),
        )
        ry += 18
        if sim.mode_numerik and rec.lagrange_weights:
            w_str = ", ".join(f"{w:+.4f}" for w in rec.lagrange_weights)
            m8_lines = [
                f"r_clamp = clamp({rec.wear_rate:.3f}, 2.0, 14.0) = {rec.clamped_rate:.4f} %/lap",
                f"Bobot L_i = [{w_str}]",
                f"Delta t(r) = sum(dt_i * L_i) = +{rec.penalty_s:.5f} s",
            ]
        else:
            m8_lines = [
                "Mode Santai aktif -> penalti degradasi ban dinonaktifkan.",
                "Delta t(r) = +0.00000 s",
            ]
        for line in m8_lines:
            self.screen.blit(self.text.render("mono_xxs", line, c["text_primary"]), (rx, ry))
            ry += 18

        ry += 6
        pygame.draw.line(self.screen, c["panel_divider"], (rx, ry), (rx + rw, ry), 1)
        ry += 8

        # Total Waktu Lap
        pit_note = f" + Pit {rec.pit_s:.1f}s" if rec.pit_s > 0.0 else ""
        total_line = (
            f"T_lap = {rec.base_lap_time_s:.1f} + ({rec.engine_delta_s:+.1f}) + {rec.penalty_s:.3f}"
            f" = {rec.lap_time_s:.2f} s{pit_note}"
        )
        self.screen.blit(self.text.render("mono_xs_b", total_line, c["accent_green"]), (rx, ry))
        ry += 20
        cum_line = f"Waktu Kumulatif s.d. Lap {rec.lap:02d}: {rec.cumulative_time_s:.2f} s"
        if rec.puncture:
            cum_line += "   [PECAH BAN — PIT DARURAT +25.0s]"
        self.screen.blit(
            self.text.render("mono_xxs", cum_line, c["accent_red"] if rec.puncture else c["text_secondary"]),
            (rx, ry),
        )

    def _draw_main_menu(self) -> None:
        """Layar Main Menu F1 Carbon Pit-Wall dengan 2 tombol utama: Start & About."""
        c = config.COLORS
        w, h = config.WINDOW_SIZE

        # Siluet asli Sirkuit Nusantara 2.5D di sisi kanan + scrim karbon asimetris
        self.screen.blit(self._track_surface, (424, 138))
        self.screen.blit(self._track_overpass, (424, 138))
        self.screen.blit(self._menu_scrim, (0, 0))

        # Garis aksen F1 vertikal di tepi kiri layar & garis rambut horizontal atas/bawah
        pygame.draw.rect(self.screen, c["accent_racing"], (0, 0, 5, h))
        pygame.draw.line(self.screen, c["panel_divider"], (76, 84), (w - 56, 84), 1)
        pygame.draw.line(self.screen, c["panel_divider"], (76, h - 68), (w - 56, h - 68), 1)

        # Strip bendera kotak-kotak finis mikro di pojok kiri atas
        for col_i in range(8):
            for row_i in range(2):
                sq = c["kerb_white"] if (col_i + row_i) % 2 == 0 else c["panel_recessed"]
                pygame.draw.rect(self.screen, sq, (76 + col_i * 6, 46 + row_i * 6, 6, 6))
        top_tag = self.text.render(
            "mono_xxs", "25TI3101  ·  KOMPUTASI NUMERIK (PRAKTIKUM)", c["text_muted"]
        )
        self.screen.blit(top_tag, (136, 45))

        # Blok Hero Judul (roman bold tegas, tanpa miring)
        x0 = 76
        title = self.text.render("ui_hero", config.GAME_TITLE.upper(), c["text_primary"])
        self.screen.blit(title, (x0, 178))
        pygame.draw.rect(self.screen, c["accent_racing"], (x0, 238, 72, 4), border_radius=1)

        sub1 = self.text.render("ui_md", "Simulasi Strategi Pit Formula 1", c["text_secondary"])
        self.screen.blit(sub1, (x0, 258))
        sub2 = self.text.render(
            "mono_xs",
            f"{config.CIRCUIT_NAME}  ·  {config.TOTAL_LAPS} Lap  ·  2 Modul Numerik",
            c["text_muted"],
        )
        self.screen.blit(sub2, (x0, 286))

        # Tepat 2 tombol utama: 1. Start, 2. About
        btn_w = 304
        self.buttons.append(
            UIButton(
                action_id="menu_start",
                rect=pygame.Rect(x0, 354, btn_w, 50),
                label="[Enter]   START",
                active=True,
                enabled=True,
                accent=c["accent_racing"],
                font_key="ui_md_b",
                solid_when_active=True,
            )
        )
        self.buttons.append(
            UIButton(
                action_id="menu_about",
                rect=pygame.Rect(x0, 418, btn_w, 46),
                label="[A]   ABOUT",
                active=False,
                enabled=True,
                accent=c["text_secondary"],
                font_key="ui_md_b",
            )
        )

        # Colophon bawah ringkas (fakta asli proyek)
        footer_l = self.text.render(
            "mono_xxs",
            "MODUL 6 BEDA TENGAH   ·   MODUL 8 INTERPOLASI LAGRANGE",
            c["text_muted"],
        )
        self.screen.blit(footer_l, (x0, h - 46))
        footer_r = self.text.render("mono_xxs", "[Esc] Keluar", c["text_muted"])
        self.screen.blit(footer_r, (w - 56 - footer_r.get_width(), h - 46))

    def _draw_about_screen(self) -> None:
        """Layar About ringkas bergaya Carbon Pit-Wall tanpa card-in-card."""
        c = config.COLORS
        w, h = config.WINDOW_SIZE

        self.screen.blit(self._track_surface, (424, 138))
        self.screen.blit(self._dim_overlay, (0, 0))
        pygame.draw.rect(self.screen, c["accent_racing"], (0, 0, 5, h))

        card = pygame.Rect(0, 0, 780, 492)
        card.center = (w // 2, h // 2)
        pygame.draw.rect(self.screen, c["panel"], card, border_radius=8)
        pygame.draw.rect(self.screen, c["accent_racing"], (card.x, card.y, card.w, 4), border_radius=2)
        pygame.draw.rect(self.screen, c["panel_border"], card, width=1, border_radius=8)

        x = card.x + 32
        rw = card.w - 64
        y = card.y + 24

        # Header
        self.screen.blit(
            self.text.render("ui_title", f"ABOUT  ·  {config.GAME_TITLE.upper()}", c["text_primary"]),
            (x, y),
        )
        y += 36
        self.screen.blit(
            self.text.render(
                "ui_sm",
                "Tugas Besar 25TI3101 — Komputasi Numerik (Praktikum) · D-4 Teknik Informatika, JTK POLBAN",
                c["accent_racing"],
            ),
            (x, y),
        )
        y += 30
        pygame.draw.line(self.screen, c["panel_divider"], (x, y), (x + rw, y), 1)
        y += 16

        # Identitas pengembang
        self.screen.blit(self.text.render("ui_xxs", "IDENTITAS PROYEK", c["text_muted"]), (x, y))
        y += 20
        self.screen.blit(
            self.text.render(
                "ui_sm",
                "Pengembang: Mario Julius Christianto (NIM 241524014 · Kelas 3A-TI4)",
                c["text_primary"],
            ),
            (x, y),
        )
        y += 24
        self.screen.blit(
            self.text.render(
                "ui_xs",
                "Simulasi strategi pit Formula 1 2D (15 lap, Sirkuit Nusantara) — kalahkan Rival AI dengan >= 2 kompon ban.",
                c["text_secondary"],
            ),
            (x, y),
        )
        y += 28
        pygame.draw.line(self.screen, c["panel_divider"], (x, y), (x + rw, y), 1)
        y += 16

        # Dua modul komputasi numerik
        self.screen.blit(
            self.text.render("ui_xxs", "METODE KOMPUTASI NUMERIK (SOLVERS/NUMERIK.PY)", c["text_muted"]),
            (x, y),
        )
        y += 22
        self.screen.blit(
            self.text.render("mono_xs_b", "MODUL 6 — Beda Tengah (Central Difference, h = 0.5 lap)", c["accent_cyan"]),
            (x, y),
        )
        y += 19
        self.screen.blit(
            self.text.render(
                "ui_xs",
                "Menghitung laju keausan ban sesaat r ~= (W(u+h) - W(u-h)) / (2h) berorde O(h^2).",
                c["text_secondary"],
            ),
            (x, y),
        )
        y += 26
        self.screen.blit(
            self.text.render("mono_xs_b", "MODUL 8 — Interpolasi Polinomial Lagrange (4 Titik Kalibrasi)", c["accent_amber"]),
            (x, y),
        )
        y += 19
        self.screen.blit(
            self.text.render(
                "ui_xs",
                "Mengonversi laju keausan r pada [2, 14] %/lap menjadi penalti waktu lap Delta t(r) (efek tire cliff).",
                c["text_secondary"],
            ),
            (x, y),
        )
        y += 28
        pygame.draw.line(self.screen, c["panel_divider"], (x, y), (x + rw, y), 1)
        y += 16

        # Kontrol ringkas
        self.screen.blit(self.text.render("ui_xxs", "KONTROL UTAMA", c["text_muted"]), (x, y))
        y += 20
        for line in (
            "[Space] Mulai / Pause    ·    [1/2/3] Mesin Eco / Normal / Push    ·    [Q/W/E] Kompon S / M / H",
            "[B] Box This Lap (+20.0s)    ·    [F] Animasi 1x / 4x    ·    [M] Mode Numerik / Santai",
        ):
            self.screen.blit(self.text.render("mono_xs", line, c["text_primary"]), (x, y))
            y += 20

        # Tombol kembali
        self.buttons.append(
            UIButton(
                action_id="menu_back",
                rect=pygame.Rect(card.centerx - 124, card.bottom - 54, 248, 38),
                label="[Esc] KEMBALI KE MENU",
                active=True,
                enabled=True,
                accent=c["accent_racing"],
                font_key="ui_sm_b",
                solid_when_active=True,
            )
        )

    def _draw_status_toast(self, message: str) -> None:
        c = config.COLORS
        surf = self.text.render("ui_sm_b", message, c["text_primary"])
        rect = pygame.Rect(0, 0, surf.get_width() + 30, 32)
        rect.midbottom = (self._track_rect.centerx, self._track_rect.bottom - 12)
        pygame.draw.rect(self.screen, c["toast_bg"], rect, border_radius=5)
        pygame.draw.rect(self.screen, c["accent_amber"], (rect.x, rect.y, 4, rect.h), border_radius=2)
        pygame.draw.rect(self.screen, c["panel_border"], rect, width=1, border_radius=5)
        self.screen.blit(surf, (rect.x + 16, rect.y + 6))

    # ------------------------------------------------------------------
    # Utilitas Panel & Tombol Taktil (Hairline 1px + Bottom Indicator)
    # ------------------------------------------------------------------
    def _draw_panel_box(self, rect: pygame.Rect, title: str) -> None:
        c = config.COLORS
        pygame.draw.rect(self.screen, c["panel"], rect, border_radius=6)
        pygame.draw.rect(self.screen, c["panel_border"], rect, width=1, border_radius=6)
        hdr = self.text.render("ui_xs_b", title, c["text_secondary"])
        self.screen.blit(hdr, (rect.x + 14, rect.y + 10))
        pygame.draw.line(
            self.screen, c["panel_divider"], (rect.x + 12, rect.y + 32), (rect.right - 12, rect.y + 32), 1
        )

    def _draw_button(self, btn: UIButton, *, hovered: bool) -> None:
        c = config.COLORS
        if not btn.enabled:
            bg = c["button_disabled_bg"]
            border = c["button_disabled_border"]
            txt_col = c["text_muted"]
        elif btn.active and btn.solid_when_active:
            bg = btn.accent
            border = btn.accent
            txt_col = c["text_primary"] if btn.accent == c["accent_racing"] else c["text_dark"]
        elif btn.active:
            bg = c["button_active"]
            border = c["panel_border"]
            txt_col = c["text_primary"]
        elif hovered:
            bg = c["button_hover"]
            border = c["text_muted"]
            txt_col = c["text_primary"]
        else:
            bg = c["button_bg"]
            border = c["panel_border"]
            txt_col = c["text_primary"]

        pygame.draw.rect(self.screen, bg, btn.rect, border_radius=5)
        pygame.draw.rect(self.screen, border, btn.rect, width=1, border_radius=5)

        # Strip indikator aktif taktil di sisi bawah tombol (bukan bingkai neon keliling)
        if btn.enabled and btn.active and not btn.solid_when_active:
            bar = pygame.Rect(btn.rect.x + 6, btn.rect.bottom - 3, btn.rect.w - 12, 3)
            pygame.draw.rect(self.screen, btn.accent, bar, border_radius=1)

        lbl = self.text.render(btn.font_key, btn.label, txt_col)
        if btn.sublabel:
            sub_col = c["text_secondary"] if btn.enabled else c["text_muted"]
            sub = self.text.render("ui_micro", btn.sublabel, sub_col)
            top_y = btn.rect.y + 4
            if btn.dot_color is not None:
                dot_col = btn.dot_color if btn.enabled else c["text_muted"]
                total_w = 10 + 4 + lbl.get_width()
                sx = btn.rect.centerx - total_w // 2
                pygame.draw.circle(self.screen, dot_col, (sx + 4, top_y + lbl.get_height() // 2), 4)
                self.screen.blit(lbl, (sx + 12, top_y))
            else:
                self.screen.blit(lbl, (btn.rect.centerx - lbl.get_width() // 2, top_y))
            self.screen.blit(sub, (btn.rect.centerx - sub.get_width() // 2, top_y + lbl.get_height() - 1))
        elif btn.dot_color is not None:
            dot_col = btn.dot_color if btn.enabled else c["text_muted"]
            total_w = 10 + 6 + lbl.get_width()
            sx = btn.rect.centerx - total_w // 2
            pygame.draw.circle(self.screen, dot_col, (sx + 4, btn.rect.centery), 4)
            self.screen.blit(lbl, (sx + 14, btn.rect.centery - lbl.get_height() // 2))
        else:
            self.screen.blit(
                lbl,
                (
                    btn.rect.centerx - lbl.get_width() // 2,
                    btn.rect.centery - lbl.get_height() // 2,
                ),
            )
