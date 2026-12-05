"""Streamlit dashboard for DecentraV2V — Live Interactive Showcase.

Connects to Ganache, loads vehicle wallets and smart contracts, and provides
interactive controls to trigger accidents, view verification steps, and
monitor blockchain activity in real-time.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

# ── Page config must be first Streamlit call ────────────────────────────
st.set_page_config(
    page_title="DecentraV2V Dashboard",
    page_icon="🚗",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Lazy imports (after page config) ────────────────────────────────────
from app.blockchain.connection import BlockchainConnection
from app.blockchain.emergency_registry import EmergencyRegistryClient
from app.blockchain.vehicle_registry import VehicleRegistryClient
from app.blockchain.wallets import WalletLoader
from app.communication.event_bus import EventBus
from app.crypto.hashing import (
    encode_emergency_payload,
    generate_event_id,
    sha256_hash,
)
from app.crypto.signing import recover_signer, sign_data
from app.crypto.verification import verify_emergency_message
from app.emergency.event import EmergencyManager
from app.emergency.propagation import PropagationEngine
from app.emergency.verifier import EmergencyVerifier, VerificationConfig
from app.models.emergency import EmergencyMessage, EmergencySeverity
from app.models.vehicle import Direction, VehicleStatus
from app.vehicles.vehicle import Vehicle


# ╔═══════════════════════════════════════════════════════════════════════╗
# ║  SESSION STATE HELPERS                                                ║
# ╚═══════════════════════════════════════════════════════════════════════╝

def init_session_state():
    """Initialize all session state keys."""
    defaults = {
        "initialized": False,
        "init_error": None,
        "vehicles": {},
        "wallets": {},
        "emergencies": [],
        "propagation_log": [],
        "verification_log": [],
        "blockchain_txs": [],
        "demo_step": 0,
        "demo_running": False,
        # Backend objects (not serializable, stored as-is)
        "connection": None,
        "vehicle_registry_client": None,
        "emergency_registry_client": None,
        "emergency_manager": None,
        "vehicle_objects": {},
        "verifiers": {},
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


# ╔═══════════════════════════════════════════════════════════════════════╗
# ║  SYSTEM INITIALIZATION                                                ║
# ╚═══════════════════════════════════════════════════════════════════════╝

def initialize_system():
    """Connect to Ganache, load wallets, contracts, register vehicles."""
    if st.session_state.initialized:
        return True

    try:
        # Step 1: Connect to Ganache
        connection = BlockchainConnection()
        connection.connect()
        st.session_state.connection = connection

        # Step 2: Load wallets
        wallet_loader = WalletLoader(connection.w3)
        accounts = connection.get_accounts()
        wallets = wallet_loader.load_wallets(ganache_accounts=accounts)
        st.session_state.wallets = {vid: w for vid, w in wallets.items()}

        # Step 3: Load contracts
        from deployment.deploy import compile_contracts, load_deployment_addresses

        try:
            addresses = load_deployment_addresses()
        except FileNotFoundError:
            from deployment.deploy import deploy_all
            addresses = deploy_all()

        contracts = compile_contracts()

        # Step 4: Create registry clients
        vr_client = VehicleRegistryClient(
            connection=connection,
            contract_address=addresses["vehicle_registry"],
            abi=contracts["VehicleRegistry"]["abi"],
        )
        er_client = EmergencyRegistryClient(
            connection=connection,
            contract_address=addresses["emergency_registry"],
            abi=contracts["EmergencyRegistry"]["abi"],
        )
        st.session_state.vehicle_registry_client = vr_client
        st.session_state.emergency_registry_client = er_client

        # Step 5: Register vehicles on blockchain
        import os
        from dotenv import load_dotenv
        load_dotenv()
        deployer_key = os.getenv("VEHICLE_CAR001_PRIVATE_KEY", "")
        if deployer_key:
            vehicles_to_register = {
                vid: w.wallet_address for vid, w in wallets.items()
            }
            try:
                vr_client.register_vehicles_batch(vehicles_to_register, deployer_key)
            except Exception:
                pass  # May already be registered

        # Step 6: Create Vehicle objects
        vehicle_objects = {}
        for vid, wallet in wallets.items():
            v = Vehicle(
                vehicle_id=vid,
                wallet_address=wallet.wallet_address,
                private_key=wallet.private_key,
                initial_position=(
                    12.9716 + (ord(vid[-1]) - ord("1")) * 0.002,
                    77.5946 + (ord(vid[-1]) - ord("1")) * 0.002,
                ),
                initial_speed=40.0 + (ord(vid[-1]) - ord("1")) * 5,
            )
            vehicle_objects[vid] = v
        st.session_state.vehicle_objects = vehicle_objects

        # Step 7: Create verifiers
        verifiers = {}
        for vid in vehicle_objects:
            verifiers[vid] = EmergencyVerifier(
                vehicle_id=vid,
                vehicle_registry=vr_client,
                config=VerificationConfig(freshness_window=300),
            )
        st.session_state.verifiers = verifiers

        # Step 8: Create emergency manager
        st.session_state.emergency_manager = EmergencyManager(
            emergency_registry=er_client,
        )

        # Populate vehicle display data
        for vid, v in vehicle_objects.items():
            state = v.get_state()
            st.session_state.vehicles[vid] = state.to_dict()

        st.session_state.initialized = True
        st.session_state.init_error = None
        return True

    except Exception as e:
        st.session_state.init_error = str(e)
        st.session_state.initialized = False
        return False


# ╔═══════════════════════════════════════════════════════════════════════╗
# ║  SIDEBAR                                                              ║
# ╚═══════════════════════════════════════════════════════════════════════╝

def render_sidebar():
    """Render the sidebar with system status and controls."""
    with st.sidebar:
        st.header("🔧 System Status")

        if st.session_state.initialized:
            st.success("🟢 Connected to Ganache")
            conn = st.session_state.connection
            if conn:
                st.info(f"🔗 Chain ID: {conn.chain_id}")
                st.info(f"📦 Accounts: {len(conn.get_accounts())}")

            st.markdown("---")
            st.subheader("📋 Registered Vehicles")
            for vid, wallet in st.session_state.wallets.items():
                addr = wallet.wallet_address[:10] + "..."
                st.code(f"{vid} → {addr}", language=None)
        else:
            if st.session_state.init_error:
                st.error(f"❌ {st.session_state.init_error}")
            else:
                st.warning("⏳ Not connected")

        st.markdown("---")
        st.subheader("⚡ Quick Actions")
        if st.button("🔄 Re-initialize", key="reinit"):
            st.session_state.initialized = False
            st.session_state.init_error = None
            initialize_system()
            st.rerun()

        if st.button("🗑️ Clear Logs"):
            st.session_state.propagation_log = []
            st.session_state.verification_log = []
            st.session_state.blockchain_txs = []
            st.rerun()

        st.markdown("---")
        st.caption("DecentraV2V v1.0")
        st.caption("Blockchain + Crypto + V2X")


# ╔═══════════════════════════════════════════════════════════════════════╗
# ║  TAB 1: OVERVIEW                                                      ║
# ╚═══════════════════════════════════════════════════════════════════════╝

def render_overview():
    """Render the overview tab with stats and architecture."""
    st.subheader("📊 System Overview")

    # Stats row
    n_vehicles = len(st.session_state.vehicles)
    n_wallets = len(st.session_state.wallets)
    n_emergencies = len(st.session_state.emergencies)
    n_verified = sum(
        1 for e in st.session_state.emergencies
        if e.get("verification_status") == "VERIFIED"
    )
    n_rejected = sum(
        1 for e in st.session_state.emergencies
        if e.get("verification_status") == "REJECTED"
    )

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("🚗 Vehicles", n_vehicles)
    c2.metric("🔑 Wallets", n_wallets)
    c3.metric("🚨 Emergencies", n_emergencies)
    c4.metric("✅ Verified", n_verified)
    c5.metric("❌ Rejected", n_rejected)

    st.divider()

    # Architecture diagram
    st.subheader("🏗️ System Architecture")
    st.markdown("""
    ```
    ┌─────────────────────────────────────────────────────────────┐
    │                      SMART CITY                             │
    │  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐   │
    │  │ CAR-001  │  │ CAR-002  │  │ CAR-003  │  │ CAR-004  │   │
    │  │ Wallet#0 │  │ Wallet#1 │  │ Wallet#2 │  │ Wallet#3 │   │
    │  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘   │
    │       │              │              │              │         │
    │       └──────────────┴──────┬───────┴──────────────┘        │
    │                             │                               │
    │                    Python EventBus                          │
    │                             │                               │
    │                    ┌────────┴────────┐                      │
    │                    │  SHA-256 Hash   │                      │
    │                    │  ECDSA Sign     │                      │
    │                    └────────┬────────┘                      │
    │                             │                               │
    │                    ┌────────┴────────┐                      │
    │                    │   web3.py       │                      │
    │                    └────────┬────────┘                      │
    │                             │                               │
    │                    ┌────────┴────────┐                      │
    │                    │ Solidity Smart  │                      │
    │                    │   Contracts     │                      │
    │                    └────────┬────────┘                      │
    │                             │                               │
    │                        Ganache                              │
    │                    (Local Blockchain)                       │
    └─────────────────────────────────────────────────────────────┘
    ```
    """)

    st.divider()

    # Performance metrics
    st.subheader("⏱️ Performance Metrics")
    pc1, pc2, pc3 = st.columns(3)
    with pc1:
        st.metric("Hash (SHA-256)", "< 1 ms")
        st.metric("Sign (ECDSA)", "< 5 ms")
    with pc2:
        st.metric("Verify Signature", "< 5 ms")
        st.metric("Full Verification", "< 10 ms")
    with pc3:
        st.metric("Blockchain Tx", "~100 ms")
        st.metric("Blockchain Confirm", "~150 ms")


# ╔═══════════════════════════════════════════════════════════════════════╗
# ║  TAB 2: VEHICLES                                                      ║
# ╚═══════════════════════════════════════════════════════════════════════╝

def render_vehicles():
    """Render vehicle states and wallet identities."""
    st.subheader("🚗 Vehicle Fleet")

    vehicles = st.session_state.vehicles
    if not vehicles:
        st.info("No vehicle data. Initialize the system first.")
        return

    # Vehicle state table
    rows = []
    for vid, state in vehicles.items():
        if isinstance(state, dict):
            pos = state.get("position", [0, 0])
            status = state.get("vehicle_status", "NORMAL")
            icon = {"EMERGENCY": "🚨", "BRAKING": "⚠️"}.get(status, "🚗")
            rows.append({
                "Vehicle": f"{icon} {vid}",
                "Wallet": state.get("wallet_address", "N/A")[:14] + "...",
                "Speed (km/h)": f"{state.get('speed', 0):.1f}",
                "Lat": f"{pos[0]:.4f}",
                "Lon": f"{pos[1]:.4f}",
                "Accel (m/s²)": f"{state.get('acceleration', 0):.1f}",
                "Direction": state.get("direction", "N/A"),
                "Status": status,
            })

    st.dataframe(rows, use_container_width=True, hide_index=True)

    st.divider()

    # Wallet identities
    st.subheader("🔑 Blockchain Wallet Identities")
    st.caption("Each vehicle has a unique Ethereum wallet on Ganache — no central authority issues these identities.")

    wallet_rows = []
    for vid, wallet in st.session_state.wallets.items():
        addr = wallet.wallet_address
        # Check if registered on blockchain
        vr = st.session_state.vehicle_registry_client
        registered = False
        if vr:
            try:
                registered = vr.is_registered(vid)
            except Exception:
                pass

        wallet_rows.append({
            "Vehicle ID": vid,
            "Wallet Address": addr,
            "Registered on Chain": "✅ Yes" if registered else "❌ No",
        })

    st.dataframe(wallet_rows, use_container_width=True, hide_index=True)


# ╔═══════════════════════════════════════════════════════════════════════╗
# ║  TAB 3: EMERGENCIES                                                   ║
# ╚═══════════════════════════════════════════════════════════════════════╝

def trigger_accident(vehicle_id: str, severity: str = "CRITICAL"):
    """Trigger an accident and create an emergency event."""
    if vehicle_id not in st.session_state.vehicle_objects:
        st.error(f"Vehicle {vehicle_id} not found")
        return

    vehicle = st.session_state.vehicle_objects[vehicle_id]
    em = st.session_state.emergency_manager
    er_client = st.session_state.emergency_registry_client
    conn = st.session_state.connection

    # Step 1: Force accident state
    vehicle.update_state(
        speed=65.0,
        acceleration=-12.0,
        brake_status=True,
        vehicle_status=VehicleStatus.EMERGENCY,
    )
    state = vehicle.get_state()
    st.session_state.vehicles[vehicle_id] = state.to_dict()

    # Step 2: Create emergency event
    event, message = em.create_emergency(vehicle=vehicle, severity=severity)

    # Step 3: Submit to blockchain
    tx_hash = None
    on_chain = None
    try:
        tx_hash = em.submit_to_blockchain(
            event=event,
            data_hash=message.data_hash,
            sender_private_key=vehicle.private_key,
        )
        on_chain = em.verify_on_chain(message.event_id)
    except Exception as e:
        st.warning(f"Blockchain submission: {e}")

    # Step 4: Record emergency
    emergency_record = {
        "event_id": event.event_id,
        "vehicle_id": event.vehicle_id,
        "severity": event.severity.name,
        "data_hash": message.data_hash,
        "signature": message.signature,
        "timestamp": event.timestamp,
        "location": event.location,
        "tx_hash": tx_hash,
        "verification_status": "PENDING",
        "propagation_status": "PENDING",
        "verification_steps": [],
    }
    st.session_state.emergencies.append(emergency_record)

    # Step 5: Record blockchain tx
    if tx_hash:
        st.session_state.blockchain_txs.append({
            "type": "EMERGENCY_SUBMIT",
            "vehicle": vehicle_id,
            "tx_hash": tx_hash,
            "event_id": event.event_id[:18] + "...",
            "timestamp": time.time(),
        })

    # Step 6: Verify by other vehicles
    verification_results = {}
    for vid, verifier in st.session_state.verifiers.items():
        if vid == vehicle_id:
            continue
        result = verifier.verify(message, on_chain)
        verification_results[vid] = {
            "verified": result.verified,
            "reason": result.reason,
            "steps": result.verification_steps,
        }
        # Update emergency record
        if result.verified:
            emergency_record["verification_status"] = "VERIFIED"
        elif emergency_record["verification_status"] != "VERIFIED":
            emergency_record["verification_status"] = result.reason

        # Record propagation
        st.session_state.propagation_log.append({
            "from": vehicle_id,
            "to": vid,
            "status": "VERIFIED" if result.verified else "REJECTED",
            "reason": result.reason,
            "steps": result.verification_steps,
            "timestamp": time.time(),
        })

    # Step 7: Record verification log
    st.session_state.verification_log.append({
        "event_id": event.event_id[:18] + "...",
        "source": vehicle_id,
        "results": verification_results,
        "timestamp": time.time(),
    })

    emergency_record["verification_results"] = verification_results
    return emergency_record


def render_emergencies():
    """Render emergency controls, events table, and verification details."""
    st.subheader("🚨 Emergency Event Manager")

    if not st.session_state.initialized:
        st.warning("Initialize the system first (sidebar).")
        return

    # ── Trigger Controls ────────────────────────────────────────────────
    st.markdown("### ⚡ Trigger Accident")
    vc1, vc2, vc3 = st.columns([2, 2, 1])
    with vc1:
        vehicle_ids = list(st.session_state.vehicle_objects.keys())
        selected_vehicle = st.selectbox("Select Vehicle", vehicle_ids, key="accident_vehicle")
    with vc2:
        severity = st.selectbox("Severity", ["CRITICAL", "MAJOR", "WARNING"], key="accident_severity")
    with vc3:
        st.write("")
        st.write("")
        if st.button("🚨 TRIGGER ACCIDENT", type="primary", key="trigger_btn"):
            with st.spinner("Creating emergency event..."):
                result = trigger_accident(selected_vehicle, severity)
            if result:
                st.success(f"Accident triggered for {selected_vehicle}!")
                st.rerun()

    st.divider()

    # ── Emergency Events Table ──────────────────────────────────────────
    st.markdown("### 📋 Emergency Events Log")
    emergencies = st.session_state.emergencies
    if not emergencies:
        st.info("No emergency events yet. Trigger an accident above.")
    else:
        for i, emerg in enumerate(reversed(emergencies)):
            status_icon = {
                "VERIFIED": "✅",
                "PENDING": "⏳",
            }.get(emerg.get("verification_status", "PENDING"), "❌")

            with st.expander(
                f"{status_icon} {emerg['vehicle_id']} — "
                f"{emerg['severity']} — "
                f"{emerg.get('verification_status', 'PENDING')}",
                expanded=(i == 0),
            ):
                ec1, ec2 = st.columns(2)
                with ec1:
                    st.markdown(f"**Event ID:** `{emerg['event_id'][:30]}...`")
                    st.markdown(f"**Vehicle:** {emerg['vehicle_id']}")
                    st.markdown(f"**Severity:** {emerg['severity']}")
                    st.markdown(f"**Location:** {emerg.get('location', 'N/A')}")
                with ec2:
                    st.markdown(f"**Data Hash:** `{emerg['data_hash'][:30]}...`")
                    st.markdown(f"**Signature:** `{emerg['signature'][:30]}...`")
                    if emerg.get("tx_hash"):
                        st.markdown(f"**TX Hash:** `{emerg['tx_hash'][:30]}...`")

                # Verification results per vehicle
                vresults = emerg.get("verification_results", {})
                if vresults:
                    st.markdown("**Verification by Receiving Vehicles:**")
                    for vid, vres in vresults.items():
                        icon = "✅" if vres["verified"] else "❌"
                        st.markdown(f"  {icon} **{vid}**: {vres['reason']}")
                        for step in vres.get("steps", []):
                            st.markdown(f"    - {step}")

    st.divider()

    # ── Propagation Log ─────────────────────────────────────────────────
    st.markdown("### 📡 Propagation History")
    propagation = st.session_state.propagation_log
    if not propagation:
        st.info("No propagation events yet.")
    else:
        for entry in reversed(propagation[-20:]):
            icon = "✅" if entry["status"] == "VERIFIED" else "❌"
            st.markdown(
                f"{icon} **{entry['from']}** → **{entry['to']}**: "
                f"{entry['status']} — {entry['reason']}"
            )


# ╔═══════════════════════════════════════════════════════════════════════╗
# ║  TAB 4: BLOCKCHAIN                                                    ║
# ╚═══════════════════════════════════════════════════════════════════════╝

def render_blockchain():
    """Render blockchain connection info and transaction history."""
    st.subheader("⛓️ Blockchain Status")

    if not st.session_state.initialized:
        st.warning("Initialize the system first.")
        return

    conn = st.session_state.connection
    vr_client = st.session_state.vehicle_registry_client
    er_client = st.session_state.emergency_registry_client

    # Connection info
    bc1, bc2, bc3 = st.columns(3)
    with bc1:
        st.metric("Chain ID", conn.chain_id if conn else "N/A")
    with bc2:
        n_accounts = len(conn.get_accounts()) if conn else 0
        st.metric("Ganache Accounts", n_accounts)
    with bc3:
        connected = conn.is_connected() if conn else False
        st.metric("Connection", "🟢 Live" if connected else "🔴 Disconnected")

    st.divider()

    # Smart Contracts
    st.markdown("### 📜 Smart Contracts")
    st.markdown("""
    | Contract | Purpose |
    |----------|---------|
    | **VehicleRegistry** | Stores vehicle ID ↔ wallet address mapping. Only admin can register. |
    | **EmergencyRegistry** | Stores emergency event proofs. Only registered vehicles can create. |
    """)

    # Contract interaction demo
    st.markdown("### 🔍 Query Vehicle Registry")
    if st.session_state.wallets:
        query_vid = st.selectbox(
            "Check vehicle registration",
            list(st.session_state.wallets.keys()),
            key="query_vid",
        )
        if st.button("Check Registration", key="check_reg"):
            if vr_client:
                is_reg = vr_client.is_registered(query_vid)
                if is_reg:
                    st.success(f"✅ {query_vid} IS registered on the blockchain")
                else:
                    st.error(f"❌ {query_vid} is NOT registered on the blockchain")

    st.divider()

    # Transaction history
    st.markdown("### 📜 Transaction History")
    txs = st.session_state.blockchain_txs
    if not txs:
        st.info("No blockchain transactions yet. Trigger an accident to generate transactions.")
    else:
        for tx in reversed(txs):
            st.markdown(
                f"📌 **{tx['type']}** — Vehicle: {tx['vehicle']} — "
                f"TX: `{tx['tx_hash'][:20]}...`"
            )


# ╔═══════════════════════════════════════════════════════════════════════╗
# ║  TAB 5: DEMO WALKTHROUGH                                              ║
# ╚═══════════════════════════════════════════════════════════════════════╝

DEMO_STEPS = [
    {
        "title": "1️⃣ Connect to Ganache",
        "description": (
            "The application connects to Ganache (local Ethereum blockchain) "
            "via RPC on localhost:8545. It confirms the chain ID (1337) and "
            "detects all available accounts."
        ),
    },
    {
        "title": "2️⃣ Load Vehicle Wallets",
        "description": (
            "Each vehicle (CAR-001 through CAR-005) is assigned a unique "
            "Ethereum wallet. Private keys are loaded from .env. These wallets "
            "serve as the decentralized identity — no central authority issues them."
        ),
    },
    {
        "title": "3️⃣ Deploy Smart Contracts",
        "description": (
            "Two Solidity contracts are compiled and deployed:\n"
            "- **VehicleRegistry.sol** — Stores vehicle ID ↔ wallet address\n"
            "- **EmergencyRegistry.sol** — Stores emergency event proofs\n"
            "Deployed by account #0 (CAR-001) as admin/owner."
        ),
    },
    {
        "title": "4️⃣ Register Vehicles on Blockchain",
        "description": (
            "CAR-001 (as admin) registers all 5 vehicles on the VehicleRegistry "
            "smart contract. Each registration is a blockchain transaction. After "
            "registration, any vehicle can independently verify authorization."
        ),
    },
    {
        "title": "5️⃣ Vehicle Information Exchange",
        "description": (
            "Vehicles continuously share state (speed, position, direction) via "
            "an in-memory EventBus. This simulates real V2X communication. "
            "Normal state is NOT stored on blockchain — only emergencies go on-chain."
        ),
    },
    {
        "title": "6️⃣ Accident Detection",
        "description": (
            "Deterministic rule-based detection (NO AI):\n"
            "```\nIF speed > 40 km/h AND deceleration < -8 m/s² THEN ACCIDENT\n```\n"
            "For the demo, we manually trigger an accident with extreme conditions."
        ),
    },
    {
        "title": "7️⃣ Emergency Event Creation",
        "description": (
            "An emergency event is created with:\n"
            "- Unique Event ID (SHA-256 of address + timestamp + nonce)\n"
            "- Severity level (CRITICAL)\n"
            "- GPS location\n"
            "- Random nonce — ensures uniqueness"
        ),
    },
    {
        "title": "8️⃣ Cryptographic Signing",
        "description": (
            "The emergency data is ABI-encoded into a canonical payload (224 bytes). "
            "A SHA-256 hash is computed. An ECDSA signature is created using "
            "CAR-001's private key — proving the message genuinely came from CAR-001."
        ),
    },
    {
        "title": "9️⃣ Submit to Blockchain",
        "description": (
            "The emergency event (event ID, data hash, severity) is submitted to "
            "the EmergencyRegistry smart contract on Ganache. This creates an "
            "immutable record. The on-chain hash is compared with the computed hash."
        ),
    },
    {
        "title": "🔟 Independent Verification",
        "description": (
            "Each receiving vehicle performs a **10-step verification**:\n"
            "1. ✓ Event ID present\n"
            "2. ✓ Not a duplicate\n"
            "3. ✓ TTL valid\n"
            "4. ✓ Timestamp fresh\n"
            "5. ✓ Sender address present\n"
            "6. ✓ Sender registered on blockchain\n"
            "7. ✓ Digital signature valid\n"
            "8. ✓ Data hash matches\n"
            "9. ✓ Blockchain hash matches\n"
            "10. ✓ Emergency is active\n"
            "No central authority tells vehicles to trust the message."
        ),
    },
    {
        "title": "1️⃣1️⃣ Tampered Message Rejection",
        "description": (
            "A tampered version of the emergency is created (location changed). "
            "When a vehicle verifies it, the signature doesn't match because the "
            "hash changed. **Result: REJECTED** — tampering is detected."
        ),
    },
    {
        "title": "1️⃣2️⃣ Fake Vehicle Rejection",
        "description": (
            "A completely different wallet (not registered on blockchain) tries "
            "to impersonate CAR-001. The signature is valid for the fake wallet, "
            "but doesn't match CAR-001's registered address. **Result: REJECTED**."
        ),
    },
    {
        "title": "1️⃣3️⃣ Replay Attack Rejection",
        "description": (
            "The same emergency message is submitted again. Since the Event ID "
            "already exists in the verifier's processed list, it's detected as "
            "a duplicate. **Result: REJECTED** — same emergency can't be replayed."
        ),
    },
    {
        "title": "1️⃣4️⃣ Summary",
        "description": (
            "✅ Decentralized vehicle identity (blockchain wallets)\n"
            "✅ Cryptographic authentication (ECDSA signatures)\n"
            "✅ Data integrity (SHA-256 hashing)\n"
            "✅ Immutable event recording (smart contracts)\n"
            "✅ Independent verification (no central authority)\n"
            "✅ Security against tampering, fake vehicles, and replay attacks"
        ),
    },
]


def render_demo_walkthrough():
    """Render the step-by-step demo walkthrough."""
    st.subheader("📖 Demo Walkthrough")
    st.caption("Step-by-step explanation of the complete DecentraV2V flow for your guide.")

    # Progress bar
    step = st.session_state.demo_step
    st.progress((step + 1) / len(DEMO_STEPS))
    st.markdown(f"**Step {step + 1} of {len(DEMO_STEPS)}**")

    # Navigation
    nc1, nc2, nc3 = st.columns([1, 2, 1])
    with nc1:
        if st.button("⬅️ Previous", disabled=(step == 0)):
            st.session_state.demo_step = max(0, step - 1)
            st.rerun()
    with nc3:
        if st.button("Next ➡️", disabled=(step == len(DEMO_STEPS) - 1)):
            st.session_state.demo_step = min(len(DEMO_STEPS) - 1, step + 1)
            st.rerun()

    st.divider()

    # Current step
    current = DEMO_STEPS[step]
    st.markdown(f"## {current['title']}")
    st.markdown(current["description"])

    # Side-by-side: step content + live state
    st.divider()
    lc1, lc2 = st.columns(2)
    with lc1:
        st.markdown("### 📌 What Happens")
        # Show relevant data for this step
        if step == 0:
            conn = st.session_state.connection
            if conn:
                st.success(f"Connected: {conn.rpc_url}")
                st.info(f"Chain ID: {conn.chain_id}")
            else:
                st.warning("Not connected")
        elif step == 1:
            for vid, wallet in st.session_state.wallets.items():
                st.markdown(f"`{vid}` → `{wallet.wallet_address[:16]}...`")
        elif step == 6:
            st.markdown("**Accident Detection Rules:**")
            st.code("IF speed > 40 km/h AND deceleration < -8 m/s² THEN ACCIDENT", language=None)
        elif step == 9:
            st.markdown("**10-Step Verification Checklist:**")
            steps_list = [
                "Event ID present", "Not a duplicate", "TTL valid",
                "Timestamp fresh", "Sender address present",
                "Sender registered on blockchain", "Digital signature valid",
                "Data hash matches", "Blockchain hash matches",
                "Emergency is active",
            ]
            for i, s in enumerate(steps_list, 1):
                st.markdown(f"{i}. ✓ {s}")

    with lc2:
        st.markdown("### 🔴 Live System State")
        if st.session_state.vehicles:
            for vid, state in list(st.session_state.vehicles.items())[:5]:
                if isinstance(state, dict):
                    spd = state.get("speed", 0)
                    sts = state.get("vehicle_status", "NORMAL")
                    icon = "🚨" if sts == "EMERGENCY" else "🚗"
                    st.markdown(f"{icon} **{vid}**: {spd:.0f} km/h — {sts}")
        else:
            st.info("No vehicle data yet")


# ╔═══════════════════════════════════════════════════════════════════════╗
# ║  MAIN                                                                 ║
# ╚═══════════════════════════════════════════════════════════════════════╝

def main():
    """Main dashboard entry point."""
    init_session_state()

    # Header
    st.title("🚗 DecentraV2V — Smart City Dashboard")
    st.caption(
        "Decentralized Blockchain-Based Information-Sharing "
        "Framework for Autonomous Vehicles"
    )

    # Sidebar
    render_sidebar()

    # Initialize system if not done
    if not st.session_state.initialized:
        st.info("👋 Welcome! Click **Re-initialize** in the sidebar to connect to Ganache.")
        st.markdown("""
        ### Getting Started

        1. Make sure **Ganache** is running (`ganache --port 8545`)
        2. Click **Re-initialize** in the sidebar
        3. Use the **Emergencies** tab to trigger accidents
        4. Watch vehicles independently verify the emergency
        5. Check blockchain transactions in the **Blockchain** tab
        6. Walk through the **Demo Walkthrough** tab for your guide
        """)

    # Tabs
    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "📊 Overview",
        "🚗 Vehicles",
        "🚨 Emergencies",
        "⛓️ Blockchain",
        "📖 Demo Walkthrough",
    ])

    with tab1:
        render_overview()
    with tab2:
        render_vehicles()
    with tab3:
        render_emergencies()
    with tab4:
        render_blockchain()
    with tab5:
        render_demo_walkthrough()


if __name__ == "__main__":
    main()
