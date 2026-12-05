// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/access/Ownable.sol";

/**
 * @title VehicleRegistry
 * @notice Maintains the trusted mapping between vehicle IDs and wallet addresses.
 * @dev Only the contract owner (deployer/admin) can register vehicles.
 *      Each vehicle has a unique ID mapped to its Ethereum wallet address.
 */
contract VehicleRegistry is Ownable {
    /// @notice Mapping from vehicle ID (bytes32) to wallet address
    mapping(bytes32 => address) public vehicleIdToAddress;

    /// @notice Mapping from wallet address to vehicle ID
    mapping(address => bytes32) public addressToVehicleId;

    /// @notice Array of all registered vehicle IDs
    bytes32[] public registeredVehicleIds;

    /// @notice Total number of registered vehicles
    uint256 public totalRegistered;

    /// @notice Emitted when a new vehicle is registered
    event VehicleRegistered(
        bytes32 indexed vehicleId,
        address indexed walletAddress,
        uint256 timestamp
    );

    constructor() Ownable(msg.sender) {}

    /**
     * @notice Register a new vehicle with its wallet address.
     * @param _vehicleId Unique vehicle identifier as bytes32.
     * @param _walletAddress The vehicle's Ethereum wallet address.
     */
    function registerVehicle(bytes32 _vehicleId, address _walletAddress) external onlyOwner {
        require(_vehicleId != bytes32(0), "Vehicle ID cannot be empty");
        require(_walletAddress != address(0), "Wallet address cannot be zero");
        require(
            vehicleIdToAddress[_vehicleId] == address(0),
            "Vehicle ID already registered"
        );
        require(
            addressToVehicleId[_walletAddress] == bytes32(0),
            "Wallet address already registered"
        );

        vehicleIdToAddress[_vehicleId] = _walletAddress;
        addressToVehicleId[_walletAddress] = _vehicleId;
        registeredVehicleIds.push(_vehicleId);
        totalRegistered++;

        emit VehicleRegistered(_vehicleId, _walletAddress, block.timestamp);
    }

    /**
     * @notice Check if a vehicle ID is registered.
     * @param _vehicleId The vehicle ID to check.
     * @return True if registered.
     */
    function isRegisteredVehicle(bytes32 _vehicleId) external view returns (bool) {
        return vehicleIdToAddress[_vehicleId] != address(0);
    }

    /**
     * @notice Check if a wallet address is registered.
     * @param _address The wallet address to check.
     * @return True if registered.
     */
    function isRegisteredAddress(address _address) external view returns (bool) {
        return addressToVehicleId[_address] != bytes32(0);
    }

    /**
     * @notice Get the wallet address for a vehicle ID.
     * @param _vehicleId The vehicle ID.
     * @return The wallet address (zero if not registered).
     */
    function getVehicleAddress(bytes32 _vehicleId) external view returns (address) {
        return vehicleIdToAddress[_vehicleId];
    }

    /**
     * @notice Get the vehicle ID for a wallet address.
     * @param _address The wallet address.
     * @return The vehicle ID (zero bytes if not registered).
     */
    function getVehicleId(address _address) external view returns (bytes32) {
        return addressToVehicleId[_address];
    }

    /**
     * @notice Get the total number of registered vehicles.
     * @return The count.
     */
    function getRegisteredCount() external view returns (uint256) {
        return totalRegistered;
    }
}
