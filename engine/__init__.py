"""Paket engine simulasi, lintasan, game loop, dan renderer untuk Box This Lap."""

from engine.simulator import (
    CarState,
    LapRecord,
    LiveTelemetry,
    RIVAL_PRESETS,
    RaceResult,
    RaceSimulator,
    StintSpec,
    compute_lap_outcome,
    simulate_plan,
)

__all__ = [
    "CarState",
    "LapRecord",
    "LiveTelemetry",
    "RIVAL_PRESETS",
    "RaceResult",
    "RaceSimulator",
    "StintSpec",
    "compute_lap_outcome",
    "simulate_plan",
]
