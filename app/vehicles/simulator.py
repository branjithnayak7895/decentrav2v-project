"""Vehicle simulator for DecentraV2V.

Simulates realistic vehicle movement with state transitions:
STOPPED → ACCELERATING → CRUISING → BRAKING → STOPPED

All transitions are deterministic for reproducibility.
"""

from __future__ import annotations

import logging
import random
import time
from typing import Callable, List, Optional

from app.models.vehicle import Direction, VehicleStatus
from app.vehicles.vehicle import Vehicle

logger = logging.getLogger(__name__)


# Simulation configuration
class SimConfig:
    """Configurable simulation parameters."""
    # Speed limits (km/h)
    MIN_SPEED: float = 0.0
    MAX_SPEED: float = 120.0
    CRUISE_SPEED: float = 60.0

    # Acceleration limits (m/s²)
    MAX_ACCELERATION: float = 3.0
    MAX_DECELERATION: float = -8.0  # Hard braking threshold

    # Position: City block (~1km grid centered on a point)
    CITY_CENTER_LAT: float = 12.9716
    CITY_CENTER_LON: float = 77.5946
    CITY_GRID_SIZE: float = 0.01  # ~1km in degrees

    # Timing
    TICK_INTERVAL: float = 1.0  # seconds between ticks

    # Accident simulation parameters
    ACCIDENT_SPEED_MIN: float = 40.0  # Must be going at least 40 km/h
    ACCIDENT_DECEL_THRESHOLD: float = -8.0
    ACCIDENT_IMPACT_G: float = 5.0


class VehicleSimulator:
    """Manages multiple vehicles and simulates their movement.

    Each vehicle follows a state machine:
        STOPPED → ACCELERATING → CRUISING → BRAKING → STOPPED
    """

    def __init__(self, vehicles: List[Vehicle], config: Optional[SimConfig] = None):
        """Initialize the simulator.

        Args:
            vehicles: List of Vehicle objects to simulate.
            config: Optional simulation configuration.
        """
        self.vehicles = vehicles
        self.config = config or SimConfig()
        self.tick_count: int = 0
        self._running: bool = False
        self._tick_callbacks: List[Callable[[int], None]] = []

        # Initialize each vehicle with a starting state
        for vehicle in self.vehicles:
            self._initialize_vehicle(vehicle)

        logger.info(
            "Simulator initialized with %d vehicles, tick interval=%.1fs",
            len(self.vehicles),
            self.config.TICK_INTERVAL,
        )

    def _initialize_vehicle(self, vehicle: Vehicle) -> None:
        """Set initial random position and state for a vehicle."""
        lat = self.config.CITY_CENTER_LAT + random.uniform(
            -self.config.CITY_GRID_SIZE, self.config.CITY_GRID_SIZE
        )
        lon = self.config.CITY_CENTER_LON + random.uniform(
            -self.config.CITY_GRID_SIZE, self.config.CITY_GRID_SIZE
        )
        direction = random.choice(list(Direction))
        vehicle.update_state(
            position=(lat, lon),
            speed=random.uniform(20, 60),
            direction=direction,
            vehicle_status=VehicleStatus.NORMAL,
        )

    def on_tick(self, callback: Callable[[int], None]) -> None:
        """Register a callback to be called each simulation tick."""
        self._tick_callbacks.append(callback)

    def tick(self) -> None:
        """Advance simulation by one tick.

        Updates all vehicles with realistic state transitions.
        """
        self.tick_count += 1

        for vehicle in self.vehicles:
            self._update_vehicle(vehicle)

        # Notify callbacks
        for callback in self._tick_callbacks:
            try:
                callback(self.tick_count)
            except Exception as e:
                logger.error("Tick callback error: %s", e)

        logger.debug("Tick %d completed", self.tick_count)

    def _update_vehicle(self, vehicle: Vehicle) -> None:
        """Update a single vehicle's state based on its current status."""
        state = vehicle.get_state()
        status = state.vehicle_status

        if status == VehicleStatus.EMERGENCY:
            # Emergency vehicles decelerate to stop
            new_speed = max(0, state.speed + self.config.MAX_DECELERATION * 0.5)
            new_accel = self.config.MAX_DECELERATION * 0.5
            if new_speed <= 1.0:
                new_speed = 0
                new_status = VehicleStatus.STOPPED
            else:
                new_status = VehicleStatus.BRAKING
            vehicle.update_state(
                speed=new_speed,
                acceleration=new_accel,
                brake_status=True,
                vehicle_status=new_status,
            )

        elif status == VehicleStatus.STOPPED:
            # After a pause, start accelerating
            vehicle.update_state(
                speed=random.uniform(5, 15),
                acceleration=self.config.MAX_ACCELERATION * 0.5,
                brake_status=False,
                vehicle_status=VehicleStatus.ACCELERATING,
            )

        elif status == VehicleStatus.ACCELERATING:
            new_speed = min(
                state.speed + self.config.MAX_ACCELERATION * self.config.TICK_INTERVAL,
                self.config.CRUISE_SPEED + random.uniform(-10, 10),
            )
            if new_speed >= self.config.CRUISE_SPEED:
                new_status = VehicleStatus.CRUISING
                new_accel = 0.0
            else:
                new_status = VehicleStatus.ACCELERATING
                new_accel = self.config.MAX_ACCELERATION
            vehicle.update_state(
                speed=new_speed,
                acceleration=new_accel,
                brake_status=False,
                vehicle_status=new_status,
            )

        elif status == VehicleStatus.CRUISING:
            # Occasionally brake or accelerate
            r = random.random()
            if r < 0.1:
                # Start braking
                vehicle.update_state(
                    speed=max(0, state.speed - 10),
                    acceleration=self.config.MAX_DECELERATION * 0.3,
                    brake_status=True,
                    vehicle_status=VehicleStatus.BRAKING,
                )
            elif r < 0.2:
                # Speed up slightly
                vehicle.update_state(
                    speed=min(state.speed + 5, self.config.MAX_SPEED),
                    acceleration=self.config.MAX_ACCELERATION * 0.3,
                    brake_status=False,
                    vehicle_status=VehicleStatus.ACCELERATING,
                )
            else:
                # Stay cruising with minor speed variation
                vehicle.update_state(
                    speed=state.speed + random.uniform(-2, 2),
                    acceleration=random.uniform(-0.5, 0.5),
                    brake_status=False,
                )

        elif status == VehicleStatus.BRAKING:
            new_speed = max(
                0,
                state.speed + self.config.MAX_DECELERATION * 0.3 * self.config.TICK_INTERVAL,
            )
            if new_speed <= 2.0:
                new_speed = 0
                new_status = VehicleStatus.STOPPED
                new_accel = 0.0
            else:
                new_status = VehicleStatus.BRAKING
                new_accel = self.config.MAX_DECELERATION * 0.3
            vehicle.update_state(
                speed=new_speed,
                acceleration=new_accel,
                brake_status=True,
                vehicle_status=new_status,
            )

        # Update position with simple movement model
        self._move_vehicle(vehicle)

    def _move_vehicle(self, vehicle: Vehicle) -> None:
        """Move vehicle based on speed and direction."""
        state = vehicle.get_state()
        speed_ms = state.speed / 3.6  # km/h to m/s
        dt = self.config.TICK_INTERVAL

        # Approximate movement in degrees (rough)
        # 1 degree latitude ≈ 111 km
        # 1 degree longitude ≈ 111 km * cos(lat)
        lat_per_m = 1.0 / 111000.0
        lon_per_m = 1.0 / (111000.0 * 0.99)  # cos(12.97°) ≈ 0.97

        distance = speed_ms * dt  # meters
        dx = distance * lat_per_m
        dy = distance * lon_per_m

        direction = state.direction
        lat, lon = state.position

        if direction in (Direction.NORTH, Direction.NORTHEAST, Direction.NORTHWEST):
            lat += dx * 0.7
        if direction in (Direction.SOUTH, Direction.SOUTHEAST, Direction.SOUTHWEST):
            lat -= dx * 0.7
        if direction in (Direction.EAST, Direction.NORTHEAST, Direction.SOUTHEAST):
            lon += dy * 0.7
        if direction in (Direction.WEST, Direction.NORTHWEST, Direction.SOUTHWEST):
            lon -= dy * 0.7

        vehicle.update_state(position=(lat, lon))

    def force_accident(
        self,
        vehicle: Vehicle,
        severity: str = "CRITICAL",
    ) -> None:
        """Manually trigger an accident state on a vehicle.

        Args:
            vehicle: The vehicle to put in emergency state.
            severity: Severity level (WARNING, MAJOR, CRITICAL).
        """
        logger.warning(
            "MANUAL ACCIDENT TRIGGER for %s (severity=%s)",
            vehicle.vehicle_id,
            severity,
        )
        vehicle.update_state(
            speed=0,
            acceleration=-15.0,
            brake_status=True,
            vehicle_status=VehicleStatus.EMERGENCY,
        )
