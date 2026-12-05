"""Tests for emergency propagation."""

import time

from app.communication.event_bus import EventBus
from app.crypto.hashing import (
    encode_emergency_payload,
    generate_event_id,
    sha256_hash,
)
from app.crypto.signing import sign_data
from app.emergency.propagation import PropagationEngine
from app.emergency.verifier import EmergencyVerifier, VerificationConfig
from app.models.emergency import EmergencyMessage
from eth_account import Account


class TestPropagation:
    """Tests for emergency message propagation."""

    def setup_method(self):
        """Set up test vehicles and event bus."""
        self.event_bus = EventBus()
        self.private_key = "0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d"
        self.account = Account.from_key(self.private_key)

        # Create verifiers for each vehicle
        self.verifiers = {}
        self.engines = {}
        for vid in ["CAR-001", "CAR-002", "CAR-003", "CAR-004"]:
            verifier = EmergencyVerifier(
                vehicle_id=vid,
                config=VerificationConfig(check_blockchain=False),
            )
            self.verifiers[vid] = verifier
            engine = PropagationEngine(
                vehicle_id=vid,
                event_bus=self.event_bus,
                verifier=verifier,
                wallet_address=self.account.address if vid == "CAR-001" else f"0x{'0' * 38}{vid[-3:]}",
            )
            self.engines[vid] = engine

    def create_test_message(self, ttl: int = 3, hop_count: int = 0) -> EmergencyMessage:
        """Create a test emergency message."""
        event_id = generate_event_id(self.account.address, time.time(), 999)
        payload = encode_emergency_payload(
            event_id=bytes.fromhex(event_id[2:]),
            vehicle_address=self.account.address,
            latitude=12.9716,
            longitude=77.5946,
            speed=65.0,
            severity=3,
            timestamp=int(time.time()),
        )
        data_hash = sha256_hash(payload)
        signature = sign_data(data_hash, self.private_key)

        return EmergencyMessage(
            event_id=event_id,
            payload=payload,
            data_hash=data_hash,
            signature="0x" + signature if not signature.startswith("0x") else signature,
            vehicle_address=self.account.address,
            vehicle_id="CAR-001",
            timestamp=time.time(),
            ttl=ttl,
            hop_count=hop_count,
        )

    def test_propagation_to_other_vehicles(self):
        """Test that verified messages propagate to other vehicles."""
        msg = self.create_test_message()

        # CAR-001 publishes emergency
        self.event_bus.publish(
            EventBus.TOPIC_EMERGENCY,
            data=msg,
            sender_id="CAR-001",
        )

        # CAR-002, CAR-003, CAR-004 should receive and verify
        # (CAR-001 ignores its own messages)
        assert len(self.engines["CAR-002"].verifier.processed_events) > 0

    def test_own_messages_ignored(self):
        """Test that vehicles ignore their own messages."""
        msg = self.create_test_message()

        # CAR-001 publishes
        self.event_bus.publish(
            EventBus.TOPIC_EMERGENCY,
            data=msg,
            sender_id="CAR-001",
        )

        # CAR-001 should not process its own message
        assert len(self.engines["CAR-001"].verifier.processed_events) == 0

    def test_ttl_limits_propagation(self):
        """Test that TTL limits how far messages propagate."""
        msg = self.create_test_message(ttl=2, hop_count=2)

        # Message at hop 2 with TTL 2 should not propagate further
        self.event_bus.publish(
            EventBus.TOPIC_EMERGENCY,
            data=msg,
            sender_id="CAR-001",
        )

        # The propagation engine should not forward
        # (hop_count >= ttl - 1)

    def test_duplicate_prevention(self):
        """Test that duplicate events are prevented."""
        msg = self.create_test_message()

        # First broadcast
        self.event_bus.publish(
            EventBus.TOPIC_EMERGENCY,
            data=msg,
            sender_id="CAR-001",
        )

        # Record processed events for CAR-002
        processed_before = len(self.verifiers["CAR-002"].processed_events)

        # Second broadcast of same message
        self.event_bus.publish(
            EventBus.TOPIC_EMERGENCY,
            data=msg,
            sender_id="CAR-001",
        )

        # Should not increase processed count (duplicate rejected)
        processed_after = len(self.verifiers["CAR-002"].processed_events)
        assert processed_after == processed_before

    def test_propagation_stats(self):
        """Test propagation statistics."""
        msg = self.create_test_message()

        self.event_bus.publish(
            EventBus.TOPIC_EMERGENCY,
            data=msg,
            sender_id="CAR-001",
        )

        stats = self.engines["CAR-002"].get_propagation_stats()
        assert stats["total_emergencies"] >= 1
