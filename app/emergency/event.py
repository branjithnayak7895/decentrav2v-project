"""Emergency event creation and blockchain submission.

Creates emergency events from accidents, generates hashes and signatures,
and submits them to the blockchain.
"""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass, field
from typing import Optional

from app.blockchain.emergency_registry import EmergencyRegistryClient
from app.crypto.hashing import encode_emergency_payload, generate_event_id, sha256_hash
from app.crypto.signing import sign_data
from app.models.emergency import EmergencyEvent, EmergencyMessage, EmergencySeverity
from app.vehicles.vehicle import Vehicle

logger = logging.getLogger(__name__)


@dataclass
class EmergencyManager:
    """Manages emergency event lifecycle.

    Responsibilities:
    1. Create emergency events from vehicle accidents
    2. Generate SHA-256 hashes
    3. Create ECDSA signatures
    4. Submit to blockchain
    5. Broadcast through EventBus
    """

    emergency_registry: EmergencyRegistryClient
    default_ttl: int = 3
    freshness_window: int = 300  # seconds

    def create_emergency(
        self,
        vehicle: Vehicle,
        severity: str = "CRITICAL",
    ) -> tuple[EmergencyEvent, EmergencyMessage]:
        """Create a complete emergency event from an accident.

        Args:
            vehicle: The vehicle that had the accident.
            severity: Severity level (WARNING, MAJOR, CRITICAL).

        Returns:
            Tuple of (EmergencyEvent, EmergencyMessage).
        """
        # Generate unique event ID
        timestamp = time.time()
        nonce = random.randint(0, 2**256 - 1)
        event_id = generate_event_id(vehicle.wallet_address, timestamp, nonce)

        # Map severity string to enum value
        severity_map = {
            "WARNING": EmergencySeverity.WARNING,
            "MAJOR": EmergencySeverity.MAJOR,
            "CRITICAL": EmergencySeverity.CRITICAL,
        }
        severity_enum = severity_map.get(severity, EmergencySeverity.CRITICAL)

        # Create emergency event
        state = vehicle.get_state()
        event = EmergencyEvent(
            event_id=event_id,
            vehicle_id=vehicle.vehicle_id,
            vehicle_address=vehicle.wallet_address,
            location=state.position,
            speed=state.speed,
            severity=severity_enum,
            timestamp=timestamp,
            nonce=nonce,
        )

        # Generate canonical payload
        event_id_bytes = bytes.fromhex(event_id[2:])
        payload_bytes = encode_emergency_payload(
            event_id=event_id_bytes,
            vehicle_address=vehicle.wallet_address,
            latitude=state.position[0],
            longitude=state.position[1],
            speed=state.speed,
            severity=severity_enum.value,
            timestamp=int(timestamp),
        )

        # Generate SHA-256 hash
        data_hash = sha256_hash(payload_bytes)

        # Sign with vehicle's private key
        signature = sign_data(data_hash, vehicle.private_key)

        # Create emergency message
        message = EmergencyMessage(
            event_id=event_id,
            payload=payload_bytes,
            data_hash=data_hash,
            signature="0x" + signature if not signature.startswith("0x") else signature,
            vehicle_address=vehicle.wallet_address,
            vehicle_id=vehicle.vehicle_id,
            timestamp=timestamp,
            ttl=self.default_ttl,
            hop_count=0,
        )

        logger.info(
            "Emergency created for %s: event=%s severity=%s",
            vehicle.vehicle_id,
            event_id[:18] + "...",
            severity,
        )

        return event, message

    def submit_to_blockchain(
        self,
        event: EmergencyEvent,
        data_hash: str,
        sender_private_key: str,
    ) -> str:
        """Submit an emergency event to the blockchain.

        Args:
            event: The emergency event data.
            data_hash: SHA-256 hash of the payload.
            sender_private_key: Private key of the originating vehicle.

        Returns:
            Transaction hash from the blockchain.
        """
        severity_value = event.severity.value

        try:
            tx_hash = self.emergency_registry.create_emergency(
                event_id=event.event_id,
                data_hash=data_hash,
                severity=severity_value,
                sender_private_key=sender_private_key,
                sender_address=event.vehicle_address,
            )
            logger.info(
                "Emergency %s submitted to blockchain (tx: %s)",
                event.event_id[:18] + "...",
                tx_hash[:16] + "...",
            )
            return tx_hash
        except Exception as e:
            logger.error(
                "Failed to submit emergency to blockchain: %s",
                e,
            )
            raise

    def verify_on_chain(self, event_id: str) -> Optional[dict]:
        """Verify an emergency exists and is valid on the blockchain.

        Args:
            event_id: The event identifier.

        Returns:
            Emergency record from blockchain, or None if not found.
        """
        try:
            record = self.emergency_registry.get_emergency(event_id)
            return record
        except Exception as e:
            logger.error("Blockchain verification failed: %s", e)
            return None
