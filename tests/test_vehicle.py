"""Tests for vehicle model and simulation."""

import time
from app.models.vehicle import Direction, VehicleState, VehicleStatus
from app.vehicles.vehicle import Vehicle
from app.vehicles.simulator import SimConfig, VehicleSimulator


class TestVehicleState:
    """Tests for VehicleState data model."""

    def test_creation(self):
        """Test vehicle state creation."""
        state = VehicleState(
            vehicle_id="CAR-001",
            wallet_address="0x1234567890abcdef1234567890abcdef12345678",
        )
        assert state.vehicle_id == "CAR-001"
        assert state.speed == 0.0
        assert state.vehicle_status == VehicleStatus.NORMAL

    def test_to_dict(self):
        """Test state serialization."""
        state = VehicleState(
            vehicle_id="CAR-001",
            wallet_address="0x1234",
            speed=65.0,
            direction=Direction.NORTH,
        )
        d = state.to_dict()
        assert d["vehicle_id"] == "CAR-001"
        assert d["speed"] == 65.0
        assert d["direction"] == "NORTH"


class TestVehicle:
    """Tests for Vehicle class."""

    def test_creation(self):
        """Test vehicle creation."""
        v = Vehicle(
            vehicle_id="CAR-001",
            wallet_address="0xABCDEF1234567890ABCDEF1234567890ABCDEF12",
            private_key="0x" + "a" * 64,
        )
        assert v.vehicle_id == "CAR-001"
        assert v.wallet_address.startswith("0xABCDEF")
        assert v.get_state().speed == 0.0

    def test_update_state(self):
        """Test state update."""
        v = Vehicle(
            vehicle_id="CAR-001",
            wallet_address="0x1234",
            private_key="0x" + "a" * 64,
        )
        new_state = v.update_state(speed=60.0, direction=Direction.EAST)
        assert new_state.speed == 60.0
        assert new_state.direction == Direction.EAST

    def test_speed_cannot_be_negative(self):
        """Test that speed is clamped to minimum 0."""
        v = Vehicle(
            vehicle_id="CAR-001",
            wallet_address="0x1234",
            private_key="0x" + "a" * 64,
        )
        new_state = v.update_state(speed=-10.0)
        assert new_state.speed == 0.0

    def test_repr_does_not_expose_private_key(self):
        """Test that repr never shows private key."""
        v = Vehicle(
            vehicle_id="CAR-001",
            wallet_address="0x1234567890",
            private_key="0xSECRET_PRIVATE_KEY",
        )
        r = repr(v)
        assert "SECRET" not in r
        assert "PRIVATE_KEY" not in r
        assert "CAR-001" in r

    def test_private_key_accessible(self):
        """Test that private key is accessible via property."""
        key = "0x" + "a" * 64
        v = Vehicle(
            vehicle_id="CAR-001",
            wallet_address="0x1234",
            private_key=key,
        )
        assert v.private_key == key


class TestVehicleSimulator:
    """Tests for VehicleSimulator."""

    def setup_method(self):
        """Set up test vehicles."""
        self.vehicles = [
            Vehicle(
                vehicle_id=f"CAR-00{i+1}",
                wallet_address=f"0x{i+1:040x}",
                private_key="0x" + f"{i+1:064x}",
                initial_speed=50.0,
            )
            for i in range(3)
        ]
        self.config = SimConfig()
        self.config.TICK_INTERVAL = 1.0

    def test_tick_updates_vehicles(self):
        """Test that tick updates all vehicles."""
        sim = VehicleSimulator(self.vehicles, self.config)
        initial_positions = [v.get_state().position for v in self.vehicles]

        sim.tick()

        # At least some vehicles should have moved
        moved = False
        for v, init_pos in zip(self.vehicles, initial_positions):
            if v.get_state().position != init_pos:
                moved = True
                break
        assert moved, "At least one vehicle should have moved"

    def test_multiple_ticks(self):
        """Test multiple simulation ticks."""
        sim = VehicleSimulator(self.vehicles, self.config)
        for _ in range(5):
            sim.tick()
        assert sim.tick_count == 5

    def test_callback_called(self):
        """Test that tick callbacks are called."""
        callback_count = [0]

        def counter(tick):
            callback_count[0] += 1

        sim = VehicleSimulator(self.vehicles, self.config)
        sim.on_tick(counter)
        sim.tick()
        assert callback_count[0] == 1

    def test_force_accident(self):
        """Test manual accident trigger."""
        sim = VehicleSimulator(self.vehicles, self.config)
        sim.force_accident(self.vehicles[0])

        state = self.vehicles[0].get_state()
        assert state.vehicle_status == VehicleStatus.EMERGENCY
        assert state.speed == 0
        assert state.brake_status is True
