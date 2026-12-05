"""Vehicle class for DecentraV2V.

Encapsulates vehicle identity (wallet) and state (position, speed, etc.).
"""

from __future__ import annotations

import logging
import time
from typing import Optional

from app.models.vehicle import Direction, VehicleState, VehicleStatus

logger = logging.getLogger(__name__)


class Vehicle:
    """An autonomous vehicle in the DecentraV2V system.

    Each vehicle has:
    - A unique identity (vehicle_id)
    - A blockchain wallet (wallet_address, private_key)
    - Dynamic state (speed, position, direction, etc.)

    Private keys are stored only in memory and never logged or serialized.
    """

    def __init__(
        self,
        vehicle_id: str,
        wallet_address: str,
        private_key: str,
        initial_position: tuple = (12.9716, 77.5946),
        initial_speed: float = 0.0,
        initial_direction: Direction = Direction.NORTH,
        lane: int = 1,
    ):
        """Initialize a vehicle.

        Args:
            vehicle_id: Unique identifier (e.g., CAR-001).
            wallet_address: Ethereum wallet address.
            private_key: Private key (kept in memory only).
            initial_position: Starting (latitude, longitude).
            initial_speed: Starting speed in km/h.
            initial_direction: Starting direction.
            lane: Starting lane number.
        """
        self.vehicle_id = vehicle_id
        self.wallet_address = wallet_address
        self._private_key = private_key  # NEVER expose this

        self.state = VehicleState(
            vehicle_id=vehicle_id,
            wallet_address=wallet_address,
            position=initial_position,
            speed=initial_speed,
            direction=initial_direction,
            acceleration=0.0,
            brake_status=False,
            lane=lane,
            timestamp=time.time(),
            vehicle_status=VehicleStatus.STOPPED if initial_speed == 0 else VehicleStatus.NORMAL,
        )

        logger.info(
            "Vehicle %s initialized at position %s, speed %.1f km/h",
            vehicle_id,
            initial_position,
            initial_speed,
        )

    @property
    def private_key(self) -> str:
        """Access private key (use with caution)."""
        return self._private_key

    def get_state(self) -> VehicleState:
        """Get the current vehicle state snapshot."""
        return VehicleState(
            vehicle_id=self.state.vehicle_id,
            wallet_address=self.state.wallet_address,
            position=self.state.position,
            speed=self.state.speed,
            direction=self.state.direction,
            acceleration=self.state.acceleration,
            brake_status=self.state.brake_status,
            lane=self.state.lane,
            timestamp=self.state.timestamp,
            vehicle_status=self.state.vehicle_status,
        )

    def update_state(
        self,
        speed: Optional[float] = None,
        position: Optional[tuple] = None,
        direction: Optional[Direction] = None,
        acceleration: Optional[float] = None,
        brake_status: Optional[bool] = None,
        lane: Optional[int] = None,
        vehicle_status: Optional[VehicleStatus] = None,
    ) -> VehicleState:
        """Update the vehicle's state.

        Only the provided parameters are changed; others remain as-is.

        Returns:
            Updated vehicle state snapshot.
        """
        if speed is not None:
            self.state.speed = max(0.0, speed)
        if position is not None:
            self.state.position = position
        if direction is not None:
            self.state.direction = direction
        if acceleration is not None:
            self.state.acceleration = acceleration
        if brake_status is not None:
            self.state.brake_status = brake_status
        if lane is not None:
            self.state.lane = lane
        if vehicle_status is not None:
            self.state.vehicle_status = vehicle_status

        self.state.timestamp = time.time()
        return self.get_state()

    def __repr__(self) -> str:
        """String representation (does NOT include private key)."""
        return (
            f"Vehicle({self.vehicle_id}, "
            f"addr={self.wallet_address[:10]}..., "
            f"speed={self.state.speed:.1f}, "
            f"status={self.state.vehicle_status.value})"
        )
