"""Geometri lintasan 2D top-down Sirkuit Nusantara dan jalur pit lane.

Menggunakan Catmull-Rom spline tertutup yang di-precompute sekali saat inisialisasi
menjadi segmen panjang busur seragam (~360 titik) sehingga pengambilan posisi dan
arah hadap mobil tiap frame berjalan dalam waktu konstan O(1).
"""

from __future__ import annotations

import math

import pygame


def _catmull_rom(
    p0: pygame.Vector2,
    p1: pygame.Vector2,
    p2: pygame.Vector2,
    p3: pygame.Vector2,
    t: float,
) -> pygame.Vector2:
    """Evaluasi titik Catmull-Rom spline antara p1 dan p2 untuk t dalam [0, 1]."""
    t2 = t * t
    t3 = t2 * t
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
    )


class CircuitTrack:
    """Lintasan tertutup 2D Sirkuit Nusantara dalam koordinat lokal panel trek."""

    # Titik kontrol Sirkuit Nusantara dalam koordinat lokal panel (840 x 444).
    # Garis start/finish berada di lurus bawah menuju kanan (+x).
    CONTROL_POINTS: tuple[tuple[float, float], ...] = (
        (430.0, 358.0),  # Garis Start / Finish (lurus utama bawah)
        (615.0, 358.0),  # Akhir lurus utama
        (735.0, 336.0),  # Tikungan 1 (masuk)
        (764.0, 248.0),  # Tikungan 1 (puncak luar kanan)
        (718.0, 150.0),  # Tikungan 2 (menuju utara)
        (612.0, 114.0),  # Tikungan 3 (chicane kanan atas)
        (515.0, 168.0),  # Tikungan 4 (apex dalam tengah)
        (415.0, 108.0),  # Tikungan 5 (punggung atas)
        (278.0, 100.0),  # Lurus belakang atas
        (154.0, 134.0),  # Tikungan 6 (kiri atas)
        (98.0, 210.0),   # Tikungan 7 (hairpin kiri)
        (146.0, 276.0),  # Tikungan 8 (chicane kiri bawah)
        (114.0, 338.0),  # Tikungan 9 (tikungan akhir)
        (198.0, 360.0),  # Keluar tikungan akhir ke lurus utama
        (312.0, 358.0),  # Awal lurus utama
    )

    # Jalur pit lane di sisi dalam lurus utama (y ~ 308)
    PIT_LANE_POINTS: tuple[tuple[float, float], ...] = (
        (215.0, 356.0),
        (258.0, 326.0),
        (308.0, 310.0),
        (430.0, 310.0),  # Pit Box
        (548.0, 310.0),
        (596.0, 326.0),
        (638.0, 355.0),
    )

    # Indeks sudut tikungan untuk pemasangan kerb merah-putih
    KERB_SEGMENTS: tuple[tuple[float, float], ...] = (
        (0.08, 0.17),
        (0.24, 0.34),
        (0.42, 0.50),
        (0.62, 0.72),
        (0.80, 0.90),
    )

    def __init__(
        self,
        panel_rect: tuple[int, int, int, int],
        *,
        sample_count: int = 360,
        track_width: int = 36,
    ) -> None:
        self.panel_rect = pygame.Rect(panel_rect)
        self.track_width = track_width
        self.sample_count = sample_count

        self.points: list[pygame.Vector2] = self._build_uniform_loop(sample_count)
        self.tangents: list[pygame.Vector2] = self._compute_tangents(self.points)
        self.normals: list[pygame.Vector2] = [
            pygame.Vector2(-t.y, t.x) for t in self.tangents
        ]
        self.headings: list[float] = [
            math.atan2(t.y, t.x) for t in self.tangents
        ]

        self.pit_points: list[pygame.Vector2] = [
            pygame.Vector2(x, y) for x, y in self.PIT_LANE_POINTS
        ]
        self.pit_box_pos: pygame.Vector2 = pygame.Vector2(430.0, 310.0)
        self.pit_box_heading: float = 0.0

        self.start_pos: pygame.Vector2 = self.points[0].copy()
        self.start_normal: pygame.Vector2 = self.normals[0].copy()
        self.start_tangent: pygame.Vector2 = self.tangents[0].copy()

    def _build_uniform_loop(self, sample_count: int) -> list[pygame.Vector2]:
        """Menghasilkan titik-titik lintasan tertutup dengan jarak busur seragam."""
        ctrl = [pygame.Vector2(x, y) for x, y in self.CONTROL_POINTS]
        n_ctrl = len(ctrl)
        sub_steps = 24
        dense: list[pygame.Vector2] = []

        for i in range(n_ctrl):
            p0 = ctrl[(i - 1) % n_ctrl]
            p1 = ctrl[i]
            p2 = ctrl[(i + 1) % n_ctrl]
            p3 = ctrl[(i + 2) % n_ctrl]
            for s in range(sub_steps):
                t = s / sub_steps
                dense.append(_catmull_rom(p0, p1, p2, p3, t))

        # Hitung panjang busur kumulatif untuk reparameterisasi seragam
        cum_len: list[float] = [0.0]
        total = 0.0
        n_dense = len(dense)
        for i in range(n_dense):
            seg_len = dense[i].distance_to(dense[(i + 1) % n_dense])
            total += seg_len
            cum_len.append(total)

        uniform: list[pygame.Vector2] = []
        cursor = 0
        for k in range(sample_count):
            target = (k / sample_count) * total
            while cursor + 1 < n_dense and cum_len[cursor + 1] < target:
                cursor += 1
            seg_start = cum_len[cursor]
            seg_end = cum_len[cursor + 1]
            span = seg_end - seg_start
            alpha = (target - seg_start) / span if span > 1e-9 else 0.0
            a = dense[cursor]
            b = dense[(cursor + 1) % n_dense]
            uniform.append(a.lerp(b, alpha))

        return uniform

    @staticmethod
    def _compute_tangents(points: list[pygame.Vector2]) -> list[pygame.Vector2]:
        """Menghitung vektor singgung satuan di setiap titik sampel."""
        n = len(points)
        tangents: list[pygame.Vector2] = []
        for i in range(n):
            prev_p = points[(i - 1) % n]
            next_p = points[(i + 1) % n]
            vec = next_p - prev_p
            if vec.length_squared() > 0.0:
                vec.normalize_ip()
            else:
                vec = pygame.Vector2(1.0, 0.0)
            tangents.append(vec)
        return tangents

    def sample_position_and_heading(
        self,
        progress: float,
        *,
        lane_offset: float = 0.0,
        world_space: bool = True,
    ) -> tuple[pygame.Vector2, float]:
        """Mengambil posisi (Vector2) dan sudut hadap (radian) dalam O(1).

        Args:
            progress: Progres lap dalam [0.0, 1.0), otomatis dibungkus modulo 1.
            lane_offset: Pergeseran lateral (piksel) agar dua mobil tidak bertumpuk.
            world_space: Jika True, koordinat digeser ke posisi panel di layar utama.
        """
        frac = progress % 1.0
        scaled = frac * self.sample_count
        idx0 = int(scaled) % self.sample_count
        idx1 = (idx0 + 1) % self.sample_count
        alpha = scaled - int(scaled)

        pos = self.points[idx0].lerp(self.points[idx1], alpha)
        normal = self.normals[idx0].lerp(self.normals[idx1], alpha)
        if normal.length_squared() > 0.0:
            normal.normalize_ip()
        pos = pos + normal * lane_offset

        # Interpolasi sudut terdekat (menghindari lompatan -pi/+pi)
        h0 = self.headings[idx0]
        h1 = self.headings[idx1]
        diff = (h1 - h0 + math.pi) % (2.0 * math.pi) - math.pi
        heading = h0 + diff * alpha

        if world_space:
            pos = pygame.Vector2(
                pos.x + self.panel_rect.x,
                pos.y + self.panel_rect.y,
            )
        return pos, heading

    def get_pit_box_pose(
        self,
        *,
        lane_offset: float = 0.0,
        world_space: bool = True,
    ) -> tuple[pygame.Vector2, float]:
        """Mengembalikan posisi & arah hadap mobil saat berada di pit box."""
        pos = pygame.Vector2(self.pit_box_pos.x, self.pit_box_pos.y + lane_offset)
        if world_space:
            pos.x += self.panel_rect.x
            pos.y += self.panel_rect.y
        return pos, self.pit_box_heading
