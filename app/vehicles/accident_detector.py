"""Deterministic accident detection for DecentraV2V.

Uses rule-based logic — NO AI/ML involved.
Detects accidents based on simulated sensor values:
- Speed above minimum threshold
- Acceleration below critical deceleration threshold
- Impact force above minimum threshold
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from app.models.vehicle import VehicleStatus
from app.vehicles.vehicle import Vehicle

logger = logging.getLogger(__name__)


@dataclass
class DetectionConfig:
    """Configurable thresholds for accident detection.

    IMPORTANT: These are simulation-only values for the prototype.
    They do NOT represent certified autonomous-driving safety thresholds.
    """
    # Minimum speed to be considered an accident (km/h)
    # A parked car碰撞 is different from a moving car碰撞
    minimum_speed: float = 40.0

    # Critical deceleration threshold (m/s²)
    # If a vehicle decelerates faster than this, a collision likely occurred
    critical_deceleration: float = -8.0

    # Minimum impact force in g-force units
    # 1g ≈ 9.81 m/s², 5g is a significant impact
    minimum_impact_g: float = 5.0

    # False positive prevention: require consecutive frames
    consecutive_frames_required: int = 2


@dataclass
class DetectionResult:
    """Result of accident detection analysis."""
    detected: bool
    reason: str
    severity: str
    speed: float
    acceleration: float
    impact_g: float


class AccidentDetector:
    """Deterministic rule-based accident detector.

    Analyzes vehicle sensor values each tick and determines
    whether an accident has occurred based on configurable thresholds.
    """

    def __init__(self, config: Optional[DetectionConfig] = None):
        """Initialize the accident detector.

        Args:
            config: Detection thresholds. Uses defaults if not provided.
        """
        self.config = config or DetectionConfig()
        self._consecutive_critical: dict[str, int] = {}  # vehicle_id → count

        logger.info(
            "AccidentDetector initialized: min_speed=%.1f, "
            "critical_decel=%.1f, min_impact=%.1f",
            self.config.minimum_speed,
            self.config.critical_deceleration,
            self.config.minimum_impact_g,
        )

    def analyze(
        self,
        vehicle: Vehicle,
        impact_g: float = 0.0,
    ) -> DetectionResult:
        """Analyze a vehicle's state for potential accident.

        Args:
            vehicle: The vehicle to analyze.
            impact_g: Simulated impact force in g-units.

        Returns:
            DetectionResult with whether an accident was detected.
        """
        state = vehicle.get_state()
        vid = state.vehicle_id

        # Check if already in emergency
        if state.vehicle_status == VehicleStatus.EMERGENCY:
            return DetectionResult(
                detected=True,
                reason="Already in emergency state",
                severity="CRITICAL",
                speed=state.speed,
                acceleration=state.acceleration,
                impact_g=impact_g,
            )

        # Rule 1: Speed must be above minimum
        if state.speed < self.config.minimum_speed:
            self._reset_consecutive(vid)
            return DetectionResult(
                detected=False,
                reason=f"Speed {state.speed:.1f} < minimum {self.config.minimum_speed}",
                severity="NONE",
                speed=state.speed,
                acceleration=state.acceleration,
                impact_g=impact_g,
            )

        # Rule 2: Acceleration must be below critical deceleration
        if state.acceleration > self.config.critical_deceleration:
            self._reset_consecutive(vid)
            return DetectionResult(
                detected=False,
                reason=f"Acceleration {state.acceleration:.1f} > threshold {self.config.critical_deceleration}",
                severity="NONE",
                speed=state.speed,
                acceleration=state.acceleration,
                impact_g=impact_g,
            )

        # Rule 3: Impact force must exceed minimum
        if impact_g < self.config.minimum_impact_g:
            self._reset_consecutive(vid)
            return DetectionResult(
                detected=False,
                reason=f"Impact {impact_g:.1f}g < minimum {self.config.minimum_impact_g}g",
                severity="NONE",
                speed=state.speed,
                acceleration=state.acceleration,
                impact_g=impact_g,
            )

        # All rules met — increment consecutive count
        self._consecutive_critical[vid] = self._consecutive_critical.get(vid, 0) + 1

        # Require consecutive frames to prevent false positives
        if self._consecutive_critical[vid] < self.config.consecutive_frames_required:
            return DetectionResult(
                detected=False,
                reason=f"Consecutive count {self._consecutive_critical[vid]} < required {self.config.consecutive_frames_required}",
                severity="PENDING",
                speed=state.speed,
                acceleration=state.acceleration,
                impact_g=impact_g,
            )

        # Determine severity
        severity = self._classify_severity(state.speed, state.acceleration, impact_g)

        logger.warning(
            "ACCIDENT DETECTED for %s! speed=%.1f, accel=%.1f, impact=%.1fg, severity=%s",
            vid,
            state.speed,
            state.acceleration,
            impact_g,
            severity,
        )

        return DetectionResult(
            detected=True,
            reason="All accident criteria met",
            severity=severity,
            speed=state.speed,
            acceleration=state.acceleration,
            impact_g=impact_g,
        )

    def _classify_severity(
        self, speed: float, acceleration: float, impact_g: float
    ) -> str:
        """Classify accident severity based on sensor values."""
        if impact_g >= 10.0 or speed >= 80.0:
            return "CRITICAL"
        elif impact_g >= 7.0 or speed >= 60.0:
            return "MAJOR"
        else:
            return "WARNING"

    def _reset_consecutive(self, vehicle_id: str) -> None:
        """Reset consecutive critical frame count."""
        self._consecutive_critical[vehicle_id] = 0
