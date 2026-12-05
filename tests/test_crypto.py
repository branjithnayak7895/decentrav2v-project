"""Tests for cryptographic operations."""

from app.crypto.hashing import (
    encode_emergency_payload,
    generate_event_id,
    sha256_hash,
)
from app.crypto.signing import recover_signer, sign_data
from app.crypto.verification import (
    verify_emergency_message,
    verify_hash,
    verify_signature,
)
from eth_account import Account


class TestHashing:
    """Tests for SHA-256 hashing."""

    def test_sha256_deterministic(self):
        """Test that hashing is deterministic."""
        data = b"test data for hashing"
        hash1 = sha256_hash(data)
        hash2 = sha256_hash(data)
        assert hash1 == hash2

    def test_sha256_different_inputs(self):
        """Test that different inputs produce different hashes."""
        hash1 = sha256_hash(b"data1")
        hash2 = sha256_hash(b"data2")
        assert hash1 != hash2

    def test_sha256_prefix(self):
        """Test that SHA-256 hash has 0x prefix."""
        data = b"test data"
        result = sha256_hash(data)
        assert result.startswith("0x")
        assert len(result) == 66  # 0x + 64 hex chars

    def test_encode_emergency_payload(self):
        """Test ABI encoding of emergency payload."""
        event_id = b"\x01" * 32
        payload = encode_emergency_payload(
            event_id=event_id,
            vehicle_address="0x1234567890123456789012345678901234567890",
            latitude=12.9716,
            longitude=77.5946,
            speed=65.0,
            severity=3,
            timestamp=1700000000,
        )
        assert isinstance(payload, bytes)
        assert len(payload) > 0

    def test_encode_deterministic(self):
        """Test that encoding is deterministic."""
        event_id = b"\x01" * 32
        args = dict(
            event_id=event_id,
            vehicle_address="0x1234567890123456789012345678901234567890",
            latitude=12.9716,
            longitude=77.5946,
            speed=65.0,
            severity=3,
            timestamp=1700000000,
        )
        payload1 = encode_emergency_payload(**args)
        payload2 = encode_emergency_payload(**args)
        assert payload1 == payload2

    def test_tampered_data_different_hash(self):
        """Test that tampered data produces different hash."""
        event_id = b"\x01" * 32
        payload1 = encode_emergency_payload(
            event_id=event_id,
            vehicle_address="0x1234567890123456789012345678901234567890",
            latitude=12.9716,
            longitude=77.5946,
            speed=65.0,
            severity=3,
            timestamp=1700000000,
        )
        payload2 = encode_emergency_payload(
            event_id=event_id,
            vehicle_address="0x1234567890123456789012345678901234567890",
            latitude=13.0000,  # Changed
            longitude=77.0000,  # Changed
            speed=65.0,
            severity=3,
            timestamp=1700000000,
        )
        hash1 = sha256_hash(payload1)
        hash2 = sha256_hash(payload2)
        assert hash1 != hash2

    def test_generate_event_id(self):
        """Test event ID generation."""
        addr = "0x1234567890123456789012345678901234567890"
        eid1 = generate_event_id(addr, 1700000000, 12345)
        eid2 = generate_event_id(addr, 1700000000, 12346)
        assert eid1 != eid2  # Different nonces → different IDs

    def test_generate_event_id_format(self):
        """Test event ID format."""
        addr = "0x1234567890123456789012345678901234567890"
        eid = generate_event_id(addr, 1700000000, 42)
        assert eid.startswith("0x")
        assert len(eid) == 66  # 0x + 64 hex chars


class TestSigning:
    """Tests for ECDSA signing."""

    def setup_method(self):
        """Create test account."""
        self.private_key = "0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d"
        self.account = Account.from_key(self.private_key)

    def test_sign_and_recover(self):
        """Test that signing and recovery works."""
        data_hash = "0x" + "ab" * 32
        signature = sign_data(data_hash, self.private_key)
        recovered = recover_signer(data_hash, signature)
        assert recovered.lower() == self.account.address.lower()

    def test_signature_deterministic(self):
        """Test that same input produces same signature."""
        data_hash = "0x" + "cd" * 32
        sig1 = sign_data(data_hash, self.private_key)
        sig2 = sign_data(data_hash, self.private_key)
        assert sig1 == sig2

    def test_different_messages_different_signatures(self):
        """Test that different messages produce different signatures."""
        sig1 = sign_data("0x" + "aa" * 32, self.private_key)
        sig2 = sign_data("0x" + "bb" * 32, self.private_key)
        assert sig1 != sig2


class TestVerification:
    """Tests for hash and signature verification."""

    def setup_method(self):
        """Set up test data."""
        self.private_key = "0x4f3edf983ac636a65a842ce7c78d9aa706d3b113bce9c46f30d7d21715b23b1d"
        self.account = Account.from_key(self.private_key)

    def test_valid_hash_verification(self):
        """Test valid hash verification."""
        payload = b"test payload data"
        data_hash = sha256_hash(payload)
        assert verify_hash(payload, data_hash) is True

    def test_invalid_hash_verification(self):
        """Test invalid hash verification."""
        payload = b"test payload data"
        wrong_hash = sha256_hash(b"different data")
        assert verify_hash(payload, wrong_hash) is False

    def test_valid_signature_verification(self):
        """Test valid signature verification."""
        data_hash = sha256_hash(b"test data")
        signature = sign_data(data_hash, self.private_key)
        assert verify_signature(data_hash, signature, self.account.address) is True

    def test_invalid_signature_verification(self):
        """Test invalid signature verification (wrong address)."""
        data_hash = sha256_hash(b"test data")
        signature = sign_data(data_hash, self.private_key)
        # Wrong address
        assert verify_signature(data_hash, signature, "0x0000000000000000000000000000000000000001") is False

    def test_tampered_signature_verification(self):
        """Test that tampered signature fails."""
        data_hash = sha256_hash(b"test data")
        signature = sign_data(data_hash, self.private_key)
        # Tamper with signature
        tampered_sig = signature[:-4] + "ffff"
        assert verify_signature(data_hash, tampered_sig, self.account.address) is False

    def test_full_emergency_verification(self):
        """Test complete emergency message verification."""
        event_id = b"\x01" * 32
        payload = encode_emergency_payload(
            event_id=event_id,
            vehicle_address=self.account.address,
            latitude=12.9716,
            longitude=77.5946,
            speed=65.0,
            severity=3,
            timestamp=1700000000,
        )
        data_hash = sha256_hash(payload)
        signature = sign_data(data_hash, self.private_key)

        valid, reason = verify_emergency_message(
            payload, data_hash, signature, self.account.address
        )
        assert valid is True
        assert reason == "VERIFIED"

    def test_tampered_emergency_verification(self):
        """Test that tampered emergency fails full verification."""
        event_id = b"\x01" * 32
        payload = encode_emergency_payload(
            event_id=event_id,
            vehicle_address=self.account.address,
            latitude=12.9716,
            longitude=77.5946,
            speed=65.0,
            severity=3,
            timestamp=1700000000,
        )
        data_hash = sha256_hash(payload)
        signature = sign_data(data_hash, self.private_key)

        # Tamper with payload
        tampered_payload = encode_emergency_payload(
            event_id=event_id,
            vehicle_address=self.account.address,
            latitude=13.0000,  # Changed
            longitude=77.0000,  # Changed
            speed=65.0,
            severity=3,
            timestamp=1700000000,
        )

        valid, reason = verify_emergency_message(
            tampered_payload, data_hash, signature, self.account.address
        )
        assert valid is False
        assert "HASH_MISMATCH" in reason
