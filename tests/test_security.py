"""Security tests for DecentraV2V.

Tests:
- Fake vehicle identity spoofing
- Message tampering
- Hash mismatch detection
- Replay attack prevention
- Duplicate event prevention
- Expired event rejection
"""

import time

from app.crypto.hashing import (
    encode_emergency_payload,
    generate_event_id,
    sha256_hash,
)
from app.crypto.signing import sign_data
from app.crypto.verification import (
    verify_emergency_message,
    verify_hash,
    verify_signature,
)
from app.emergency.verifier import EmergencyVerifier, VerificationConfig
from app.models.emergency import EmergencyMessage
from eth_account import Account


class TestFakeVehicle:
    """Tests for fake vehicle identity spoofing."""

    def setup_method(self):
        """Set up real and fake accounts."""
        self.real_key = "0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d"
        self.real_account = Account.from_key(self.real_key)

        self.fake_key = "0x6cbed15c793ce57650b9877cf6fa156fbef513c4e6134f022a85b1ffdd59b2a1"
        self.fake_account = Account.from_key(self.fake_key)

        self.verifier = EmergencyVerifier(
            vehicle_id="CAR-002",
            config=VerificationConfig(check_blockchain=False),
        )

    def test_fake_vehicle_rejected(self):
        """Test that a fake vehicle cannot impersonate a real one."""
        # Real vehicle signs
        event_id = generate_event_id(self.real_account.address, time.time(), 42)
        payload = encode_emergency_payload(
            event_id=bytes.fromhex(event_id[2:]),
            vehicle_address=self.real_account.address,
            latitude=12.9716,
            longitude=77.5946,
            speed=65.0,
            severity=3,
            timestamp=int(time.time()),
        )
        data_hash = sha256_hash(payload)
        real_signature = sign_data(data_hash, self.real_key)

        # Fake vehicle tries to use real vehicle's address
        fake_msg = EmergencyMessage(
            event_id=event_id,
            payload=payload,
            data_hash=data_hash,
            signature="0x" + real_signature if not real_signature.startswith("0x") else real_signature,
            vehicle_address=self.fake_account.address,  # Claims fake address
            vehicle_id="CAR-001",
            timestamp=time.time(),
            ttl=3,
            hop_count=0,
        )

        result = self.verifier.verify(fake_msg)
        assert result.verified is False
        assert "SIGNATURE" in result.reason or "UNAUTHORIZED" in result.reason


class TestTampering:
    """Tests for message tampering detection."""

    def setup_method(self):
        """Set up test accounts."""
        self.private_key = "0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d"
        self.account = Account.from_key(self.private_key)
        self.verifier = EmergencyVerifier(
            vehicle_id="CAR-002",
            config=VerificationConfig(check_blockchain=False),
        )

    def test_location_tampering(self):
        """Test that location tampering is detected."""
        event_id = generate_event_id(self.account.address, time.time(), 100)

        # Original
        original_payload = encode_emergency_payload(
            event_id=bytes.fromhex(event_id[2:]),
            vehicle_address=self.account.address,
            latitude=12.9716,
            longitude=77.5946,
            speed=65.0,
            severity=3,
            timestamp=int(time.time()),
        )
        original_hash = sha256_hash(original_payload)
        signature = sign_data(original_hash, self.private_key)

        # Tampered location
        tampered_payload = encode_emergency_payload(
            event_id=bytes.fromhex(event_id[2:]),
            vehicle_address=self.account.address,
            latitude=13.0000,  # Changed
            longitude=77.0000,  # Changed
            speed=65.0,
            severity=3,
            timestamp=int(time.time()),
        )

        msg = EmergencyMessage(
            event_id=event_id,
            payload=tampered_payload,
            data_hash=original_hash,  # Original hash
            signature="0x" + signature if not signature.startswith("0x") else signature,
            vehicle_address=self.account.address,
            vehicle_id="CAR-001",
            timestamp=time.time(),
            ttl=3,
            hop_count=0,
        )

        result = self.verifier.verify(msg)
        assert result.verified is False
        assert "HASH" in result.reason

    def test_severity_tampering(self):
        """Test that severity tampering is detected."""
        event_id = generate_event_id(self.account.address, time.time(), 200)
        ts = int(time.time())

        original_payload = encode_emergency_payload(
            event_id=bytes.fromhex(event_id[2:]),
            vehicle_address=self.account.address,
            latitude=12.9716,
            longitude=77.5946,
            speed=65.0,
            severity=1,  # WARNING
            timestamp=ts,
        )
        original_hash = sha256_hash(original_payload)
        signature = sign_data(original_hash, self.private_key)

        # Tampered severity
        tampered_payload = encode_emergency_payload(
            event_id=bytes.fromhex(event_id[2:]),
            vehicle_address=self.account.address,
            latitude=12.9716,
            longitude=77.5946,
            speed=65.0,
            severity=3,  # Changed to CRITICAL
            timestamp=ts,
        )

        msg = EmergencyMessage(
            event_id=event_id,
            payload=tampered_payload,
            data_hash=original_hash,
            signature="0x" + signature if not signature.startswith("0x") else signature,
            vehicle_address=self.account.address,
            vehicle_id="CAR-001",
            timestamp=time.time(),
            ttl=3,
            hop_count=0,
        )

        result = self.verifier.verify(msg)
        assert result.verified is False
        assert "HASH" in result.reason


class TestReplayAttack:
    """Tests for replay attack prevention."""

    def setup_method(self):
        """Set up test data."""
        self.private_key = "0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d"
        self.account = Account.from_key(self.private_key)
        self.verifier = EmergencyVerifier(
            vehicle_id="CAR-002",
            config=VerificationConfig(check_blockchain=False),
        )

    def test_replay_rejected(self):
        """Test that replayed messages are rejected."""
        event_id = generate_event_id(self.account.address, time.time(), 300)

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

        msg = EmergencyMessage(
            event_id=event_id,
            payload=payload,
            data_hash=data_hash,
            signature="0x" + signature if not signature.startswith("0x") else signature,
            vehicle_address=self.account.address,
            vehicle_id="CAR-001",
            timestamp=time.time(),
            ttl=3,
            hop_count=0,
        )

        # First verification — passes
        result1 = self.verifier.verify(msg)
        assert result1.verified is True

        # Second verification — replay rejected
        result2 = self.verifier.verify(msg)
        assert result2.verified is False
        assert "DUPLICATE" in result2.reason


class TestExpiredEvent:
    """Tests for expired event rejection."""

    def setup_method(self):
        """Set up test data."""
        self.private_key = "0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d"
        self.account = Account.from_key(self.private_key)
        self.verifier = EmergencyVerifier(
            vehicle_id="CAR-002",
            config=VerificationConfig(
                check_blockchain=False,
                freshness_window=60,  # 60 seconds
            ),
        )

    def test_expired_event_rejected(self):
        """Test that expired events are rejected."""
        event_id = generate_event_id(self.account.address, time.time() - 300, 400)

        payload = encode_emergency_payload(
            event_id=bytes.fromhex(event_id[2:]),
            vehicle_address=self.account.address,
            latitude=12.9716,
            longitude=77.5946,
            speed=65.0,
            severity=3,
            timestamp=int(time.time() - 300),  # 5 minutes ago
        )
        data_hash = sha256_hash(payload)
        signature = sign_data(data_hash, self.private_key)

        msg = EmergencyMessage(
            event_id=event_id,
            payload=payload,
            data_hash=data_hash,
            signature="0x" + signature if not signature.startswith("0x") else signature,
            vehicle_address=self.account.address,
            vehicle_id="CAR-001",
            timestamp=time.time() - 300,  # Old timestamp
            ttl=3,
            hop_count=0,
        )

        result = self.verifier.verify(msg)
        assert result.verified is False
        assert "EXPIRED" in result.reason or "FRESHNESS" in result.reason


class TestTTLLimit:
    """Tests for TTL limit enforcement."""

    def setup_method(self):
        """Set up test data."""
        self.private_key = "0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d"
        self.account = Account.from_key(self.private_key)
        self.verifier = EmergencyVerifier(
            vehicle_id="CAR-005",
            config=VerificationConfig(check_blockchain=False),
        )

    def test_ttl_exceeded_rejected(self):
        """Test that messages exceeding TTL are rejected."""
        event_id = generate_event_id(self.account.address, time.time(), 500)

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

        msg = EmergencyMessage(
            event_id=event_id,
            payload=payload,
            data_hash=data_hash,
            signature="0x" + signature if not signature.startswith("0x") else signature,
            vehicle_address=self.account.address,
            vehicle_id="CAR-001",
            timestamp=time.time(),
            ttl=3,
            hop_count=3,  # Already at max hops
        )

        result = self.verifier.verify(msg)
        assert result.verified is False
        assert "TTL" in result.reason
