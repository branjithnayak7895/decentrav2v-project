"""Tests for accident detection."""

from app.models.vehicle import VehicleStatus
from app.vehicles.accident_detector import AccidentDetector, DetectionConfig
from app.vehicles.vehicle import Vehicle


class TestAccidentDetector:
    """Tests for AccidentDetector."""

    def setup_method(self):
        """Set up detector and vehicle."""
        self.detector = AccidentDetector(DetectionConfig(
            minimum_speed=40.0,
            critical_deceleration=-8.0,
            minimum_impact_g=5.0,
            consecutive_frames_required=1,  # Simplify for testing
        ))
        self.vehicle = Vehicle(
            vehicle_id="CAR-001",
            wallet_address="0x1234567890123456789012345678901234567890",
            private_key="0x" + "a" * 64,
            initial_speed=60.0,
        )

    def test_normal_driving_no_accident(self):
        """Test that normal driving doesn't trigger accident."""
        self.vehicle.update_state(
            speed=60.0,
            acceleration=0.5,
            vehicle_status=VehicleStatus.NORMAL,
        )
        result = self.detector.analyze(self.vehicle, impact_g=0.0)
        assert result.detected is False

    def test_hard_braking_no_impact(self):
        """Test that hard braking without impact doesn't trigger."""
        self.vehicle.update_state(
            speed=60.0,
            acceleration=-10.0,
            vehicle_status=VehicleStatus.BRAKING,
        )
        result = self.detector.analyze(self.vehicle, impact_g=2.0)
        assert result.detected is False

    def test_critical_accident(self):
        """Test critical accident detection."""
        self.vehicle.update_state(
            speed=90.0,
            acceleration=-12.0,
            vehicle_status=VehicleStatus.BRAKING,
        )
        result = self.detector.analyze(self.vehicle, impact_g=12.0)
        assert result.detected is True
        assert result.severity == "CRITICAL"

    def test_major_accident(self):
        """Test major accident detection."""
        self.vehicle.update_state(
            speed=62.0,
            acceleration=-9.0,
            vehicle_status=VehicleStatus.BRAKING,
        )
        result = self.detector.analyze(self.vehicle, impact_g=7.5)
        assert result.detected is True
        assert result.severity == "MAJOR"

    def test_warning_level(self):
        """Test warning level detection."""
        self.vehicle.update_state(
            speed=45.0,
            acceleration=-8.5,
            vehicle_status=VehicleStatus.BRAKING,
        )
        result = self.detector.analyze(self.vehicle, impact_g=5.5)
        assert result.detected is True
        assert result.severity == "WARNING"

    def test_below_minimum_speed(self):
        """Test that low speed prevents detection."""
        self.vehicle.update_state(
            speed=20.0,  # Below minimum of 40
            acceleration=-12.0,
            vehicle_status=VehicleStatus.BRAKING,
        )
        result = self.detector.analyze(self.vehicle, impact_g=10.0)
        assert result.detected is False

    def test_already_in_emergency(self):
        """Test that already-in-emergency vehicles are detected."""
        self.vehicle.update_state(
            vehicle_status=VehicleStatus.EMERGENCY,
        )
        result = self.detector.analyze(self.vehicle, impact_g=0.0)
        assert result.detected is True
        assert result.severity == "CRITICAL"

    def test_false_positive_prevention(self):
        """Test consecutive frame requirement."""
        detector = AccidentDetector(DetectionConfig(
            minimum_speed=40.0,
            critical_deceleration=-8.0,
            minimum_impact_g=5.0,
            consecutive_frames_required=2,  # Need 2 frames
        ))
        self.vehicle.update_state(
            speed=65.0,
            acceleration=-12.0,
            vehicle_status=VehicleStatus.BRAKING,
        )

        # First frame — not detected yet
        result1 = detector.analyze(self.vehicle, impact_g=8.0)
        assert result1.detected is False

        # Second frame — detected
        result2 = detector.analyze(self.vehicle, impact_g=8.0)
        assert result2.detected is True
