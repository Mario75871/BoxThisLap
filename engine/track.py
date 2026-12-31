"""Geometri lintasan 2D top-down Sirkuit Nusantara, gravel trap, sektor, dan jalur pit lane.

Menggunakan Catmull-Rom spline tertutup yang di-precompute sekali saat inisialisasi
menjadi segmen panjang busur seragam (~360 titik) sehingga pengambilan posisi dan
arah hadap mobil (baik di trek utama maupun saat masuk/keluar pit lane) berjalan
dalam waktu konstan O(1).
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


def _sample_polyline_uniform(
    pts: list[pygame.Vector2],
    sample_count: int,
) -> tuple[list[pygame.Vector2], list[float]]:
    """Memecah polyline terbuka menjadi titik-titik berjarak seragam beserta heading."""
    cum_len: list[float] = [0.0]
    total = 0.0
    for i in range(len(pts) - 1):
        total += pts[i].distance_to(pts[i + 1])
        cum_len.append(total)

    if total <= 1e-9:
        return [pts[0].copy() for _ in range(sample_count)], [0.0] * sample_count

    uniform: list[pygame.Vector2] = []
    cursor = 0
    for k in range(sample_count):
        target = (k / max(1, sample_count - 1)) * total
        while cursor + 1 < len(pts) - 1 and cum_len[cursor + 1] < target:
            cursor += 1
        span = cum_len[cursor + 1] - cum_len[cursor]
        alpha = (target - cum_len[cursor]) / span if span > 1e-9 else 0.0
        uniform.append(pts[cursor].lerp(pts[cursor + 1], alpha))

    headings: list[float] = []
    n = len(uniform)
    for i in range(n):
        a = uniform[max(0, i - 1)]
        b = uniform[min(n - 1, i + 1)]
        vec = b - a
        headings.append(math.atan2(vec.y, vec.x) if vec.length_squared() > 0 else 0.0)
    return uniform, headings


class CircuitTrack:
    """Lintasan tertutup 2D Sirkuit Nusantara dalam koordinat lokal panel trek."""

    # Titik kontrol Sirkuit Nusantara dalam koordinat lokal panel (840 x 444).
    # Garis start/finish berada di lurus bawah menuju kanan (+x), arah berlawanan jarum jam.
    CONTROL_POINTS: tuple[tuple[float, float], ...] = (
        (430.0, 366.0),  # Garis Start / Finish (lurus utama bawah)
        (615.0, 366.0),  # Akhir lurus utama
        (735.0, 342.0),  # Tikungan 1 (masuk)
        (764.0, 252.0),  # Tikungan 1 (puncak luar kanan)
        (718.0, 152.0),  # Tikungan 2 (menuju utara)
        (612.0, 114.0),  # Tikungan 3 (sweeper kanan atas)
        (515.0, 170.0),  # Tikungan 4 (apex dalam tengah)
        (415.0, 108.0),  # Tikungan 5 (punggung atas)
        (278.0, 100.0),  # Lurus belakang atas
        (154.0, 134.0),  # Tikungan 6 (kiri atas)
        (98.0, 212.0),   # Tikungan 7 (hairpin kiri)
        (146.0, 278.0),  # Tikungan 8 (chicane kiri bawah)
        (114.0, 344.0),  # Tikungan 9 (tikungan akhir)
        (198.0, 368.0),  # Keluar tikungan akhir ke lurus utama
        (312.0, 366.0),  # Awal lurus utama
    )

    # Jalur pit lane di sisi dalam lurus utama (masuk dari kiri -> Pit Box -> keluar kanan)
    PIT_LANE_POINTS: tuple[tuple[float, float], ...] = (
        (218.0, 366.0),
        (262.0, 336.0),
        (312.0, 316.0),
        (430.0, 316.0),  # Pit Box tepat sejajar garis Start/Finish
        (548.0, 316.0),
        (596.0, 336.0),
        (638.0, 365.0),
    )

    # Segmen kerb merah-putih di tikungan
    KERB_SEGMENTS: tuple[tuple[float, float], ...] = (
        (0.08, 0.17),
        (0.24, 0.34),
        (0.42, 0.50),
        (0.62, 0.72),
        (0.80, 0.90),
    )

    # Zona gravel trap di sisi luar tikungan pengereman berat: (start_f, end_f, side, depth)
    # Catatan normal: (-t.y, t.x) mengarah ke SISI LUAR sirkuit berlawanan jarum jam (+1.0 = luar)
    GRAVEL_ZONES: tuple[tuple[float, float, float, float], ...] = (
        (0.11, 0.21, 1.0, 22.0),  # Luar T1–T2 kanan
        (0.26, 0.35, 1.0, 20.0),  # Luar T3 kanan atas
        (0.64, 0.74, 1.0, 22.0),  # Luar T7 hairpin kiri
        (0.81, 0.88, 1.0, 18.0),  # Luar T9 tikungan akhir
    )

    # Batas sektor balap (progres 0..1)
    SECTOR_SPLITS: tuple[float, float, float] = (0.0, 0.34, 0.67)

    # Label tikungan (nama, progres lintasan, offset normal piksel; + = luar, - = dalam)
    TURN_MARKERS: tuple[tuple[str, float, float], ...] = (
        ("T1", 0.145, 36.0),
        ("T2", 0.225, -30.0),
        ("T3", 0.300, 34.0),
        ("T4", 0.395, -34.0),
        ("T5", 0.475, 32.0),
        ("T6", 0.615, 34.0),
        ("T7", 0.690, 38.0),
        ("T8", 0.765, -32.0),
        ("T9", 0.845, 34.0),
    )

    # Properti Miniatur 2.5D Diorama (koordinat lokal panel 840 x 444, bebas tumpang tindih trek/HUD)
    BRIDGE_PROGRESS: float = 0.54

    # Segmen dinding ban (start_f, end_f, side; +1.0 = sisi luar, -1.0 = sisi dalam)
    TIRE_WALL_SEGMENTS: tuple[tuple[float, float, float], ...] = (
        (0.09, 0.21, 1.0),
        (0.25, 0.35, 1.0),
        (0.63, 0.74, 1.0),
        (0.80, 0.89, 1.0),
        (0.37, 0.43, -1.0),
    )

    # Pohon pinus 2.5D berlapis: (x, y, radius)
    PINE_TREES: tuple[tuple[float, float, float], ...] = (
        # Rumpun infield kiri & tengah
        (210.0, 182.0, 13.0),
        (234.0, 198.0, 11.0),
        (198.0, 214.0, 10.0),
        (332.0, 186.0, 12.0),
        (356.0, 172.0, 9.0),
        # Rumpun infield kanan
        (596.0, 210.0, 13.0),
        (622.0, 224.0, 11.0),
        (648.0, 206.0, 10.0),
        (542.0, 222.0, 9.0),
        # Sudut luar kiri, atas, & kanan
        (42.0, 122.0, 12.0),
        (30.0, 152.0, 9.0),
        (34.0, 268.0, 12.0),
        (46.0, 368.0, 11.0),
        (422.0, 48.0, 10.0),
        (490.0, 54.0, 11.0),
        (796.0, 118.0, 11.0),
        (794.0, 344.0, 12.0),
        (772.0, 398.0, 10.0),
    )

    # Batu taman 2.5D: (x, y, radius)
    BOULDERS: tuple[tuple[float, float, float], ...] = (
        (254.0, 182.0, 7.0),
        (612.0, 194.0, 7.0),
        (56.0, 304.0, 7.0),
        (790.0, 314.0, 6.0),
        (456.0, 196.0, 6.0),
    )

    # Tribun penonton beratap putih: (x, y, w, h, orientation)
    GRANDSTANDS: tuple[tuple[int, int, int, int, str], ...] = (
        (206, 404, 126, 26, "horizontal_north"),
        (520, 404, 126, 26, "horizontal_north"),
        (798, 174, 26, 114, "vertical_west"),
    )

    # Papan sponsor miniatur: (x, y, label, accent_key)
    BILLBOARDS: tuple[tuple[int, int, str, str], ...] = (
        (162, 66, "M6", "accent_cyan"),
        (548, 60, "M8", "accent_amber"),
        (680, 404, "F1", "accent_racing"),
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

        # Precompute jalur pit masuk (entry -> pit box) dan pit keluar (pit box -> exit)
        self.pit_points: list[pygame.Vector2] = [
            pygame.Vector2(x, y) for x, y in self.PIT_LANE_POINTS
        ]
        self.pit_box_pos: pygame.Vector2 = pygame.Vector2(430.0, 316.0)
        self.pit_box_heading: float = 0.0

        self._pit_entry_pts, self._pit_entry_heads = _sample_polyline_uniform(
            self.pit_points[:4], 48
        )
        self._pit_exit_pts, self._pit_exit_heads = _sample_polyline_uniform(
            self.pit_points[3:], 48
        )

        # Hitung progres lintasan utama yang paling dekat dengan titik masuk & keluar pit
        self.pit_entry_start_progress: float = self._nearest_progress(self.pit_points[0])
        self.pit_exit_end_progress: float = self._nearest_progress(self.pit_points[-1])

        self.start_pos: pygame.Vector2 = self.points[0].copy()
        self.start_normal: pygame.Vector2 = self.normals[0].copy()
        self.start_tangent: pygame.Vector2 = self.tangents[0].copy()

    def _nearest_progress(self, target: pygame.Vector2) -> float:
        """Mencari nilai progres [0, 1) terdekat pada lintasan utama dari satu titik."""
        best_idx = 0
        best_d2 = float("inf")
        for idx, pt in enumerate(self.points):
            d2 = pt.distance_squared_to(target)
            if d2 < best_d2:
                best_d2 = d2
                best_idx = idx
        return best_idx / self.sample_count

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

    def build_gravel_polygon(
        self,
        start_f: float,
        end_f: float,
        side: float,
        depth: float,
    ) -> list[tuple[float, float]]:
        """Membangun poligon gravel trap yang mengikuti kontur tikungan secara mulus."""
        n = self.sample_count
        i0 = int(start_f * n)
        i1 = int(end_f * n)
        inner_offset = self.track_width * 0.5 + 7.0
        inner_pts: list[tuple[float, float]] = []
        outer_pts: list[tuple[float, float]] = []

        span = max(1, i1 - i0)
        for step_idx in range(i0, i1 + 1):
            idx = step_idx % n
            t = (step_idx - i0) / span
            # Profil lengkung sinus agar ujung gravel trap meruncing alami
            taper = math.sin(t * math.pi)
            p = self.points[idx]
            nrm = self.normals[idx]
            p_in = p + nrm * (side * inner_offset)
            p_out = p + nrm * (side * (inner_offset + depth * taper))
            inner_pts.append((p_in.x, p_in.y))
            outer_pts.append((p_out.x, p_out.y))

        outer_pts.reverse()
        return inner_pts + outer_pts

    def sample_position_and_heading(
        self,
        progress: float,
        *,
        lane_offset: float = 0.0,
        world_space: bool = True,
    ) -> tuple[pygame.Vector2, float]:
        """Mengambil posisi (Vector2) dan sudut hadap (radian) dalam O(1)."""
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

    def sample_pit_entry_pose(
        self,
        t: float,
        *,
        world_space: bool = True,
    ) -> tuple[pygame.Vector2, float]:
        """Mengambil posisi & arah hadap mobil saat melaju masuk jalur pit (t in [0, 1])."""
        return self._sample_open_path(
            self._pit_entry_pts, self._pit_entry_heads, t, world_space=world_space
        )

    def sample_pit_exit_pose(
        self,
        t: float,
        *,
        world_space: bool = True,
    ) -> tuple[pygame.Vector2, float]:
        """Mengambil posisi & arah hadap mobil saat melaju keluar jalur pit (t in [0, 1])."""
        return self._sample_open_path(
            self._pit_exit_pts, self._pit_exit_heads, t, world_space=world_space
        )

    def _sample_open_path(
        self,
        pts: list[pygame.Vector2],
        heads: list[float],
        t: float,
        *,
        world_space: bool,
    ) -> tuple[pygame.Vector2, float]:
        clamped = max(0.0, min(1.0, t))
        last = len(pts) - 1
        scaled = clamped * last
        idx0 = min(last, int(scaled))
        idx1 = min(last, idx0 + 1)
        alpha = scaled - idx0

        pos = pts[idx0].lerp(pts[idx1], alpha)
        h0 = heads[idx0]
        h1 = heads[idx1]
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
        """Mengembalikan posisi & arah hadap mobil saat berhenti di pit box."""
        pos = pygame.Vector2(self.pit_box_pos.x, self.pit_box_pos.y + lane_offset)
        if world_space:
            pos.x += self.panel_rect.x
            pos.y += self.panel_rect.y
        return pos, self.pit_box_heading
