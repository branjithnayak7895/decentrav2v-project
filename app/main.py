"""Main application entry point for DecentraV2V.

Orchestrates:
1. Blockchain connection and contract deployment
2. Vehicle creation and registration
3. Simulation loop
4. Accident detection
5. Emergency event creation and propagation
"""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

from dotenv import load_dotenv

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.blockchain.connection import BlockchainConnection
from app.blockchain.emergency_registry import EmergencyRegistryClient
from app.blockchain.vehicle_registry import VehicleRegistryClient
from app.blockchain.wallets import WalletLoader
from app.communication.event_bus import EventBus
from app.crypto.hashing import generate_event_id
from app.emergency.event import EmergencyManager
from app.emergency.propagation import PropagationEngine
from app.emergency.verifier import EmergencyVerifier, VerificationConfig
from app.models.emergency import EmergencyMessage
from app.models.vehicle import Direction, VehicleStatus
from app.vehicles.accident_detector import AccidentDetector, DetectionConfig
from app.vehicles.simulator import SimConfig, VehicleSimulator
from app.vehicles.vehicle import Vehicle

logger = logging.getLogger(__name__)


class DecentraV2VApp:
    """Main application controller for DecentraV2V."""

    def __init__(self):
        """Initialize the application."""
        load_dotenv(override=True)

        # Core components
        self.connection: Optional[BlockchainConnection] = None
        self.wallet_loader: Optional[WalletLoader] = None
        self.event_bus: Optional[EventBus] = None
        self.simulator: Optional[VehicleSimulator] = None
        self.accident_detector: Optional[AccidentDetector] = None
        self.emergency_manager: Optional[EmergencyManager] = None

        # Vehicles
        self.vehicles: Dict[str, Vehicle] = {}
        self.propagation_engines: Dict[str, PropagationEngine] = {}
        self.verifiers: Dict[str, EmergencyVerifier] = {}

        # Blockchain clients
        self.vehicle_registry_client: Optional[VehicleRegistryClient] = None
        self.emergency_registry_client: Optional[EmergencyRegistryClient] = None

        # State
        self._running = False
        self._emergency_count = 0

        logger.info("DecentraV2VApp initialized")

    def setup(self) -> bool:
        """Set up the entire system.

        Returns:
            True if setup succeeded, False otherwise.
        """
        logger.info("=" * 60)
        logger.info("DecentraV2V — Setting up system...")
        logger.info("=" * 60)

        try:
            # Step 1: Connect to Ganache
            logger.info("[1/6] Connecting to Ganache...")
            self.connection = BlockchainConnection()
            self.connection.connect()
            logger.info("✓ Connected to Ganache")

            # Step 2: Load wallets
            logger.info("[2/6] Loading vehicle wallets...")
            self.wallet_loader = WalletLoader(self.connection.w3)
            accounts = self.connection.get_accounts()
            self.wallets = self.wallet_loader.load_wallets(ganache_accounts=accounts)
            logger.info("✓ Loaded %d vehicle wallets", len(self.wallets))

            # Step 3: Deploy or load contracts
            logger.info("[3/6] Loading smart contracts...")
            self._load_contracts()
            logger.info("✓ Smart contracts loaded")

            # Step 4: Register vehicles on blockchain
            logger.info("[4/6] Registering vehicles on blockchain...")
            self._register_vehicles()
            logger.info("✓ Vehicles registered")

            # Step 5: Create vehicles and simulators
            logger.info("[5/6] Creating vehicle simulator...")
            self._create_vehicles()
            self._create_simulator()
            self._create_emergency_components()
            logger.info("✓ Vehicles and simulators created")

            # Step 6: Start information exchange
            logger.info("[6/6] Starting event bus...")
            self.event_bus = EventBus()
            self._setup_event_bus()
            logger.info("✓ Event bus started")

            logger.info("=" * 60)
            logger.info("✓ SYSTEM SETUP COMPLETE")
            logger.info("=" * 60)

            return True

        except Exception as e:
            logger.error("Setup failed: %s", e, exc_info=True)
            return False

    def _load_contracts(self) -> None:
        """Load or deploy smart contracts."""
        from deployment.deploy import (
            compile_contracts,
            load_deployment_addresses,
            deploy_all,
        )

        try:
            addresses = load_deployment_addresses()
            logger.info("Loaded existing contract addresses")
        except FileNotFoundError:
            logger.info("No existing deployment found, deploying contracts...")
            addresses = deploy_all()

        # Compile contracts for ABIs
        contracts = compile_contracts()

        # Create vehicle registry client
        self.vehicle_registry_client = VehicleRegistryClient(
            connection=self.connection,
            contract_address=addresses["vehicle_registry"],
            abi=contracts["VehicleRegistry"]["abi"],
        )

        # Create emergency registry client
        self.emergency_registry_client = EmergencyRegistryClient(
            connection=self.connection,
            contract_address=addresses["emergency_registry"],
            abi=contracts["EmergencyRegistry"]["abi"],
        )

    def _register_vehicles(self) -> None:
        """Register all vehicles on the blockchain."""
        from eth_account import Account

        # Get deployer private key from environment
        deployer_key = os.getenv("VEHICLE_CAR001_PRIVATE_KEY", "")
        if not deployer_key:
            raise ValueError("VEHICLE_CAR001_PRIVATE_KEY not set in .env")

        vehicles_to_register = {}
        for vid, wallet in self.wallets.items():
            vehicles_to_register[vid] = wallet.wallet_address

        self.vehicle_registry_client.register_vehicles_batch(
            vehicles_to_register,
            owner_private_key=deployer_key,
        )

    def _create_vehicles(self) -> None:
        """Create Vehicle objects with wallet identities."""
        for vid, wallet in self.wallets.items():
            vehicle = Vehicle(
                vehicle_id=vid,
                wallet_address=wallet.wallet_address,
                private_key=wallet.private_key,
                initial_position=(
                    12.9716 + (ord(vid[-1]) - ord('1')) * 0.002,
                    77.5946 + (ord(vid[-1]) - ord('1')) * 0.002,
                ),
                initial_speed=40.0 + (ord(vid[-1]) - ord('1')) * 5,
            )
            self.vehicles[vid] = vehicle

    def _create_simulator(self) -> None:
        """Create the vehicle simulator."""
        config = SimConfig()
        config.TICK_INTERVAL = float(os.getenv("SIMULATION_TICK_INTERVAL", "1.0"))

        self.simulator = VehicleSimulator(
            vehicles=list(self.vehicles.values()),
            config=config,
        )

        # Create accident detector
        self.accident_detector = AccidentDetector(DetectionConfig())

    def _create_emergency_components(self) -> None:
        """Create emergency management components."""
        # Create emergency manager
        self.emergency_manager = EmergencyManager(
            emergency_registry=self.emergency_registry_client,
            default_ttl=int(os.getenv("EMERGENCY_TTL", "3")),
            freshness_window=int(os.getenv("FRESHNESS_WINDOW_SECONDS", "300")),
        )

        # Create verifiers and propagation engines for each vehicle
        for vid, vehicle in self.vehicles.items():
            verifier = EmergencyVerifier(
                vehicle_id=vid,
                vehicle_registry=self.vehicle_registry_client,
                config=VerificationConfig(
                    freshness_window=int(os.getenv("FRESHNESS_WINDOW_SECONDS", "300")),
                ),
            )
            self.verifiers[vid] = verifier

    def _setup_event_bus(self) -> None:
        """Set up the event bus with vehicle subscriptions."""
        # Create propagation engines
        for vid, vehicle in self.vehicles.items():
            engine = PropagationEngine(
                vehicle_id=vid,
                event_bus=self.event_bus,
                verifier=self.verifiers[vid],
                wallet_address=vehicle.wallet_address,
            )
            self.propagation_engines[vid] = engine

    def trigger_accident(
        self,
        vehicle_id: str,
        severity: str = "CRITICAL",
    ) -> Optional[EmergencyMessage]:
        """Manually trigger an accident for a vehicle.

        Args:
            vehicle_id: The vehicle to trigger accident for.
            severity: Severity level.

        Returns:
            The emergency message, or None if failed.
        """
        if vehicle_id not in self.vehicles:
            logger.error("Vehicle %s not found", vehicle_id)
            return None

        vehicle = self.vehicles[vehicle_id]

        # Force accident state
        self.simulator.force_accident(vehicle, severity)

        # Create emergency event
        event, message = self.emergency_manager.create_emergency(
            vehicle=vehicle,
            severity=severity,
        )

        # Submit to blockchain
        try:
            tx_hash = self.emergency_manager.submit_to_blockchain(
                event=event,
                data_hash=message.data_hash,
                sender_private_key=vehicle.private_key,
            )
            logger.info("Emergency submitted to blockchain: tx=%s", tx_hash[:16])
        except Exception as e:
            logger.error("Blockchain submission failed: %s", e)
            logger.info("Continuing with event bus propagation only...")

        # Broadcast through event bus
        self.event_bus.publish(
            topic=EventBus.TOPIC_EMERGENCY,
            data=message,
            sender_id=vehicle_id,
        )

        self._emergency_count += 1

        # Update session state for dashboard
        import streamlit as st
        if hasattr(st, 'session_state'):
            emergency_record = {
                "event_id": event.event_id,
                "vehicle_id": event.vehicle_id,
                "severity": event.severity.name,
                "data_hash": message.data_hash,
                "timestamp": event.timestamp,
                "verification_status": "PENDING",
                "propagation_status": "PENDING",
            }
            st.session_state.emergencies.append(emergency_record)

        return message

    def run_simulation(self, ticks: int = 10) -> None:
        """Run the simulation for a number of ticks.

        Args:
            ticks: Number of simulation ticks to run.
        """
        logger.info("Running simulation for %d ticks...", ticks)

        for i in range(ticks):
            self.simulator.tick()

            # Check for accidents
            for vid, vehicle in self.vehicles.items():
                state = vehicle.get_state()
                if state.vehicle_status == VehicleStatus.EMERGENCY:
                    # Already in emergency, skip detection
                    continue

                # Simulate impact for hard braking vehicles
                impact_g = 0.0
                if state.acceleration < -8.0:
                    impact_g = abs(state.acceleration) / 9.81 * 1.5

                result = self.accident_detector.analyze(vehicle, impact_g)
                if result.detected and result.severity != "NONE":
                    logger.info("Auto-detected accident for %s", vid)
                    self.trigger_accident(vid, result.severity)

            # Update dashboard state
            self._update_dashboard_state()

            time.sleep(0.1)  # Brief pause for readability

    def _update_dashboard_state(self) -> None:
        """Update Streamlit session state with current vehicle data."""
        try:
            import streamlit as st
            if hasattr(st, 'session_state'):
                for vid, vehicle in self.vehicles.items():
                    state = vehicle.get_state()
                    st.session_state.vehicles[vid] = state.to_dict()
        except ImportError:
            pass

    def get_status(self) -> dict:
        """Get current application status."""
        return {
            "connected": self.connection.is_connected() if self.connection else False,
            "vehicles": len(self.vehicles),
            "wallets": len(self.wallets),
            "emergencies": self._emergency_count,
            "propagation_stats": {
                vid: engine.get_propagation_stats()
                for vid, engine in self.propagation_engines.items()
            },
        }


def main():
    """Main entry point."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    app = DecentraV2VApp()

    if app.setup():
        logger.info("System ready!")
        logger.info("Use app.trigger_accident('CAR-001') to simulate an emergency")
        logger.info("Use app.run_simulation(ticks=10) to run simulation")
    else:
        logger.error("System setup failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
