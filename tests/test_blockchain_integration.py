"""Live Ganache integration tests for VehicleRegistry and EmergencyRegistry.

These tests require a running Ganache instance at http://127.0.0.1:8545.
They are skipped if Ganache is not available.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from web3 import Web3

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from deployment.deploy import compile_contracts, load_deployment_addresses


def ganache_available() -> bool:
    """Check if Ganache is running."""
    try:
        w3 = Web3(Web3.HTTPProvider("http://127.0.0.1:8545"))
        return w3.is_connected()
    except Exception:
        return False


GANACHE_RUNNING = ganache_available()

pytestmark = pytest.mark.skipif(
    not GANACHE_RUNNING,
    reason="Ganache not running at http://127.0.0.1:8545",
)


@pytest.fixture(scope="module")
def w3():
    """Web3 connection to Ganache."""
    return Web3(Web3.HTTPProvider("http://127.0.0.1:8545"))


@pytest.fixture(scope="module")
def contracts():
    """Compiled contracts."""
    return compile_contracts()


@pytest.fixture(scope="module")
def addresses():
    """Deployed contract addresses."""
    return load_deployment_addresses()


@pytest.fixture(scope="module")
def vehicle_registry(w3, contracts, addresses):
    """VehicleRegistry contract instance."""
    return w3.eth.contract(
        address=Web3.to_checksum_address(addresses["vehicle_registry"]),
        abi=contracts["VehicleRegistry"]["abi"],
    )


@pytest.fixture(scope="module")
def emergency_registry(w3, contracts, addresses):
    """EmergencyRegistry contract instance."""
    return w3.eth.contract(
        address=Web3.to_checksum_address(addresses["emergency_registry"]),
        abi=contracts["EmergencyRegistry"]["abi"],
    )


class TestVehicleRegistryIntegration:
    """Live tests for VehicleRegistry contract."""

    def test_chain_id(self, w3):
        """Verify connected to correct chain."""
        assert w3.is_connected()
        assert w3.eth.chain_id == 1337

    def test_total_registered(self, vehicle_registry):
        """Verify total registered count."""
        count = vehicle_registry.functions.getRegisteredCount().call()
        assert count == 5

    @pytest.mark.parametrize(
        "vehicle_id,expected_index",
        [
            ("CAR-001", 0),
            ("CAR-002", 1),
            ("CAR-003", 2),
            ("CAR-004", 3),
            ("CAR-005", 4),
        ],
    )
    def test_vehicle_registered(self, vehicle_registry, w3, vehicle_id, expected_index):
        """Verify each vehicle is registered with correct address."""
        accounts = w3.eth.accounts
        vid_bytes = vehicle_id.encode("utf-8").ljust(32, b"\x00")

        is_reg = vehicle_registry.functions.isRegisteredVehicle(vid_bytes).call()
        assert is_reg, f"{vehicle_id} should be registered"

        addr = vehicle_registry.functions.getVehicleAddress(vid_bytes).call()
        assert addr.lower() == accounts[expected_index].lower()

    def test_reverse_lookup(self, vehicle_registry, w3):
        """Verify reverse lookup (address → vehicle ID)."""
        accounts = w3.eth.accounts
        vehicles = ["CAR-001", "CAR-002", "CAR-003", "CAR-004", "CAR-005"]

        for vid, addr in zip(vehicles, accounts[:5]):
            result = vehicle_registry.functions.getVehicleId(
                Web3.to_checksum_address(addr)
            ).call()
            decoded = result.rstrip(b"\x00").decode("utf-8")
            assert decoded == vid

    def test_unknown_vehicle_not_registered(self, vehicle_registry):
        """Verify unknown vehicle is not registered."""
        unknown = b"FAKE_VEHICLE" + b"\x00" * 20
        assert not vehicle_registry.functions.isRegisteredVehicle(unknown).call()

    def test_unknown_address_not_registered(self, vehicle_registry):
        """Verify unknown address is not registered."""
        fake = "0x0000000000000000000000000000000000000099"
        assert not vehicle_registry.functions.isRegisteredAddress(
            Web3.to_checksum_address(fake)
        ).call()


class TestEmergencyRegistryIntegration:
    """Live tests for EmergencyRegistry contract."""

    def test_emergency_exists(self, emergency_registry):
        """Verify at least one emergency exists on-chain."""
        total = emergency_registry.functions.getTotalEmergencies().call()
        assert total >= 1

    def test_emergency_read_back(self, emergency_registry):
        """Verify emergency can be read back from chain."""
        # Get the first emergency event
        event_filter = emergency_registry.events.EmergencyCreated.create_filter(
            from_block=0
        )
        events = event_filter.get_all_entries()
        assert len(events) >= 1

        ev = events[0]
        eid = ev["args"]["eventId"]
        vehicle = ev["args"]["vehicle"]
        data_hash = ev["args"]["dataHash"]

        # Read back
        record = emergency_registry.functions.getEmergency(eid).call()
        assert record[0] == vehicle  # vehicle address
        assert record[1] == data_hash  # data hash
        assert record[4] is True  # active

    def test_emergency_hash_matches_event(self, emergency_registry):
        """Verify on-chain hash matches the event emission hash."""
        event_filter = emergency_registry.events.EmergencyCreated.create_filter(
            from_block=0
        )
        events = event_filter.get_all_entries()
        assert len(events) >= 1

        ev = events[0]
        eid = ev["args"]["eventId"]
        emitted_hash = ev["args"]["dataHash"]

        record = emergency_registry.functions.getEmergency(eid).call()
        stored_hash = record[1]

        assert stored_hash == emitted_hash

    def test_emergency_severity(self, emergency_registry):
        """Verify emergency severity is CRITICAL (3)."""
        event_filter = emergency_registry.events.EmergencyCreated.create_filter(
            from_block=0
        )
        events = event_filter.get_all_entries()
        assert len(events) >= 1

        ev = events[0]
        eid = ev["args"]["eventId"]
        record = emergency_registry.functions.getEmergency(eid).call()
        assert record[3] == 3  # CRITICAL

    def test_emergency_vehicle_is_registered(
        self, emergency_registry, vehicle_registry
    ):
        """Verify the emergency creator is a registered vehicle."""
        event_filter = emergency_registry.events.EmergencyCreated.create_filter(
            from_block=0
        )
        events = event_filter.get_all_entries()
        assert len(events) >= 1

        vehicle_addr = events[0]["args"]["vehicle"]
        assert vehicle_registry.functions.isRegisteredAddress(vehicle_addr).call()

    def test_transaction_receipt(self, w3):
        """Verify transaction receipts are valid."""
        event_filter = w3.eth.contract(
            address=Web3.to_checksum_address(
                load_deployment_addresses()["emergency_registry"]
            ),
            abi=compile_contracts()["EmergencyRegistry"]["abi"],
        ).events.EmergencyCreated.create_filter(from_block=0)

        events = event_filter.get_all_entries()
        assert len(events) >= 1

        tx_hash = events[0]["transactionHash"]
        receipt = w3.eth.get_transaction_receipt(tx_hash)
        assert receipt.status == 1  # SUCCESS
        assert receipt.blockNumber > 0
        assert receipt.gasUsed > 0
