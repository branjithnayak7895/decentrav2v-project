#!/usr/bin/env python3
"""Run a single vehicle in its own terminal.

Usage:
    Terminal 1: python scripts/run_broker.py
    Terminal 2: python scripts/run_vehicle.py CAR-001
    Terminal 3: python scripts/run_vehicle.py CAR-002
    Terminal 4: python scripts/run_vehicle.py CAR-003

The vehicle connects to:
1. Ganache (blockchain) for wallet and contract interaction
2. WebSocket broker for vehicle-to-vehicle communication
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Optional

# Fix Unicode encoding on Windows
if sys.stdout.encoding and sys.stdout.encoding.lower() != 'utf-8':
    sys.stdout.reconfigure(encoding='utf-8')
if sys.stderr.encoding and sys.stderr.encoding.lower() != 'utf-8':
    sys.stderr.reconfigure(encoding='utf-8')

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv

load_dotenv(override=True)

from web3 import Web3

from app.blockchain.connection import BlockchainConnection
from app.blockchain.emergency_registry import EmergencyRegistryClient
from app.blockchain.vehicle_registry import VehicleRegistryClient
from app.blockchain.wallets import WalletLoader
from app.communication.network_event_bus import NetworkEventBus
from app.crypto.hashing import (
    encode_emergency_payload,
    generate_event_id,
    sha256_hash,
)
from app.crypto.signing import sign_data, recover_signer
from app.crypto.verification import verify_emergency_message
from app.emergency.event import EmergencyManager
from app.emergency.verifier import EmergencyVerifier, VerificationConfig
from app.models.emergency import EmergencyMessage
from app.models.vehicle import VehicleStatus
from app.vehicles.vehicle import Vehicle
from deployment.deploy import compile_contracts, load_deployment_addresses

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("vehicle-runner")

SEP = "=" * 60


def print_header(title: str) -> None:
    print(f"\n{SEP}")
    print(f"  {title}")
    print(SEP)


class VehicleRunner:
    """Runs a single vehicle as an independent process."""

    def __init__(
        self,
        vehicle_id: str,
        broker_url: str = "ws://127.0.0.1:8765",
        accident_after_ticks: int = 5,
        state_publish_interval: float = 2.0,
    ):
        self.vehicle_id = vehicle_id
        self.broker_url = broker_url
        self.accident_after_ticks = accident_after_ticks
        self.state_publish_interval = state_publish_interval

        # Components (initialized in setup)
        self.connection: Optional[BlockchainConnection] = None
        self.vehicle: Optional[Vehicle] = None
        self.event_bus: Optional[NetworkEventBus] = None
        self.emergency_manager: Optional[EmergencyManager] = None
        self.verifier: Optional[EmergencyVerifier] = None
        self.vr_client: Optional[VehicleRegistryClient] = None
        self.er_client: Optional[EmergencyRegistryClient] = None

        self._tick_count = 0
        self._running = False

    async def setup(self) -> bool:
        """Set up the vehicle's blockchain connection and components."""
        try:
            # Step 1: Connect to Ganache
            print_header(f"[{self.vehicle_id}] Connecting to Ganache")
            self.connection = BlockchainConnection()
            self.connection.connect()
            accounts = self.connection.get_accounts()
            print(f"  Connected. Chain ID: {self.connection.chain_id}")

            # Step 2: Load wallets
            print_header(f"[{self.vehicle_id}] Loading Wallets")
            loader = WalletLoader(self.connection.w3)
            all_wallets = loader.load_wallets(ganache_accounts=accounts)

            if self.vehicle_id not in all_wallets:
                print(f"  ERROR: {self.vehicle_id} not found in wallets!")
                print(f"  Available: {list(all_wallets.keys())}")
                return False

            wallet = all_wallets[self.vehicle_id]
            print(f"  {self.vehicle_id} -> {wallet.wallet_address[:20]}...")

            # Step 3: Load contracts
            print_header(f"[{self.vehicle_id}] Loading Contracts")
            contracts = compile_contracts()

            # Verify contracts exist on-chain (Ganache wipes state on restart)
            need_deploy = False
            try:
                addresses = load_deployment_addresses()
                for key in ("vehicle_registry", "emergency_registry"):
                    code = self.connection.w3.eth.get_code(
                        Web3.to_checksum_address(addresses[key])
                    )
                    if code in (b"", b"0x", None):
                        raise FileNotFoundError(
                            f"No contract code at {addresses[key]} — "
                            "Ganache was likely restarted"
                        )
                print("  ✓ Loaded existing contract addresses")
            except (FileNotFoundError, KeyError):
                from deployment.deploy import deploy_all
                addresses = deploy_all()
                print("  ✓ Deployed contracts to fresh Ganache instance")

            self.vr_client = VehicleRegistryClient(
                connection=self.connection,
                contract_address=addresses["vehicle_registry"],
                abi=contracts["VehicleRegistry"]["abi"],
            )
            self.er_client = EmergencyRegistryClient(
                connection=self.connection,
                contract_address=addresses["emergency_registry"],
                abi=contracts["EmergencyRegistry"]["abi"],
            )
            print(f"  VehicleRegistry: {addresses['vehicle_registry'][:20]}...")
            print(f"  EmergencyRegistry: {addresses['emergency_registry'][:20]}...")

            # Step 4: Verify registration
            try:
                is_registered = self.vr_client.is_registered(self.vehicle_id)
            except Exception:
                # Contract might need redeployment if address was stale
                print("  ⚠ Contract call failed — redeploying contracts...")
                from deployment.deploy import deploy_all
                addresses = deploy_all()
                self.vr_client = VehicleRegistryClient(
                    connection=self.connection,
                    contract_address=addresses["vehicle_registry"],
                    abi=contracts["VehicleRegistry"]["abi"],
                )
                self.er_client = EmergencyRegistryClient(
                    connection=self.connection,
                    contract_address=addresses["emergency_registry"],
                    abi=contracts["EmergencyRegistry"]["abi"],
                )
                is_registered = self.vr_client.is_registered(self.vehicle_id)
            if not is_registered:
                print(f"  Registration: ✗ NOT registered — registering now...")
                # Auto-register vehicles
                deployer_key = os.getenv("VEHICLE_CAR001_PRIVATE_KEY", "")
                if deployer_key:
                    try:
                        results = self.vr_client.register_vehicles_batch(
                            {vid: w.wallet_address for vid, w in all_wallets.items()},
                            deployer_key,
                        )
                        print(f"  ✓ Registered {len(results)} vehicles")
                        is_registered = self.vr_client.is_registered(self.vehicle_id)
                    except Exception as e:
                        print(f"  ⚠ Registration failed: {e}")
                        print(f"  Continuing anyway...")
                else:
                    print(f"  ⚠ No deployer key available")
            else:
                print(f"  Registration: ✓ Registered")

            # Step 5: Create vehicle object
            print_header(f"[{self.vehicle_id}] Creating Vehicle Object")
            self.vehicle = Vehicle(
                vehicle_id=self.vehicle_id,
                wallet_address=wallet.wallet_address,
                private_key=wallet.private_key,
                initial_position=(
                    12.9716 + (ord(self.vehicle_id[-1]) - ord("1")) * 0.002,
                    77.5946 + (ord(self.vehicle_id[-1]) - ord("1")) * 0.002,
                ),
                initial_speed=50.0,
            )
            print(f"  Created: {self.vehicle}")

            # Step 6: Create emergency components
            self.emergency_manager = EmergencyManager(
                emergency_registry=self.er_client,
            )
            self.verifier = EmergencyVerifier(
                vehicle_id=self.vehicle_id,
                vehicle_registry=self.vr_client,
                config=VerificationConfig(
                    check_blockchain=True,
                ),
            )

            print(f"\n  ✓ Setup complete for {self.vehicle_id}")
            return True

        except Exception as e:
            logger.error("Setup failed: %s", e, exc_info=True)
            return False

    async def connect_broker(self) -> bool:
        """Connect to the WebSocket message broker."""
        print_header(f"[{self.vehicle_id}] Connecting to Broker")
        try:
            self.event_bus = NetworkEventBus(broker_url=self.broker_url)
            await self.event_bus.connect()
            print(f"  Connected to broker at {self.broker_url}")

            # Subscribe to emergency topic
            self.event_bus.subscribe(
                NetworkEventBus.TOPIC_EMERGENCY, self._on_emergency_received
            )
            self.event_bus.subscribe(
                NetworkEventBus.TOPIC_VEHICLE_STATE, self._on_state_received
            )
            print(f"  Subscribed to: emergency, vehicle_state")
            return True
        except Exception as e:
            logger.error("Broker connection failed: %s", e)
            return False

    def _on_emergency_received(self, msg) -> None:
        """Handle received emergency message with detailed logging."""
        sender = msg.sender_id
        if sender == self.vehicle_id:
            return  # Ignore our own messages

        print(f"\n{'─' * 60}")
        print(f"  ⚡ [{self.vehicle_id}] EMERGENCY RECEIVED from {sender}")
        print(f"{'─' * 60}")

        # Reconstruct EmergencyMessage from dict
        data = msg.data
        if not isinstance(data, dict):
            print(f"  Received non-dict emergency data, skipping verification")
            return

        # ── Step 1: Deserialize the message ──────────────────────────────
        print(f"\n  [Step 1] Deserializing message...")
        payload_bytes = bytes.fromhex(data.get("payload_hex", ""))
        emergency_msg = EmergencyMessage(
            event_id=data.get("event_id", ""),
            payload=payload_bytes,
            data_hash=data.get("data_hash", ""),
            signature=data.get("signature", ""),
            vehicle_address=data.get("vehicle_address", ""),
            vehicle_id=data.get("vehicle_id", ""),
            timestamp=data.get("timestamp", 0),
            ttl=data.get("ttl", 3),
            hop_count=data.get("hop_count", 0),
        )
        print(f"    Event ID:    {emergency_msg.event_id[:32]}...")
        print(f"    From:        {emergency_msg.vehicle_id} ({emergency_msg.vehicle_address[:16]}...)")
        print(f"    Timestamp:   {emergency_msg.timestamp:.0f}")
        print(f"    TTL:         {emergency_msg.ttl} hops")

        # ── Step 2: Inspect payload ─────────────────────────────────────
        print(f"\n  [Step 2] Payload inspection...")
        print(f"    Raw bytes:   {len(payload_bytes)} bytes (ABI-encoded)")
        print(f"    Hex preview: {payload_bytes[:32].hex()}...")

        # ── Step 3: Compute SHA-256 hash ────────────────────────────────
        print(f"\n  [Step 3] Computing SHA-256 hash...")
        computed_hash = sha256_hash(payload_bytes)
        print(f"    Computed:    {computed_hash[:40]}...")
        print(f"    Claimed:     {emergency_msg.data_hash[:40]}...")
        hash_match = computed_hash.lower() == emergency_msg.data_hash.lower()
        if hash_match:
            print(f"    Hash match:  ✓ YES — payload integrity verified")
        else:
            print(f"    Hash match:  ✗ NO — payload may have been tampered!")

        # ── Step 4: Verify digital signature ────────────────────────────
        print(f"\n  [Step 4] Verifying ECDSA signature...")
        try:
            recovered = recover_signer(emergency_msg.data_hash, emergency_msg.signature)
            print(f"    Recovered signer:  {recovered[:20]}...")
            print(f"    Claimed sender:    {emergency_msg.vehicle_address[:20]}...")
            sig_match = recovered.lower() == emergency_msg.vehicle_address.lower()
            if sig_match:
                print(f"    Signature valid:   ✓ YES — sender identity confirmed")
            else:
                print(f"    Signature valid:   ✗ NO — sender impersonation detected!")
        except Exception as e:
            print(f"    Signature error:   {e}")

        # ── Step 5: Full verification (all 12 steps) ────────────────────
        print(f"\n  [Step 5] Running full verification pipeline...")
        result = self.verifier.verify(emergency_msg)

        # ── Summary ─────────────────────────────────────────────────────
        print(f"\n  {'═' * 50}")
        if result.verified:
            print(f"  ✓ VERIFIED — Emergency from {emergency_msg.vehicle_id} is AUTHENTIC")
        else:
            print(f"  ✗ REJECTED — Reason: {result.reason}")
        print(f"  {'═' * 50}")

        print(f"\n  Verification steps:")
        for i, step in enumerate(result.verification_steps, 1):
            print(f"    {i:2d}. {step}")

    def _on_state_received(self, msg) -> None:
        """Handle received vehicle state update."""
        sender = msg.sender_id
        if sender == self.vehicle_id:
            return  # Ignore our own messages

        data = msg.data
        if isinstance(data, dict):
            speed = data.get("speed", "?")
            print(
                f"  📡 [{self.vehicle_id}] State from {sender}: "
                f"speed={speed} km/h"
            )

    async def _publish_state(self) -> None:
        """Publish current vehicle state."""
        if not self.event_bus or not self.vehicle:
            return

        state = self.vehicle.get_state()
        await self.event_bus.publish(
            topic=NetworkEventBus.TOPIC_VEHICLE_STATE,
            data=state.to_dict(),
            sender_id=self.vehicle_id,
        )

    async def trigger_accident(self) -> None:
        """Trigger an accident and broadcast emergency with detailed steps."""
        if not self.vehicle:
            return

        print_header(f"[{self.vehicle_id}] TRIGGERING ACCIDENT")

        # Set accident conditions
        self.vehicle.update_state(
            speed=65.0,
            acceleration=-12.0,
            brake_status=True,
            vehicle_status=VehicleStatus.EMERGENCY,
        )
        print(f"  Speed: 65.0 km/h, Deceleration: -12.0 m/s², Status: EMERGENCY")

        # ── Step 1: Generate event ID ────────────────────────────────────
        print(f"\n  [Step 1] Generating unique event ID...")
        event, message = self.emergency_manager.create_emergency(
            vehicle=self.vehicle,
            severity="CRITICAL",
        )
        print(f"    Event ID:  {message.event_id[:42]}...")
        print(f"    Vehicle:   {event.vehicle_id}")
        print(f"    Severity:  {event.severity.name}")
        print(f"    Location:  {event.location}")
        print(f"    Nonce:     {event.nonce}")

        # ── Step 2: Show payload ─────────────────────────────────────────
        print(f"\n  [Step 2] Canonical payload (ABI-encoded)...")
        print(f"    Size:      {len(message.payload)} bytes")
        print(f"    Hex:       {message.payload[:32].hex()}...")

        # ── Step 3: Show SHA-256 hash ────────────────────────────────────
        print(f"\n  [Step 3] SHA-256 hash of payload...")
        print(f"    Hash:      {message.data_hash[:42]}...")

        # ── Step 4: Show signature ───────────────────────────────────────
        print(f"\n  [Step 4] ECDSA signature (signed with private key)...")
        print(f"    Signature: {message.signature[:42]}...")
        print(f"    Signed by: {message.vehicle_address[:20]}...")

        # ── Step 5: Submit to blockchain ──────────────────────────────────
        print(f"\n  [Step 5] Submitting to blockchain...")
        try:
            tx_hash = self.emergency_manager.submit_to_blockchain(
                event=event,
                data_hash=message.data_hash,
                sender_private_key=self.vehicle.private_key,
            )
            print(f"    TX Hash:   {tx_hash[:42]}...")
            print(f"    ✓ Recorded on blockchain")
        except Exception as e:
            print(f"    ⚠ Blockchain error: {e}")

        # ── Step 6: Broadcast via broker ──────────────────────────────────
        print(f"\n  [Step 6] Broadcasting emergency via broker...")
        message_data = {
            "event_id": message.event_id,
            "payload_hex": message.payload.hex(),
            "data_hash": message.data_hash,
            "signature": message.signature,
            "vehicle_address": message.vehicle_address,
            "vehicle_id": message.vehicle_id,
            "timestamp": message.timestamp,
            "ttl": message.ttl,
            "hop_count": message.hop_count,
        }

        await self.event_bus.publish(
            topic=NetworkEventBus.TOPIC_EMERGENCY,
            data=message_data,
            sender_id=self.vehicle_id,
        )
        print(f"    ✓ Emergency broadcast sent!")
        print(f"    Waiting for other vehicles to receive and verify...")

    async def run(self) -> None:
        """Run the vehicle's main loop."""
        self._running = True
        last_state_publish = 0.0

        print_header(f"[{self.vehicle_id}] Running (Ctrl+C to stop)")
        print(f"  State publish interval: {self.state_publish_interval}s")
        if self.accident_after_ticks > 0:
            print(f"  Will trigger accident after {self.accident_after_ticks} ticks")
        print()

        try:
            while self._running:
                now = time.time()

                # Publish state periodically
                if now - last_state_publish >= self.state_publish_interval:
                    await self._publish_state()
                    last_state_publish = now
                    self._tick_count += 1

                    # Check if it's time to trigger accident
                    if (
                        self.accident_after_ticks > 0
                        and self._tick_count >= self.accident_after_ticks
                    ):
                        await self.trigger_accident()
                        self.accident_after_ticks = 0  # Only once

                await asyncio.sleep(0.5)

        except asyncio.CancelledError:
            pass
        finally:
            self._running = False
            if self.event_bus:
                await self.event_bus.disconnect()
            print(f"\n  [{self.vehicle_id}] Stopped.")


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Run a single vehicle for multi-terminal DecentraV2V demo"
    )
    parser.add_argument(
        "vehicle_id",
        type=str,
        help="Vehicle ID to run (e.g., CAR-001, CAR-002)",
    )
    parser.add_argument(
        "--broker",
        type=str,
        default="ws://127.0.0.1:8765",
        help="WebSocket broker URL (default: ws://127.0.0.1:8765)",
    )
    parser.add_argument(
        "--accident-after",
        type=int,
        default=5,
        help="Trigger accident after N ticks (0=never, default: 5)",
    )
    parser.add_argument(
        "--state-interval",
        type=float,
        default=2.0,
        help="State publish interval in seconds (default: 2.0)",
    )

    args = parser.parse_args()

    runner = VehicleRunner(
        vehicle_id=args.vehicle_id,
        broker_url=args.broker,
        accident_after_ticks=args.accident_after,
        state_publish_interval=args.state_interval,
    )

    # Setup
    if not await runner.setup():
        print("Setup failed!")
        sys.exit(1)

    # Connect to broker
    if not await runner.connect_broker():
        print("Broker connection failed!")
        sys.exit(1)

    # Run
    try:
        await runner.run()
    except KeyboardInterrupt:
        print(f"\n[{args.vehicle_id}] Shutting down...")


if __name__ == "__main__":
    asyncio.run(main())
