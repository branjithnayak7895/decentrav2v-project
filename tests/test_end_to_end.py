"""End-to-end integration test for DecentraV2V.

Tests the complete flow:
Vehicle → Accident → Event → Hash → Signature → Verification → Propagation
"""

import time

from app.communication.event_bus import EventBus
from app.crypto.hashing import (
    encode_emergency_payload,
    generate_event_id,
    sha256_hash,
)
from app.crypto.signing import sign_data
from app.crypto.verification import verify_emergency_message
from app.emergency.event import EmergencyManager
from app.emergency.propagation import PropagationEngine
from app.emergency.verifier import EmergencyVerifier, VerificationConfig
from app.models.emergency import EmergencyMessage, EmergencySeverity
from app.models.vehicle import VehicleStatus
from app.vehicles.vehicle import Vehicle
from eth_account import Account


class TestEndToEnd:
    """End-to-end integration tests."""

    def setup_method(self):
        """Set up the complete system."""
        # Create vehicle
        self.private_key = "0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d"
        self.account = Account.from_key(self.private_key)

        self.vehicle_a = Vehicle(
            vehicle_id="CAR-001",
            wallet_address=self.account.address,
            private_key=self.private_key,
            initial_speed=65.0,
        )

        # Create event bus
        self.event_bus = EventBus()

        # Create verifiers for receiving vehicles
        self.verifier_b = EmergencyVerifier(
            vehicle_id="CAR-002",
            config=VerificationConfig(check_blockchain=False),
        )
        self.verifier_c = EmergencyVerifier(
            vehicle_id="CAR-003",
            config=VerificationConfig(check_blockchain=False),
        )

        # Create propagation engines
        self.engine_b = PropagationEngine(
            vehicle_id="CAR-002",
            event_bus=self.event_bus,
            verifier=self.verifier_b,
        )
        self.engine_c = PropagationEngine(
            vehicle_id="CAR-003",
            event_bus=self.event_bus,
            verifier=self.verifier_c,
        )

    def test_complete_flow(self):
        """Test the complete emergency flow without blockchain."""
        # Step 1: Vehicle has accident
        self.vehicle_a.update_state(
            speed=65.0,
            acceleration=-12.0,
            brake_status=True,
            vehicle_status=VehicleStatus.EMERGENCY,
        )
        state = self.vehicle_a.get_state()
        assert state.vehicle_status == VehicleStatus.EMERGENCY

        # Step 2: Create emergency event
        timestamp = time.time()
        nonce = 12345
        event_id = generate_event_id(self.vehicle_a.wallet_address, timestamp, nonce)
        assert event_id.startswith("0x")

        # Step 3: Create canonical payload
        event_id_bytes = bytes.fromhex(event_id[2:])
        payload = encode_emergency_payload(
            event_id=event_id_bytes,
            vehicle_address=self.vehicle_a.wallet_address,
            latitude=state.position[0],
            longitude=state.position[1],
            speed=state.speed,
            severity=EmergencySeverity.CRITICAL.value,
            timestamp=int(timestamp),
        )
        assert len(payload) > 0

        # Step 4: Generate SHA-256 hash
        data_hash = sha256_hash(payload)
        assert data_hash.startswith("0x")
        assert len(data_hash) == 66

        # Step 5: Sign with private key
        signature = sign_data(data_hash, self.private_key)
        assert len(signature) > 0

        # Step 6: Create emergency message
        message = EmergencyMessage(
            event_id=event_id,
            payload=payload,
            data_hash=data_hash,
            signature="0x" + signature if not signature.startswith("0x") else signature,
            vehicle_address=self.vehicle_a.wallet_address,
            vehicle_id="CAR-001",
            timestamp=timestamp,
            ttl=3,
            hop_count=0,
        )

        # Step 7: CAR-002 verifies independently (without EventBus propagation)
        result_b = self.verifier_b.verify(message)
        assert result_b.verified is True, f"CAR-002 verification failed: {result_b.reason}"

        # Step 8: CAR-003 verifies independently
        result_c = self.verifier_c.verify(message)
        assert result_c.verified is True, f"CAR-003 verification failed: {result_c.reason}"

        # Step 9: Broadcast through EventBus (propagation)
        self.event_bus.publish(
            EventBus.TOPIC_EMERGENCY,
            data=message,
            sender_id="CAR-001",
        )

        # Step 10: Verify hash integrity
        assert verify_emergency_message(
            payload, data_hash, signature, self.vehicle_a.wallet_address
        )[0] is True

    def test_tampered_message_rejected(self):
        """Test that tampered messages are rejected in the full flow."""
        # Create valid message
        event_id = generate_event_id(self.vehicle_a.wallet_address, time.time(), 999)
        payload = encode_emergency_payload(
            event_id=bytes.fromhex(event_id[2:]),
            vehicle_address=self.vehicle_a.wallet_address,
            latitude=12.9716,
            longitude=77.5946,
            speed=65.0,
            severity=3,
            timestamp=int(time.time()),
        )
        data_hash = sha256_hash(payload)
        signature = sign_data(data_hash, self.private_key)

        # Tamper with payload
        tampered_payload = encode_emergency_payload(
            event_id=bytes.fromhex(event_id[2:]),
            vehicle_address=self.vehicle_a.wallet_address,
            latitude=13.0000,  # Changed
            longitude=77.0000,  # Changed
            speed=65.0,
            severity=3,
            timestamp=int(time.time()),
        )

        msg = EmergencyMessage(
            event_id=event_id,
            payload=tampered_payload,
            data_hash=data_hash,
            signature="0x" + signature if not signature.startswith("0x") else signature,
            vehicle_address=self.vehicle_a.wallet_address,
            vehicle_id="CAR-001",
            timestamp=time.time(),
            ttl=3,
            hop_count=0,
        )

        result = self.verifier_b.verify(msg)
        assert result.verified is False
        assert "HASH" in result.reason

    def test_fake_vehicle_rejected(self):
        """Test that fake vehicles are rejected in the full flow."""
        fake_key = "0x6cbed15c793ce57650b9877cf6fa156fbef513c4e6134f022a85b1ffdd59b2a1"
        fake_account = Account.from_key(fake_key)

        # Fake vehicle signs its own message but claims to be CAR-001
        fake_hash = sha256_hash(b"fake data")
        fake_signature = sign_data(fake_hash, fake_key)

        msg = EmergencyMessage(
            event_id="0x" + "aa" * 32,
            payload=b"fake payload",
            data_hash=fake_hash,
            signature="0x" + fake_signature if not fake_signature.startswith("0x") else fake_signature,
            vehicle_address=self.vehicle_a.wallet_address,  # Claims CAR-001
            vehicle_id="CAR-001",
            timestamp=time.time(),
            ttl=3,
            hop_count=0,
        )

        result = self.verifier_b.verify(msg)
        assert result.verified is False
        assert "SIGNATURE" in result.reason or "HASH" in result.reason

    def test_replay_attack_rejected(self):
        """Test that replayed messages are rejected."""
        event_id = generate_event_id(self.vehicle_a.wallet_address, time.time(), 777)
        payload = encode_emergency_payload(
            event_id=bytes.fromhex(event_id[2:]),
            vehicle_address=self.vehicle_a.wallet_address,
            latitude=12.9716,
            longitude=77.5946,
            speed=65.0,
            severity=3,
            timestamp=int(time.time()),
        )
        data_hash = sha256_hash(payload)
        signature = sign_data(data_hash, self.private_key)

        msg = EmergencyMessage(
            event_id=event_id,
            payload=payload,
            data_hash=data_hash,
            signature="0x" + signature if not signature.startswith("0x") else signature,
            vehicle_address=self.vehicle_a.wallet_address,
            vehicle_id="CAR-001",
            timestamp=time.time(),
            ttl=3,
            hop_count=0,
        )

        # First verification — passes
        result1 = self.verifier_b.verify(msg)
        assert result1.verified is True

        # Replay — rejected
        result2 = self.verifier_b.verify(msg)
        assert result2.verified is False
        assert "DUPLICATE" in result2.reason
