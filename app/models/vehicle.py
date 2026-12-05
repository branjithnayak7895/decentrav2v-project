"""Vehicle data model for DecentraV2V."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Tuple


class VehicleStatus(enum.Enum):
    """Possible states for a vehicle."""
    NORMAL = "NORMAL"
    ACCELERATING = "ACCELERATING"
    CRUISING = "CRUISING"
    BRAKING = "BRAKING"
    STOPPED = "STOPPED"
    EMERGENCY = "EMERGENCY"


class Direction(enum.Enum):
    """Cardinal and ordinal directions."""
    NORTH = "NORTH"
    SOUTH = "SOUTH"
    EAST = "EAST"
    WEST = "WEST"
    NORTHEAST = "NORTHEAST"
    NORTHWEST = "NORTHWEST"
    SOUTHEAST = "SOUTHEAST"
    SOUTHWEST = "SOUTHWEST"


@dataclass
class VehicleState:
    """Current state of a vehicle at a point in time.

    Attributes:
        vehicle_id: Unique identifier (e.g., CAR-001).
        wallet_address: Ethereum wallet address on Ganache.
        position: (latitude, longitude) tuple.
        speed: Current speed in km/h.
        direction: Heading direction.
        acceleration: Current acceleration in m/s² (negative = deceleration).
        brake_status: Whether brakes are engaged.
        lane: Current lane number.
        timestamp: Unix timestamp of the last update.
        vehicle_status: High-level driving status.
    """
    vehicle_id: str
    wallet_address: str
    position: Tuple[float, float] = (0.0, 0.0)
    speed: float = 0.0
    direction: Direction = Direction.NORTH
    acceleration: float = 0.0
    brake_status: bool = False
    lane: int = 1
    timestamp: float = 0.0
    vehicle_status: VehicleStatus = VehicleStatus.NORMAL

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        return {
            "vehicle_id": self.vehicle_id,
            "wallet_address": self.wallet_address,
            "position": list(self.position),
            "speed": self.speed,
            "direction": self.direction.value,
            "acceleration": self.acceleration,
            "brake_status": self.brake_status,
            "lane": self.lane,
            "timestamp": self.timestamp,
            "vehicle_status": self.vehicle_status.value,
        }
