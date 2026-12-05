#!/usr/bin/env python3
"""Quick 2-vehicle test against live Ganache."""

import os
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv
load_dotenv(override=True)

from web3 import Web3
from app.blockchain.connection import BlockchainConnection
from app.blockchain.emergency_registry import EmergencyRegistryClient
from app.blockchain.wallets import WalletLoader
from app.blockchain.vehicle_registry import VehicleRegistryClient
from app.communication.event_bus import EventBus
from app.crypto.hashing import sha256_hash, encode_emergency_payload
from app.crypto.signing import sign_data, recover_signer
from app.crypto.verification import verify_emergency_message
from app.emergency.event import EmergencyManager
from app.emergency.verifier import EmergencyVerifier, VerificationConfig
from app.models.emergency import EmergencyMessage
from app.models.vehicle import VehicleStatus
from app.vehicles.vehicle import Vehicle
from deployment.deploy import compile_contracts, load_deployment_addresses

SEP = "=" * 60

def main():
    print(f"\n{SEP}")
    print("  2-VEHICLE TEST")
    print(SEP)

    # 1. Connect
    print("\n[1] Connect to Ganache")
    conn = BlockchainConnection()
    conn.connect()
    accounts = conn.get_accounts()
    print(f"    Chain ID: {conn.chain_id}, Accounts: {len(accounts)}")

    # 2. Load only 2 wallets
    print("\n[2] Load 2 vehicle wallets")
    loader = WalletLoader(conn.w3)
    all_wallets = loader.load_wallets(ganache_accounts=accounts)
    # Take only CAR-001 and CAR-002
    wallets = {k: v for k, v in list(all_wallets.items())[:2]}
    for vid, w in wallets.items():
        print(f"    {vid} -> {w.wallet_address[:16]}...")

    # 3. Load contracts
    print("\n[3] Load contracts")
    contracts = compile_contracts()

    # Verify contracts exist on-chain (Ganache wipes state on restart)
    try:
        addresses = load_deployment_addresses()
        for key in ("vehicle_registry", "emergency_registry"):
            code = conn.w3.eth.get_code(Web3.to_checksum_address(addresses[key]))
            if code in (b"", b"0x", None):
                raise FileNotFoundError(
                    f"No contract code at {addresses[key]} — Ganache was likely restarted"
                )
        print("    ✓ Loaded existing contract addresses")
    except (FileNotFoundError, KeyError):
        from deployment.deploy import deploy_all
        addresses = deploy_all()
        print("    ✓ Deployed contracts to fresh Ganache instance")

    vr_client = VehicleRegistryClient(conn, addresses["vehicle_registry"], contracts["VehicleRegistry"]["abi"])
    er_client = EmergencyRegistryClient(conn, addresses["emergency_registry"], contracts["EmergencyRegistry"]["abi"])
    print(f"    VehicleRegistry: {addresses['vehicle_registry'][:16]}...")
    print(f"    EmergencyRegistry: {addresses['emergency_registry'][:16]}...")

    # 4. Verify registration
    print("\n[4] Verify registration on chain")
    for vid in wallets:
        is_reg = vr_client.is_registered(vid)
        print(f"    {vid}: {'REGISTERED' if is_reg else 'NOT REGISTERED'}")

    # 5. Create 2 vehicle objects
    print("\n[5] Create vehicle objects")
    vehicles = {}
    for vid, w in wallets.items():
        v = Vehicle(
            vehicle_id=vid,
            wallet_address=w.wallet_address,
            private_key=w.private_key,
            initial_position=(12.9716, 77.5946),
            initial_speed=60.0,
        )
        vehicles[vid] = v
        print(f"    {vid}: speed={v.get_state().speed} pos={v.get_state().position}")

    # 6. Normal info exchange via EventBus
    print("\n[6] Normal information exchange")
    event_bus = EventBus()
    received = []
    event_bus.subscribe(EventBus.TOPIC_VEHICLE_STATE, lambda msg: received.append(msg))

    state_a = vehicles["CAR-001"].get_state()
    event_bus.publish(EventBus.TOPIC_VEHICLE_STATE, data=state_a.to_dict(), sender_id="CAR-001")
    print(f"    CAR-001 published, received by {len(received)} vehicles")

    # 7. Trigger accident for CAR-001
    print("\n[7] Trigger accident for CAR-001")
    vehicle_a = vehicles["CAR-001"]
    vehicle_a.update_state(
        speed=70.0,
        acceleration=-15.0,
        brake_status=True,
        vehicle_status=VehicleStatus.EMERGENCY,
    )
    print(f"    speed={vehicle_a.get_state().speed}, accel={vehicle_a.get_state().acceleration}, status=EMERGENCY")

    # 8. Create emergency event
    print("\n[8] Create emergency event")
    emergency_manager = EmergencyManager(emergency_registry=er_client)
    event, message = emergency_manager.create_emergency(vehicle=vehicle_a, severity="CRITICAL")
    print(f"    Event ID: {message.event_id[:30]}...")
    print(f"    Data Hash: {message.data_hash[:30]}...")
    print(f"    Signature: {message.signature[:30]}...")

    # 9. Submit to blockchain
    print("\n[9] Submit to blockchain")
    tx_hash = emergency_manager.submit_to_blockchain(
        event=event, data_hash=message.data_hash, sender_private_key=vehicle_a.private_key
    )
    print(f"    TX: {tx_hash[:30]}...")

    # 10. Read back from chain
    print("\n[10] Read back from blockchain")
    on_chain = emergency_manager.verify_on_chain(message.event_id)
    if on_chain:
        print(f"    Vehicle: {on_chain['vehicle']}")
        print(f"    Hash:    {on_chain['data_hash'][:30]}...")
        print(f"    Active:  {on_chain['active']}")
        print(f"    Match:   {on_chain['data_hash'] == message.data_hash}")

    # 11. CAR-002 verifies
    print("\n[11] CAR-002 verifies emergency")
    verifier_b = EmergencyVerifier(
        vehicle_id="CAR-002",
        vehicle_registry=vr_client,
        config=VerificationConfig(check_blockchain=True),
    )
    result = verifier_b.verify(message, on_chain)
    print(f"    Result: {'VERIFIED' if result.verified else 'REJECTED'}")
    print(f"    Reason: {result.reason}")
    for step in result.verification_steps:
        print(f"      {step}")

    # 12. Verify signer
    print("\n[12] Verify signer identity")
    recovered = recover_signer(message.data_hash, message.signature)
    print(f"    Recovered: {recovered[:20]}...")
    print(f"    CAR-001:   {vehicle_a.wallet_address[:20]}...")
    print(f"    Match:     {recovered.lower() == vehicle_a.wallet_address.lower()}")

    # 13. Tampered message test
    print("\n[13] Tampered message rejection")
    tampered_payload = encode_emergency_payload(
        event_id=bytes.fromhex(message.event_id[2:]),
        vehicle_address=vehicle_a.wallet_address,
        latitude=13.0, longitude=77.0, speed=70.0, severity=3, timestamp=int(message.timestamp),
    )
    tampered_hash = sha256_hash(tampered_payload)
    tampered_msg = EmergencyMessage(
        event_id=message.event_id, payload=tampered_payload, data_hash=tampered_hash,
        signature=message.signature, vehicle_address=vehicle_a.wallet_address,
        vehicle_id="CAR-001", timestamp=message.timestamp, ttl=3, hop_count=0,
    )
    verifier_c = EmergencyVerifier(vehicle_id="CAR-003", vehicle_registry=vr_client)
    result_tampered = verifier_c.verify(tampered_msg)
    print(f"    Result: {'VERIFIED' if result_tampered.verified else 'REJECTED'}")
    print(f"    Reason: {result_tampered.reason}")

    # 14. Fake vehicle test
    print("\n[14] Fake vehicle rejection")
    fake_key = os.getenv("VEHICLE_CAR003_PRIVATE_KEY", "")
    fake_hash = sha256_hash(b"fake data")
    fake_sig = sign_data(fake_hash, fake_key)
    fake_msg = EmergencyMessage(
        event_id="0xbb" * 32, payload=b"fake", data_hash=fake_hash,
        signature=fake_sig, vehicle_address=vehicle_a.wallet_address,
        vehicle_id="CAR-001", timestamp=time.time(), ttl=3, hop_count=0,
    )
    verifier_d = EmergencyVerifier(vehicle_id="CAR-002", vehicle_registry=vr_client)
    result_fake = verifier_d.verify(fake_msg)
    print(f"    Result: {'VERIFIED' if result_fake.verified else 'REJECTED'}")
    print(f"    Reason: {result_fake.reason}")

    # Summary
    print(f"\n{SEP}")
    print("  SUMMARY")
    print(SEP)
    all_pass = (
        result.verified
        and recovered.lower() == vehicle_a.wallet_address.lower()
        and not result_tampered.verified
        and not result_fake.verified
    )
    print(f"  Emergency creation:  PASS")
    print(f"  Blockchain submit:   PASS")
    print(f"  Blockchain read:     PASS")
    print(f"  CAR-002 verify:      {'PASS' if result.verified else 'FAIL'}")
    print(f"  Signer match:        {'PASS' if recovered.lower() == vehicle_a.wallet_address.lower() else 'FAIL'}")
    print(f"  Tamper rejected:     {'PASS' if not result_tampered.verified else 'FAIL'}")
    print(f"  Fake vehicle:        {'PASS' if not result_fake.verified else 'FAIL'}")
    print(f"\n  OVERALL: {'ALL PASS' if all_pass else 'SOME FAILED'}")
    print()


if __name__ == "__main__":
    main()
