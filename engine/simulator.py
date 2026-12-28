"""Mesin simulasi balapan F1 15 lap (headless, deterministik) untuk Box This Lap.

Modul ini mengelola seluruh logika balapan tanpa bergantung pada ``pygame``:
- Evaluasi lap terkunci berbasis Modul 6 (Beda Tengah) & Modul 8 (Lagrange).
- Perbandingan Mode Numerik (2 modul) vs Mode Santai (tanpa penalti keausan).
- Manajemen stint, pit stop (+20,0 s), pecah ban / puncture (>= 100%, +25,0 s),
  aturan wajib minimal 2 kompon ban berbeda, dan Rival AI.
- Pembaruan waktu kontinu ``step(sim_dt)`` untuk animasi 1x/4x yang menghasilkan
  angka numerik 100% identik tanpa bergantung pada frame rate.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
import math

import config
from solvers.numerik import (
    bobot_lagrange,
    clamp_laju,
    keausan,
    laju_keausan,
    penalti_lagrange,
    turunan_eksak_keausan,
)


@dataclass(frozen=True)
class StintSpec:
    """Spesifikasi satu stint strategi balapan untuk simulasi batch atau AI."""

    compound: str
    laps: int
    engine_mode: str = config.DEFAULT_PLAYER_ENGINE_MODE

    def __post_init__(self) -> None:
        if self.compound not in config.COMPOUNDS:
            raise ValueError(f"Kompon tidak dikenal: {self.compound!r}.")
        if self.engine_mode not in config.ENGINE_MODES:
            raise ValueError(f"Mode mesin tidak dikenal: {self.engine_mode!r}.")
        if self.laps < 1:
            raise ValueError("Jumlah lap per stint harus minimal 1.")


@dataclass(frozen=True)
class LapRecord:
    """Catatan hasil numerik terkunci beserta jejak langkah perhitungan satu lap."""

    lap: int
    compound: str
    engine_mode: str
    tire_age: int
    wear_pct: float
    wear_rate: float
    penalty_s: float
    lap_time_s: float
    pit_s: float
    puncture: bool
    cumulative_time_s: float
    wear_minus_h: float = 0.0
    wear_plus_h: float = 0.0
    exact_rate: float = 0.0
    abs_error_rate: float = 0.0
    clamped_rate: float = 0.0
    lagrange_weights: tuple[float, ...] = ()
    base_lap_time_s: float = 0.0
    engine_delta_s: float = 0.0

    @property
    def total_lap_time_s(self) -> float:
        """Total waktu lap termasuk waktu pit stop atau pit darurat (detik)."""
        return self.lap_time_s + self.pit_s


@dataclass(frozen=True)
class RaceResult:
    """Ringkasan hasil akhir balapan antara pemain dan Rival AI."""

    finished: bool
    player_won: bool
    player_time_s: float
    rival_time_s: float
    time_gap_s: float
    used_compounds: tuple[str, ...]
    compound_rule_met: bool
    player_punctures: int
    rival_punctures: int
    reason: str
    player_pit_stops: int = 0
    casual_comparison_time_s: float = 0.0
    numeric_impact_s: float = 0.0


@dataclass(frozen=True)
class LiveTelemetry:
    """Snapshot telemetri waktu nyata untuk tampilan HUD pit wall."""

    lap: int
    compound: str
    next_compound: str
    engine_mode: str
    tire_age: int
    wear_pct: float
    wear_rate: float
    penalty_s: float
    projected_lap_time_s: float
    total_time_s: float
    pit_requested: bool
    in_pit: bool
    in_pit_timer: float
    tire_cliff_warning: bool
    punctures: int
    used_compounds: tuple[str, ...]


@dataclass
class CarState:
    """Keadaan dinamis satu mobil F1 selama balapan 15 lap."""

    name: str
    compound: str = config.DEFAULT_PLAYER_COMPOUND
    next_compound: str = config.DEFAULT_PLAYER_NEXT_COMPOUND
    engine_mode: str = config.DEFAULT_PLAYER_ENGINE_MODE
    tire_age: int = 0
    wear_pct: float = 0.0
    current_lap: int = 1
    lap_progress: float = 0.0
    current_lap_target_time: float = 0.0
    in_pit_timer: float = 0.0
    pit_requested: bool = False
    used_compounds: set[str] = field(default_factory=set)
    punctures: int = 0
    total_time_s: float = 0.0
    finished: bool = False
    history: list[LapRecord] = field(default_factory=list)
    _lap_elapsed_s: float = field(default=0.0, repr=False)
    _current_driving_time_s: float = field(default=0.0, repr=False)
    _current_pit_time_s: float = field(default=0.0, repr=False)
    _pit_locked: bool = field(default=False, repr=False)

    def __post_init__(self) -> None:
        if self.compound not in config.COMPOUNDS:
            raise ValueError(f"Kompon tidak dikenal: {self.compound!r}.")
        if self.next_compound not in config.COMPOUNDS:
            raise ValueError(f"Kompon berikutnya tidak dikenal: {self.next_compound!r}.")
        if self.engine_mode not in config.ENGINE_MODES:
            raise ValueError(f"Mode mesin tidak dikenal: {self.engine_mode!r}.")
        if not self.used_compounds:
            self.used_compounds = {self.compound}


# Preset strategi Rival AI (default "conservative" sesuai acuan proposal: Hard 15 lap)
RIVAL_PRESETS: dict[str, tuple[StintSpec, ...]] = {
    "conservative": (StintSpec("Hard", config.TOTAL_LAPS, "Normal"),),
    "balanced": (
        StintSpec("Medium", 8, "Normal"),
        StintSpec("Soft", 7, "Normal"),
    ),
    "aggressive": (
        StintSpec("Soft", 5, "Push"),
        StintSpec("Medium", 10, "Normal"),
    ),
}


def compute_lap_outcome(
    lap: int,
    compound: str,
    engine_mode: str,
    next_tire_age: int,
    *,
    pit_at_end: bool = False,
    mode_numerik: bool = True,
    h: float = config.DEFAULT_H,
    cumulative_before_s: float = 0.0,
    total_laps: int = config.TOTAL_LAPS,
) -> LapRecord:
    """Menghitung hasil numerik satu lap secara deterministik dan terkunci.

    Urutan evaluasi (sinkron dengan proposal & IMPLEMENTATION_PLAN.md):
    1. Hitung keausan kumulatif ``W(u)`` pada umur ban ``u = next_tire_age``.
    2. Jika ``W(u) >= 100.0%``, terjadi pecah ban (*puncture*): penalti darurat
       ``+25.0 s`` dan umur ban direset menjadi ``u = 1`` pada ban baru kompon sama.
    3. Hitung laju keausan ``r`` menggunakan Modul 6 (Beda Tengah).
    4. Hitung penalti ``Delta t(r)`` menggunakan Modul 8 (Lagrange) pada
       ``clamp(r, 2.0, 14.0)``, atau ``0.0 s`` saat Mode Santai.
    5. Hitung ``T_lap = T_dasar + Delta t_mesin + Delta t`` dan tambahkan
       ``+20.0 s`` bila pit stop normal dijadwalkan di akhir lap (selain lap terakhir
       dan tidak tumpang tindih dengan pit darurat).
    """
    if lap < 1 or lap > total_laps:
        raise ValueError(f"Nomor lap harus dalam rentang 1..{total_laps}, bukan {lap}.")
    if compound not in config.COMPOUNDS:
        raise ValueError(f"Kompon tidak dikenal: {compound!r}.")
    if engine_mode not in config.ENGINE_MODES:
        raise ValueError(f"Mode mesin tidak dikenal: {engine_mode!r}.")
    if next_tire_age < 1:
        raise ValueError("Umur ban untuk evaluasi lap harus >= 1.")

    comp_spec = config.COMPOUNDS[compound]
    mode_spec = config.ENGINE_MODES[engine_mode]

    raw_wear = keausan(float(next_tire_age), comp_spec.c_k, mode_spec.m_e)
    puncture = raw_wear >= config.PUNCTURE_THRESHOLD

    if puncture:
        effective_age = 1
        wear_pct = keausan(float(effective_age), comp_spec.c_k, mode_spec.m_e)
        pit_s = config.PUNCTURE_PENALTY
    else:
        effective_age = next_tire_age
        wear_pct = raw_wear
        pit_s = config.PIT_STOP_TIME if (pit_at_end and lap < total_laps) else 0.0

    u_eff = float(effective_age)
    wear_minus_h = keausan(u_eff - h, comp_spec.c_k, mode_spec.m_e)
    wear_plus_h = keausan(u_eff + h, comp_spec.c_k, mode_spec.m_e)
    wear_rate = laju_keausan(u_eff, comp_spec.c_k, mode_spec.m_e, h=h)
    exact_rate = turunan_eksak_keausan(u_eff, comp_spec.c_k, mode_spec.m_e)
    abs_error_rate = abs(wear_rate - exact_rate)
    clamped_rate = clamp_laju(wear_rate, config.RATE_CLAMP_BOUNDS)
    lagrange_weights = bobot_lagrange(clamped_rate, config.CALIBRATION_POINTS)
    if mode_numerik:
        penalty_s = penalti_lagrange(clamped_rate, config.CALIBRATION_POINTS)
    else:
        penalty_s = 0.0

    lap_time_s = comp_spec.base_lap_time + mode_spec.lap_time_delta + penalty_s
    cumulative_time_s = cumulative_before_s + lap_time_s + pit_s

    return LapRecord(
        lap=lap,
        compound=compound,
        engine_mode=engine_mode,
        tire_age=effective_age,
        wear_pct=wear_pct,
        wear_rate=wear_rate,
        penalty_s=penalty_s,
        lap_time_s=lap_time_s,
        pit_s=pit_s,
        puncture=puncture,
        cumulative_time_s=cumulative_time_s,
        wear_minus_h=wear_minus_h,
        wear_plus_h=wear_plus_h,
        exact_rate=exact_rate,
        abs_error_rate=abs_error_rate,
        clamped_rate=clamped_rate,
        lagrange_weights=lagrange_weights,
        base_lap_time_s=comp_spec.base_lap_time,
        engine_delta_s=mode_spec.lap_time_delta,
    )


def _expand_stint_plan(
    plan: Sequence[StintSpec],
    total_laps: int = config.TOTAL_LAPS,
) -> tuple[str, dict[int, tuple[str, bool, str]]]:
    """Mengubah daftar StintSpec menjadi jadwal per lap.

    Returns:
        Pasangan ``(starting_compound, schedule)`` dengan
        ``schedule[lap] = (engine_mode, pit_at_end, next_compound)``.
    """
    if not plan:
        raise ValueError("Rencana strategi harus memiliki minimal 1 stint.")
    total_planned = sum(stint.laps for stint in plan)
    if total_planned != total_laps:
        raise ValueError(
            f"Total lap pada rencana ({total_planned}) harus sama dengan {total_laps}."
        )

    schedule: dict[int, tuple[str, bool, str]] = {}
    lap_cursor = 1
    for idx, stint in enumerate(plan):
        has_next = idx + 1 < len(plan)
        next_comp = plan[idx + 1].compound if has_next else stint.compound
        for offset in range(stint.laps):
            is_last_of_stint = offset == stint.laps - 1
            pit_at_end = has_next and is_last_of_stint
            schedule[lap_cursor] = (stint.engine_mode, pit_at_end, next_comp)
            lap_cursor += 1

    return plan[0].compound, schedule


def _apply_lap_record(
    car: CarState,
    record: LapRecord,
    *,
    pit_at_end: bool,
    next_compound: str,
) -> None:
    """Menerapkan hasil lap terkunci ke CarState (dipakai batch & real-time)."""
    car.history.append(record)
    car.total_time_s = record.cumulative_time_s
    if record.puncture:
        car.punctures += 1

    # Pit normal hanya berlaku jika tidak terjadi pit darurat pecah ban di lap ini
    if pit_at_end and not record.puncture:
        car.compound = next_compound
        car.used_compounds.add(next_compound)
        car.tire_age = 0
        car.wear_pct = 0.0
        car.pit_requested = False
    else:
        car.tire_age = record.tire_age
        car.wear_pct = record.wear_pct
        if record.puncture:
            car.pit_requested = False


def simulate_plan(
    plan: Sequence[StintSpec],
    *,
    mode_numerik: bool = True,
    h: float = config.DEFAULT_H,
    name: str = "Simulasi",
    total_laps: int = config.TOTAL_LAPS,
) -> CarState:
    """Menjalankan simulasi cepat (batch) satu mobil untuk rencana stint tertentu."""
    starting_compound, schedule = _expand_stint_plan(plan, total_laps=total_laps)
    first_mode, _, first_next = schedule[1]
    car = CarState(
        name=name,
        compound=starting_compound,
        next_compound=first_next,
        engine_mode=first_mode,
        used_compounds={starting_compound},
    )

    for lap in range(1, total_laps + 1):
        engine_mode, pit_at_end, next_comp = schedule[lap]
        car.engine_mode = engine_mode
        car.next_compound = next_comp
        car.pit_requested = pit_at_end

        record = compute_lap_outcome(
            lap=lap,
            compound=car.compound,
            engine_mode=engine_mode,
            next_tire_age=car.tire_age + 1,
            pit_at_end=pit_at_end,
            mode_numerik=mode_numerik,
            h=h,
            cumulative_before_s=car.total_time_s,
            total_laps=total_laps,
        )
        _apply_lap_record(
            car,
            record,
            pit_at_end=(pit_at_end and lap < total_laps),
            next_compound=next_comp,
        )

    car.current_lap = total_laps
    car.lap_progress = 1.0
    car.in_pit_timer = 0.0
    car.finished = True
    return car


class RaceSimulator:
    """Simulator balapan 15 lap yang menggerakkan Pemain dan Rival AI."""

    def __init__(
        self,
        *,
        mode_numerik: bool = True,
        h: float = config.DEFAULT_H,
        total_laps: int = config.TOTAL_LAPS,
        player_compound: str = config.DEFAULT_PLAYER_COMPOUND,
        player_next_compound: str = config.DEFAULT_PLAYER_NEXT_COMPOUND,
        player_engine_mode: str = config.DEFAULT_PLAYER_ENGINE_MODE,
        rival_preset: str = "conservative",
        rival_plan: Sequence[StintSpec] | None = None,
        player_plan: Sequence[StintSpec] | None = None,
    ) -> None:
        if total_laps < 1:
            raise ValueError("total_laps harus >= 1.")
        if not math.isfinite(h) or h <= 0.0:
            raise ValueError("Parameter h harus berhingga dan > 0.")

        self.mode_numerik: bool = bool(mode_numerik)
        self.h: float = float(h)
        self.total_laps: int = int(total_laps)
        self.sim_time_s: float = 0.0
        self.rival_preset: str = rival_preset

        if rival_plan is None:
            if rival_preset not in RIVAL_PRESETS:
                raise ValueError(f"Preset rival tidak dikenal: {rival_preset!r}.")
            resolved_rival_plan: Sequence[StintSpec] = RIVAL_PRESETS[rival_preset]
        else:
            resolved_rival_plan = tuple(rival_plan)

        rival_start_comp, self._rival_schedule = _expand_stint_plan(
            resolved_rival_plan, total_laps=self.total_laps
        )
        rival_mode_1, rival_pit_1, rival_next_1 = self._rival_schedule[1]

        self._player_schedule: dict[int, tuple[str, bool, str]] | None = None
        if player_plan is not None:
            p_start_comp, self._player_schedule = _expand_stint_plan(
                player_plan, total_laps=self.total_laps
            )
            p_mode_1, p_pit_1, p_next_1 = self._player_schedule[1]
            self.player = CarState(
                name="Pemain",
                compound=p_start_comp,
                next_compound=p_next_1,
                engine_mode=p_mode_1,
                pit_requested=p_pit_1,
                used_compounds={p_start_comp},
            )
        else:
            self.player = CarState(
                name="Pemain",
                compound=player_compound,
                next_compound=player_next_compound,
                engine_mode=player_engine_mode,
                used_compounds={player_compound},
            )

        self.rival = CarState(
            name="Rival AI",
            compound=rival_start_comp,
            next_compound=rival_next_1,
            engine_mode=rival_mode_1,
            pit_requested=rival_pit_1,
            used_compounds={rival_start_comp},
        )

        self._refresh_current_lap_targets(self.player, preserve_progress=False)
        self._refresh_current_lap_targets(self.rival, preserve_progress=False)

    # ------------------------------------------------------------------
    # Kontrol Pemain (Pre-Race & Live Racing)
    # ------------------------------------------------------------------
    @property
    def has_started(self) -> bool:
        """True jika waktu simulasi sudah berjalan."""
        return self.sim_time_s > 0.0

    @property
    def is_finished(self) -> bool:
        """True jika pemain dan rival AI telah menyelesaikan seluruh lap."""
        return self.player.finished and self.rival.finished

    def set_mode_numerik(self, mode_numerik: bool) -> bool:
        """Mengganti Mode Numerik / Mode Santai (hanya sebelum balapan dimulai)."""
        if self.has_started:
            return False
        self.mode_numerik = bool(mode_numerik)
        self._refresh_current_lap_targets(self.player, preserve_progress=False)
        self._refresh_current_lap_targets(self.rival, preserve_progress=False)
        return True

    def set_rival_preset(self, rival_preset: str) -> bool:
        """Mengganti strategi Rival AI sebelum balapan dimulai."""
        if rival_preset not in RIVAL_PRESETS:
            raise ValueError(f"Preset rival tidak dikenal: {rival_preset!r}.")
        if self.has_started:
            return False
        self.rival_preset = rival_preset
        rival_start_comp, self._rival_schedule = _expand_stint_plan(
            RIVAL_PRESETS[rival_preset], total_laps=self.total_laps
        )
        rival_mode_1, rival_pit_1, rival_next_1 = self._rival_schedule[1]
        self.rival = CarState(
            name="Rival AI",
            compound=rival_start_comp,
            next_compound=rival_next_1,
            engine_mode=rival_mode_1,
            pit_requested=rival_pit_1,
            used_compounds={rival_start_comp},
        )
        self._refresh_current_lap_targets(self.rival, preserve_progress=False)
        return True

    def set_player_starting_compound(self, compound: str) -> bool:
        """Memilih kompon ban start pemain sebelum balapan dimulai."""
        if compound not in config.COMPOUNDS:
            raise ValueError(f"Kompon tidak dikenal: {compound!r}.")
        if self.has_started:
            return False
        self.player.compound = compound
        self.player.used_compounds = {compound}
        self._refresh_current_lap_targets(self.player, preserve_progress=False)
        return True

    def set_player_next_compound(self, compound: str) -> None:
        """Memilih kompon ban untuk pit stop berikutnya."""
        if compound not in config.COMPOUNDS:
            raise ValueError(f"Kompon tidak dikenal: {compound!r}.")
        self.player.next_compound = compound

    def set_player_engine_mode(self, engine_mode: str) -> bool:
        """Mengganti mode mesin pemain (dikunci sementara saat sedang di pit box)."""
        if engine_mode not in config.ENGINE_MODES:
            raise ValueError(f"Mode mesin tidak dikenal: {engine_mode!r}.")
        if self.player.finished or self.player._pit_locked:
            return False
        self.player.engine_mode = engine_mode
        self._refresh_current_lap_targets(self.player, preserve_progress=True)
        return True

    def toggle_player_pit(self) -> bool:
        """Menjadwalkan atau membatalkan BOX THIS LAP (+20,0 s) pada lap berjalan."""
        if self.player.finished or self.player.current_lap >= self.total_laps:
            return False
        if self.player._pit_locked:
            return False
        self.player.pit_requested = not self.player.pit_requested
        self._refresh_current_lap_targets(self.player, preserve_progress=True)
        return self.player.pit_requested

    # ------------------------------------------------------------------
    # Pembaruan Simulasi Kontinu (Independen terhadap 1x / 4x & FPS)
    # ------------------------------------------------------------------
    def step(self, sim_dt: float) -> None:
        """Memajukan simulasi sebesar ``sim_dt`` detik waktu simulasi."""
        if not math.isfinite(sim_dt) or sim_dt < 0.0:
            raise ValueError("sim_dt harus berhingga dan >= 0.")
        if sim_dt == 0.0 or self.is_finished:
            return

        self.sim_time_s += sim_dt
        self._advance_car(self.player, sim_dt, self._player_schedule)
        self._advance_car(self.rival, sim_dt, self._rival_schedule)

    def _preview_current_lap(self, car: CarState) -> LapRecord:
        """Menghitung pratinjau hasil lap aktif tanpa memodifikasi state mobil."""
        pit_at_end = car.pit_requested and (car.current_lap < self.total_laps)
        return compute_lap_outcome(
            lap=car.current_lap,
            compound=car.compound,
            engine_mode=car.engine_mode,
            next_tire_age=car.tire_age + 1,
            pit_at_end=pit_at_end,
            mode_numerik=self.mode_numerik,
            h=self.h,
            cumulative_before_s=car.total_time_s,
            total_laps=self.total_laps,
        )

    def _refresh_current_lap_targets(
        self,
        car: CarState,
        *,
        preserve_progress: bool,
    ) -> None:
        """Menyinkronkan target durasi lap & pit untuk mobil pada lap berjalan."""
        if car.finished:
            return
        preview = self._preview_current_lap(car)
        old_driving = car._current_driving_time_s

        car._current_driving_time_s = preview.lap_time_s
        car._current_pit_time_s = preview.pit_s
        car.current_lap_target_time = preview.total_lap_time_s

        if preserve_progress and old_driving > 0.0 and not car._pit_locked:
            car._lap_elapsed_s = car.lap_progress * car._current_driving_time_s
        elif not preserve_progress:
            car._lap_elapsed_s = 0.0
            car.lap_progress = 0.0
            car.in_pit_timer = 0.0
            car._pit_locked = False

    def _advance_car(
        self,
        car: CarState,
        sim_dt: float,
        schedule: dict[int, tuple[str, bool, str]] | None,
    ) -> None:
        """Memajukan satu mobil melewati lap & pit box secara deterministik."""
        remaining = sim_dt
        while remaining > 0.0 and not car.finished:
            target_total = car.current_lap_target_time
            needed = target_total - car._lap_elapsed_s

            if remaining >= needed - 1e-12:
                remaining = max(0.0, remaining - max(0.0, needed))
                self._complete_current_lap(car, schedule)
            else:
                car._lap_elapsed_s += remaining
                remaining = 0.0
                if car._lap_elapsed_s < car._current_driving_time_s:
                    car.lap_progress = min(
                        1.0, car._lap_elapsed_s / car._current_driving_time_s
                    )
                    car.in_pit_timer = 0.0
                else:
                    car.lap_progress = 1.0
                    car._pit_locked = True
                    car.in_pit_timer = max(
                        0.0, target_total - car._lap_elapsed_s
                    )

    def _complete_current_lap(
        self,
        car: CarState,
        schedule: dict[int, tuple[str, bool, str]] | None,
    ) -> None:
        """Mengunci hasil lap berjalan ke history dan menyiapkan lap berikutnya."""
        pit_at_end = car.pit_requested and (car.current_lap < self.total_laps)
        record = compute_lap_outcome(
            lap=car.current_lap,
            compound=car.compound,
            engine_mode=car.engine_mode,
            next_tire_age=car.tire_age + 1,
            pit_at_end=pit_at_end,
            mode_numerik=self.mode_numerik,
            h=self.h,
            cumulative_before_s=car.total_time_s,
            total_laps=self.total_laps,
        )
        _apply_lap_record(
            car,
            record,
            pit_at_end=pit_at_end,
            next_compound=car.next_compound,
        )

        car._lap_elapsed_s = 0.0
        car.in_pit_timer = 0.0
        car._pit_locked = False

        if car.current_lap >= self.total_laps:
            car.finished = True
            car.lap_progress = 1.0
            return

        car.current_lap += 1
        car.lap_progress = 0.0

        if schedule is not None and car.current_lap in schedule:
            next_mode, next_pit, next_comp = schedule[car.current_lap]
            car.engine_mode = next_mode
            car.pit_requested = next_pit
            car.next_compound = next_comp

        self._refresh_current_lap_targets(car, preserve_progress=False)

    # ------------------------------------------------------------------
    # Telemetri Live & Evaluasi Hasil Akhir
    # ------------------------------------------------------------------
    def get_live_telemetry(self, car: CarState | None = None) -> LiveTelemetry:
        """Mengembalikan snapshot telemetri aktif untuk HUD pit wall."""
        target = self.player if car is None else car
        if target.finished and target.history:
            last = target.history[-1]
            return LiveTelemetry(
                lap=last.lap,
                compound=last.compound,
                next_compound=target.next_compound,
                engine_mode=last.engine_mode,
                tire_age=last.tire_age,
                wear_pct=last.wear_pct,
                wear_rate=last.wear_rate,
                penalty_s=last.penalty_s,
                projected_lap_time_s=last.lap_time_s,
                total_time_s=target.total_time_s,
                pit_requested=False,
                in_pit=False,
                in_pit_timer=0.0,
                tire_cliff_warning=last.wear_pct >= config.TIRE_CLIFF_WARNING_PCT,
                punctures=target.punctures,
                used_compounds=tuple(sorted(target.used_compounds)),
            )

        preview = self._preview_current_lap(target)
        # Tampilkan umur ban & keausan berjalan pada stint ini
        shown_age = target.tire_age + 1 if self.has_started else target.tire_age
        if self.has_started and preview.puncture:
            # Sebelum lap pecah ban selesai, tampilkan keausan kritis aktual (bukan ban baru 3%)
            comp_spec = config.COMPOUNDS[target.compound]
            mode_spec = config.ENGINE_MODES[target.engine_mode]
            shown_wear = keausan(float(shown_age), comp_spec.c_k, mode_spec.m_e)
            shown_rate = laju_keausan(float(shown_age), comp_spec.c_k, mode_spec.m_e, h=self.h)
            shown_penalty = (
                penalti_lagrange(
                    clamp_laju(shown_rate, config.RATE_CLAMP_BOUNDS),
                    config.CALIBRATION_POINTS,
                )
                if self.mode_numerik
                else 0.0
            )
        elif self.has_started:
            shown_wear = preview.wear_pct
            shown_rate = preview.wear_rate
            shown_penalty = preview.penalty_s
        else:
            shown_wear = 0.0
            shown_rate = preview.wear_rate
            shown_penalty = preview.penalty_s

        return LiveTelemetry(
            lap=target.current_lap,
            compound=target.compound,
            next_compound=target.next_compound,
            engine_mode=target.engine_mode,
            tire_age=shown_age,
            wear_pct=shown_wear,
            wear_rate=shown_rate,
            penalty_s=shown_penalty,
            projected_lap_time_s=preview.lap_time_s,
            total_time_s=target.total_time_s,
            pit_requested=target.pit_requested,
            in_pit=target.in_pit_timer > 0.0,
            in_pit_timer=target.in_pit_timer,
            tire_cliff_warning=shown_wear >= config.TIRE_CLIFF_WARNING_PCT,
            punctures=target.punctures,
            used_compounds=tuple(sorted(target.used_compounds)),
        )

    def get_live_gap_s(self) -> float:
        """Estimasi selisih waktu Pemain - Rival (negatif berarti Pemain di depan)."""
        if self.is_finished:
            return self.player.total_time_s - self.rival.total_time_s

        ref_lap_time = config.COMPOUNDS["Medium"].base_lap_time
        if self.player.finished:
            est_rival = (
                self.rival.total_time_s
                + self.rival.current_lap_target_time
                + (self.total_laps - self.rival.current_lap) * ref_lap_time
            )
            return self.player.total_time_s - est_rival
        if self.rival.finished:
            est_player = (
                self.player.total_time_s
                + self.player.current_lap_target_time
                + (self.total_laps - self.player.current_lap) * ref_lap_time
            )
            return est_player - self.rival.total_time_s

        player_progress_laps = len(self.player.history) + self.player.lap_progress
        rival_progress_laps = len(self.rival.history) + self.rival.lap_progress
        # Semakin jauh progres pemain, semakin negatif gap (di depan rival)
        return (rival_progress_laps - player_progress_laps) * ref_lap_time

    def evaluate_result(self) -> RaceResult:
        """Mengevaluasi status menang/kalah berdasarkan waktu finis & aturan 2 kompon."""
        player_time = self.player.total_time_s
        rival_time = self.rival.total_time_s
        gap = player_time - rival_time
        used_ordered = tuple(
            comp for comp in config.COMPOUND_ORDER if comp in self.player.used_compounds
        )
        compound_rule_met = len(self.player.used_compounds) >= config.MIN_COMPOUNDS_REQUIRED
        player_pit_stops = sum(
            1 for rec in self.player.history if rec.pit_s > 0.0 and not rec.puncture
        )
        casual_comparison_time_s = sum(
            rec.base_lap_time_s + rec.engine_delta_s + rec.pit_s for rec in self.player.history
        )
        numeric_impact_s = player_time - casual_comparison_time_s

        if not self.is_finished:
            return RaceResult(
                finished=False,
                player_won=False,
                player_time_s=player_time,
                rival_time_s=rival_time,
                time_gap_s=gap,
                used_compounds=used_ordered,
                compound_rule_met=compound_rule_met,
                player_punctures=self.player.punctures,
                rival_punctures=self.rival.punctures,
                reason="Balapan masih berlangsung.",
                player_pit_stops=player_pit_stops,
                casual_comparison_time_s=casual_comparison_time_s,
                numeric_impact_s=numeric_impact_s,
            )

        faster_than_rival = player_time < rival_time
        player_won = faster_than_rival and compound_rule_met

        if player_won:
            reason = (
                f"Menang! Lebih cepat {abs(gap):.2f} s dari Rival AI "
                f"dengan {len(used_ordered)} kompon ban."
            )
        elif not compound_rule_met:
            reason = (
                f"Gagal: Melanggar aturan wajib minimal {config.MIN_COMPOUNDS_REQUIRED} "
                f"kompon ban berbeda (terpakai: {', '.join(used_ordered)})."
            )
        else:
            reason = f"Kalah: Lebih lambat {gap:.2f} s dari Rival AI."

        return RaceResult(
            finished=True,
            player_won=player_won,
            player_time_s=player_time,
            rival_time_s=rival_time,
            time_gap_s=gap,
            used_compounds=used_ordered,
            compound_rule_met=compound_rule_met,
            player_punctures=self.player.punctures,
            rival_punctures=self.rival.punctures,
            reason=reason,
            player_pit_stops=player_pit_stops,
            casual_comparison_time_s=casual_comparison_time_s,
            numeric_impact_s=numeric_impact_s,
        )
