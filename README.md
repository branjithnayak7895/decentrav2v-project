# DecentraV2V

## Decentralized Blockchain-Based Information-Sharing Framework for Autonomous Vehicles

---

## Abstract

DecentraV2V is a prototype framework demonstrating how autonomous vehicles in a smart-city environment can exchange trusted information without relying on a centralized authority. Every vehicle possesses a unique blockchain-based identity through an Ethereum-compatible wallet. When a critical event such as an accident occurs, the originating vehicle generates a unique emergency event, computes a SHA-256 hash, signs the event using its private key, and records the event proof through a Solidity smart contract on Ganache. Receiving vehicles independently verify the originating vehicle's identity, digital signature, event integrity, and blockchain record before accepting and propagating the emergency information.

## Problem Statement

In current autonomous vehicle ecosystems, information sharing often depends on centralized servers or authorities. This creates single points of failure, trust bottlenecks, and vulnerabilities. A decentralized approach using blockchain technology can provide:

- **Tamper-proof** emergency event records
- **Independent verification** without central authority
- **Cryptographic authentication** of vehicle identities
- **Auditability** of all critical events

## Motivation

Autonomous vehicles need to share critical safety information (accidents, road hazards, emergency braking) with nearby vehicles. Currently:

- Centralized systems can fail or be compromised
- Vehicle identity spoofing is possible without cryptographic verification
- Emergency event integrity cannot be independently verified
- No decentralized audit trail exists for critical events

## Objectives

1. Assign unique blockchain-based identities to autonomous vehicles
2. Implement deterministic accident detection without AI
3. Create cryptographically signed emergency events
4. Record emergency proofs on a blockchain (Ganache)
5. Enable independent verification of emergency messages
6. Propagate verified emergencies with TTL-limited forwarding
7. Prevent replay attacks, tampering, and fake vehicle injection

## Existing System

Traditional V2X (Vehicle-to-Everything) communication relies on:
- Centralized certificate authorities
- Trusted third-party servers
- Single points of failure
- Centralized event logging

## Proposed System

DecentraV2V proposes a decentralized approach where:
- Each vehicle has an independent Ethereum wallet identity
- Emergency events are cryptographically signed and hashed
- Blockchain records provide immutable proof of event submission
- Receiving vehicles independently verify all claims
- No central authority is required for trust decisions

## Architecture

```
                         SMART CITY
                              │
          ┌───────────────────┼───────────────────┐
          │                   │                   │
       Vehicle A           Vehicle B           Vehicle C
          │                   │                   │
       Wallet A            Wallet B            Wallet C
       (Ganache#0)        (Ganache#1)        (Ganache#2)
          │                   │                   │
          └──────── VEHICLE INFORMATION ──────────┘
                              │
                    Python In-Memory EventBus
                              │
                       Critical Event
                              │
                              ↓
                    Python Cryptographic Layer
                    ┌─────────┴─────────┐
                    │                   │
                  SHA-256            ECDSA
                  Hashing            Signature
                    │                   │
                    └─────────┬─────────┘
                              ↓
                       Python web3.py
                              │
                              ↓
                  Solidity Smart Contracts
               (VehicleRegistry + EmergencyRegistry)
                              │
                              ↓
                           Ganache
                              │
                              ↓
                    Decentralized Ledger
                              │
                              ↓
                  Independent Verification
                              │
                              ↓
                    Emergency Propagation
                              │
                     Python Dashboard
                        (Streamlit)
```

## Technology Stack

| Layer | Technology |
|-------|-----------|
| Application | Python 3.11+ |
| Blockchain Interaction | web3.py |
| Ethereum Accounts/Signing | eth-account |
| Ethereum Encoding/Hash | eth-abi, eth-hash |
| Smart Contracts | Solidity 0.8.x |
| Blockchain | Ganache |
| Contract Deployment | py-solc-x |
| Testing | pytest |
| Dashboard | Streamlit |

## System Workflow

### 1. Vehicle Identity Model

Each vehicle is assigned a unique Ganache development account:

```
CAR-001 ←→ Ganache Account #0
CAR-002 ←→ Ganache Account #1
CAR-003 ←→ Ganache Account #2
CAR-004 ←→ Ganache Account #3
CAR-005 ←→ Ganache Account #4
```

### 2. Smart Contracts

#### VehicleRegistry.sol
- Maintains vehicle ID ↔ wallet address mapping
- Only authorized admin can register vehicles
- Emits `VehicleRegistered` events

#### EmergencyRegistry.sol
- Stores emergency event proofs
- Only registered vehicles can create emergencies
- Stores: eventId, vehicle, dataHash, timestamp, severity, active

### 3. Cryptographic Design

#### Hashing (SHA-256)
```
Emergency Payload → ABI Encoding → SHA-256 → Data Hash
```
- Uses SHA-256 for payload integrity verification
- Hashing is one-way and used for integrity verification

#### Digital Signatures (ECDSA)
```
Data Hash → Vehicle Private Key → ECDSA Signature
```
- Uses Ethereum's personal_sign (EIP-191)
- Private key never leaves the vehicle

### 4. Emergency Flow

```
Vehicle Accident
      ↓
Generate Event ID (SHA-256 of address + timestamp + nonce)
      ↓
Create Emergency Payload
      ↓
ABI-Encode Payload
      ↓
SHA-256 Hash
      ↓
ECDSA Sign with Vehicle Private Key
      ↓
Submit to Solidity Smart Contract
      ↓
Broadcast via EventBus
      ↓
Receiving Vehicles Independently Verify
      ↓
Accept or Reject
      ↓
Propagate if Verified (TTL-limited)
```

### 5. Accident Detection

Deterministic rule-based detection (NO AI):

```
IF speed > minimum_speed (40 km/h)
AND acceleration < critical_deceleration (-8 m/s²)
AND impact > minimum_impact (5g)
THEN ACCIDENT DETECTED
```

### 6. Verification Process

When Vehicle B receives an emergency from Vehicle A:

1. Check event ID validity
2. Check duplicate status
3. Check TTL
4. Check timestamp freshness
5. Check sender address
6. Check sender is registered on blockchain
7. Verify digital signature
8. Recalculate payload hash
9. Compare hashes
10. Query blockchain
11. Compare blockchain hash
12. ACCEPT or REJECT

## Security Model

### What Blockchain Proves
- ✅ Which registered wallet submitted the event
- ✅ The event hash recorded on-chain
- ✅ Whether received data matches the recorded hash
- ✅ Whether the event was altered
- ✅ Whether the vehicle is registered
- ✅ Auditability

### What Blockchain Does NOT Prove
- ❌ That the physical accident definitely happened
- ❌ That vehicle sensors are truthful
- ❌ That GPS is truthful
- ❌ That a vehicle is not compromised
- ❌ That the vehicle's physical system is safe

## Threat Model

| Attack | Mitigation |
|--------|-----------|
| Message Tampering | SHA-256 hash changes → verification fails |
| Fake Vehicle | Signature doesn't match registered wallet |
| Replay Attack | Duplicate event ID detection |
| Expired Event | Timestamp freshness window check |
| TTL Bypass | Hop count tracking and TTL enforcement |
| Unauthorized Emergency | On-chain registration check |

## Installation

### Prerequisites
- Python 3.11+
- Ganache (for blockchain)
- Node.js (for OpenZeppelin contracts)

### Setup

```bash
# Clone the repository
git clone <repository-url>
cd decentrav2v

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Copy environment variables
cp .env.example .env
# Edit .env with your configuration
```

## Configuration

Edit `.env` file:

```env
GANACHE_RPC_URL=http://127.0.0.1:8545
CHAIN_ID=1337
VEHICLE_COUNT=5
SIMULATION_TICK_INTERVAL=1.0
EMERGENCY_TTL=3
FRESHNESS_WINDOW_SECONDS=300
```

## Running Ganache

1. Install Ganache: `npm install -g ganache`
2. Start Ganache: `ganache`
3. Note the RPC URL (default: http://127.0.0.1:8545)

## Deploying Contracts

```bash
# Install OpenZeppelin contracts
npm install @openzeppelin/contracts

# Deploy contracts (handled automatically by the application)
python scripts/register_vehicles.py
```

## Registering Vehicles

```bash
python scripts/register_vehicles.py
```

## Running Simulation

```python
from app.main import DecentraV2VApp

app = DecentraV2VApp()
app.setup()

# Run simulation
app.run_simulation(ticks=10)

# Trigger accident
app.trigger_accident("CAR-001", severity="CRITICAL")
```

## Running Dashboard

```bash
streamlit run dashboard/app.py
```

## Running Demo

```bash
python scripts/demo.py
```

## Testing

```bash
# Run all tests
pytest tests/ -v

# Run specific test file
pytest tests/test_crypto.py -v

# Run with coverage
pytest tests/ --cov=app --cov-report=html
```

## Project Structure

```
decentrav2v/
│
├── contracts/
│   ├── VehicleRegistry.sol
│   └── EmergencyRegistry.sol
│
├── deployment/
│   ├── deploy.py
│   └── contract_addresses.json
│
├── app/
│   ├── __init__.py
│   ├── main.py
│   │
│   ├── blockchain/
│   │   ├── __init__.py
│   │   ├── connection.py
│   │   ├── wallets.py
│   │   ├── vehicle_registry.py
│   │   └── emergency_registry.py
│   │
│   ├── vehicles/
│   │   ├── __init__.py
│   │   ├── vehicle.py
│   │   ├── simulator.py
│   │   └── accident_detector.py
│   │
│   ├── crypto/
│   │   ├── __init__.py
│   │   ├── hashing.py
│   │   ├── signing.py
│   │   └── verification.py
│   │
│   ├── communication/
│   │   ├── __init__.py
│   │   └── event_bus.py
│   │
│   ├── emergency/
│   │   ├── __init__.py
│   │   ├── event.py
│   │   ├── verifier.py
│   │   └── propagation.py
│   │
│   └── models/
│       ├── __init__.py
│       ├── vehicle.py
│       └── emergency.py
│
├── dashboard/
│   └── app.py
│
├── scripts/
│   ├── register_vehicles.py
│   └── demo.py
│
├── tests/
│   ├── test_vehicle_registry.py
│   ├── test_emergency_registry.py
│   ├── test_vehicle.py
│   ├── test_crypto.py
│   ├── test_accident_detection.py
│   ├── test_propagation.py
│   └── test_security.py
│
├── .env.example
├── .gitignore
├── requirements.txt
├── README.md
└── pyproject.toml
```

## Performance Measurements

All measurements are from local Ganache — not real-world benchmarks:

| Operation | Time |
|-----------|------|
| Hash generation | <1ms |
| Signature generation | <5ms |
| Signature verification | <5ms |
| Blockchain transaction latency | ~100ms |
| Blockchain confirmation | ~150ms |
| Full emergency verification | <10ms |

## Future Work

1. **Real V2X Communication**: Implement actual TCP/UDP/WebSocket protocols
2. **Hardware Integration**: Connect to real vehicle sensors and GPS
3. **PKI Integration**: Implement proper certificate authority
4. **Multi-chain Support**: Extend to other blockchains (Hyperledger, Polygon)
5. **AI-based Detection**: Add machine learning for accident detection (optional)
6. **Mobile Dashboard**: Create React Native/Flutter dashboard
7. **Performance Optimization**: Optimize gas usage and transaction throughput

## Academic Limitations

This project is a **prototype simulation** and does NOT implement:

- Real autonomous-vehicle hardware
- Real V2X radio communication
- Safety-certified accident detection
- Production-grade blockchain infrastructure

The vehicle communication layer is simulated in Python because TCP/UDP/WebSocket/MQTT are intentionally outside the project scope. The blockchain demonstrates decentralized identity, authentication, integrity, and auditability.

## License

MIT License

## Acknowledgments

- Ethereum Foundation for web3.py
- Ganache for local blockchain development
- OpenZeppelin for smart contract security patterns
- Streamlit for rapid dashboard prototyping

---

**Project Positioning:**

> A decentralized trust framework for autonomous vehicle information sharing in smart cities, where every vehicle possesses an independently verifiable blockchain identity and critical vehicle information is cryptographically authenticated, recorded, independently verified, and propagated without relying on a centralized authority.
