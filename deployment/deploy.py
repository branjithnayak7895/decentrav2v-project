"""Smart contract compilation and deployment for DecentraV2V.

Compiles Solidity contracts using py-solc-x and deploys to Ganache.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

logger = logging.getLogger(__name__)

# Paths
PROJECT_ROOT = Path(__file__).parent.parent
CONTRACTS_DIR = PROJECT_ROOT / "contracts"
BUILD_DIR = PROJECT_ROOT / "deployment"
ADDRESSES_FILE = BUILD_DIR / "contract_addresses.json"

# Solc version
SOLC_VERSION = "0.8.20"


def install_solc() -> None:
    """Install the required Solidity compiler version."""
    import solcx

    installed = solcx.get_installed_solc_versions()
    target = solcx.Version(SOLC_VERSION)

    if target not in installed:
        logger.info("Installing solc %s...", SOLC_VERSION)
        solcx.install_solc(SOLC_VERSION)
        logger.info("solc %s installed successfully", SOLC_VERSION)
    else:
        logger.info("solc %s already installed", SOLC_VERSION)

    solcx.set_solc_version(SOLC_VERSION)


def compile_contracts() -> Dict[str, Any]:
    """Compile all Solidity contracts.

    Returns:
        Dictionary mapping contract names to their ABI and bytecode.
    """
    import solcx

    solcx.set_solc_version(SOLC_VERSION)

    # Find all .sol files
    sol_files = list(CONTRACTS_DIR.glob("*.sol"))
    # Exclude OpenZeppelin imports from direct compilation
    source_files = [str(f) for f in sol_files if f.name not in ("hardhat.config.js",)]

    logger.info("Compiling contracts: %s", [Path(f).name for f in source_files])

    # Read all source files
    sources = {}
    for filepath in source_files:
        with open(filepath, "r") as f:
            sources[Path(filepath).name] = {"content": f.read()}

    # Compile using combined JSON output
    compiled = solcx.compile_standard(
        {
            "language": "Solidity",
            "sources": sources,
            "settings": {
                "outputSelection": {
                    "*": {
                        "*": ["abi", "evm.bytecode", "evm.deployedBytecode"],
                        "": ["ast"],
                    }
                },
                "optimizer": {
                    "enabled": True,
                    "runs": 200,
                },
                "remappings": [
                    f"@openzeppelin/={PROJECT_ROOT / 'node_modules' / '@openzeppelin'}/"
                ],
            },
        },
        allow_paths=[str(PROJECT_ROOT), str(CONTRACTS_DIR)],
    )

    # Extract contract artifacts
    contracts = {}
    for source_name, source_contracts in compiled["contracts"].items():
        for contract_name, contract_data in source_contracts.items():
            abi = contract_data["abi"]
            bytecode = contract_data["evm"]["bytecode"]["object"]
            deployed_bytecode = contract_data["evm"]["deployedBytecode"]["object"]

            contracts[contract_name] = {
                "abi": abi,
                "bytecode": bytecode,
                "deployedBytecode": deployed_bytecode,
                "source": source_name,
            }
            logger.info("Compiled contract: %s (from %s)", contract_name, source_name)

    return contracts


def connect_to_ganache() -> tuple:
    """Connect to Ganache and return Web3 instance and accounts.

    Returns:
        Tuple of (w3, accounts).
    """
    load_dotenv()

    rpc_url = os.getenv("GANACHE_RPC_URL", "http://127.0.0.1:8545")
    chain_id = int(os.getenv("CHAIN_ID", "1337"))

    w3 = Web3(Web3.HTTPProvider(rpc_url))
    w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)

    if not w3.is_connected():
        raise ConnectionError(f"Cannot connect to Ganache at {rpc_url}")

    accounts = w3.eth.accounts
    logger.info(
        "Connected to Ganache at %s (chain_id=%d, accounts=%d)",
        rpc_url,
        chain_id,
        len(accounts),
    )
    return w3, accounts


def deploy_contract(
    w3: Web,
    contract_name: str,
    contract_data: dict,
    deployer_account: str,
    constructor_args: Optional[list] = None,
) -> str:
    """Deploy a single contract to Ganache.

    Args:
        w3: Web3 instance.
        contract_name: Name of the contract.
        contract_data: Compiled contract data (abi + bytecode).
        deployer_account: Account address to deploy from.
        constructor_args: Optional constructor arguments.

    Returns:
        Deployed contract address.
    """
    contract = w3.eth.contract(
        abi=contract_data["abi"],
        bytecode=contract_data["bytecode"],
    )

    # Build constructor arguments
    args = constructor_args or []

    # Build and sign transaction
    tx = contract.constructor(*args).build_transaction({
        "from": deployer_account,
        "gas": 5000000,
        "gasPrice": w3.eth.gas_price,
        "nonce": w3.eth.get_transaction_count(deployer_account),
        "chainId": 1337,
    })

    # For Ganache, send transaction directly (accounts are managed)
    tx_hash = w3.eth.send_transaction(tx)
    tx_receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=30)

    if tx_receipt.status != 1:
        raise RuntimeError(f"Deployment of {contract_name} failed: tx={tx_hash.hex()}")

    logger.info(
        "Deployed %s at %s (gas used: %d)",
        contract_name,
        tx_receipt.contractAddress,
        tx_receipt.gasUsed,
    )
    return tx_receipt.contractAddress


def deploy_all(
    deployer_private_key: Optional[str] = None,
) -> Dict[str, str]:
    """Deploy all contracts to Ganache.

    Args:
        deployer_private_key: Optional private key for the deployer.
                             If not provided, uses first Ganache account.

    Returns:
        Dictionary mapping contract names to their deployed addresses.
    """
    load_dotenv()

    # Connect to Ganache
    w3, accounts = connect_to_ganache()

    # Use deployer private key or first account
    if deployer_private_key:
        deployer = w3.eth.account.from_key(deployer_private_key)
        deployer_address = deployer.address
    else:
        deployer_address = accounts[0]
        # For Ganache, we can sign with account directly
        # Store the key in env for signing
        os.environ["DEPLOYER_PRIVATE_KEY"] = "0x" + "0" * 64  # placeholder

    logger.info("Deployer account: %s", deployer_address)

    # Compile contracts
    contracts = compile_contracts()

    # Deploy VehicleRegistry first
    logger.info("Deploying VehicleRegistry...")
    vehicle_registry_addr = deploy_contract(
        w3,
        "VehicleRegistry",
        contracts["VehicleRegistry"],
        deployer_address,
        constructor_args=[],
    )

    # Deploy EmergencyRegistry with VehicleRegistry address
    logger.info("Deploying EmergencyRegistry...")
    emergency_registry_addr = deploy_contract(
        w3,
        "EmergencyRegistry",
        contracts["EmergencyRegistry"],
        deployer_address,
        constructor_args=[vehicle_registry_addr],
    )

    # Save addresses
    addresses = {
        "vehicle_registry": vehicle_registry_addr,
        "emergency_registry": emergency_registry_addr,
        "deployer": deployer_address,
        "chain_id": 1337,
        "rpc_url": os.getenv("GANACHE_RPC_URL", "http://127.0.0.1:8545"),
    }

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    with open(ADDRESSES_FILE, "w") as f:
        json.dump(addresses, f, indent=2)

    logger.info("Deployment complete! Addresses saved to %s", ADDRESSES_FILE)
    for name, addr in addresses.items():
        if name not in ("chain_id", "rpc_url"):
            logger.info("  %s: %s", name, addr)

    return addresses


def load_contract_abi(contract_name: str) -> dict:
    """Load a compiled contract's ABI.

    Args:
        contract_name: Name of the contract.

    Returns:
        Contract ABI dictionary.
    """
    contracts = compile_contracts()
    if contract_name not in contracts:
        raise ValueError(f"Contract '{contract_name}' not found in compiled output")
    return contracts[contract_name]["abi"]


def load_deployment_addresses() -> Dict[str, str]:
    """Load deployed contract addresses from disk.

    Returns:
        Dictionary of contract name → address.
    """
    if not ADDRESSES_FILE.exists():
        raise FileNotFoundError(
            f"No deployment addresses found at {ADDRESSES_FILE}. "
            "Run deployment first."
        )
    with open(ADDRESSES_FILE, "r") as f:
        return json.load(f)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("=== DecentraV2V Contract Deployment ===")
    deploy_all()
