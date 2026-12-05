// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/access/Ownable.sol";

/**
 * @title IVehicleRegistry
 * @notice Interface for the VehicleRegistry contract.
 */
interface IVehicleRegistry {
    function isRegisteredAddress(address _address) external view returns (bool);
}

/**
 * @title EmergencyRegistry
 * @notice Stores critical emergency event proofs on the blockchain.
 * @dev Only registered vehicles (via VehicleRegistry) can create emergencies.
 *      Stores minimal data: eventId, vehicle, dataHash, timestamp, severity, active.
 */
contract EmergencyRegistry is Ownable {
    /// @notice Reference to the VehicleRegistry
    IVehicleRegistry public vehicleRegistry;

    /// @notice Emergency severity levels
    enum Severity {
        NONE,
        WARNING,
        MAJOR,
        CRITICAL
    }

    /// @notice On-chain emergency record
    struct Emergency {
        bytes32 eventId;
        address vehicle;
        bytes32 dataHash;
        uint256 timestamp;
        Severity severity;
        bool active;
    }

    /// @notice Mapping from event ID to emergency record
    mapping(bytes32 => Emergency) public emergencies;

    /// @notice Mapping from event ID to verification status
    mapping(bytes32 => bool) public verified;

    /// @notice Mapping from event ID to resolved status
    mapping(bytes32 => bool) public resolved;

    /// @notice Array of all event IDs
    bytes32[] public eventIds;

    /// @notice Total number of emergencies
    uint256 public totalEmergencies;

    // Events
    event EmergencyCreated(
        bytes32 indexed eventId,
        address indexed vehicle,
        bytes32 dataHash,
        uint256 timestamp,
        Severity severity
    );

    event EmergencyVerified(
        bytes32 indexed eventId,
        address indexed verifier,
        uint256 timestamp
    );

    event EmergencyResolved(
        bytes32 indexed eventId,
        address indexed resolver,
        uint256 timestamp
    );

    constructor(address _vehicleRegistry) Ownable(msg.sender) {
        require(_vehicleRegistry != address(0), "Invalid VehicleRegistry address");
        vehicleRegistry = IVehicleRegistry(_vehicleRegistry);
    }

    /**
     * @notice Create a new emergency event on-chain.
     * @param _eventId Unique event identifier (SHA-256 derived).
     * @param _dataHash SHA-256 hash of the canonical emergency payload.
     * @param _severity Emergency severity level.
     * @dev Only registered vehicles can call this function.
     */
    function createEmergency(
        bytes32 _eventId,
        bytes32 _dataHash,
        Severity _severity
    ) external {
        // Only registered vehicles can create emergencies
        require(
            vehicleRegistry.isRegisteredAddress(msg.sender),
            "Sender not a registered vehicle"
        );

        // Event ID must not already exist
        require(emergencies[_eventId].eventId == bytes32(0), "Event ID already exists");

        // Store the emergency
        emergencies[_eventId] = Emergency({
            eventId: _eventId,
            vehicle: msg.sender,
            dataHash: _dataHash,
            timestamp: block.timestamp,
            severity: _severity,
            active: true
        });

        eventIds.push(_eventId);
        totalEmergencies++;
        verified[_eventId] = false;
        resolved[_eventId] = false;

        emit EmergencyCreated(_eventId, msg.sender, _dataHash, block.timestamp, _severity);
    }

    /**
     * @notice Get an emergency record by event ID.
     * @param _eventId The event identifier.
     * @return vehicle The emergency vehicle address.
     * @return dataHash The SHA-256 hash of the payload.
     * @return timestamp The block timestamp.
     * @return severity The emergency severity.
     * @return isActive Whether the emergency is active.
     */
    function getEmergency(bytes32 _eventId)
        external
        view
        returns (
            address vehicle,
            bytes32 dataHash,
            uint256 timestamp,
            Severity severity,
            bool isActive
        )
    {
        Emergency storage e = emergencies[_eventId];
        require(e.eventId != bytes32(0), "Emergency not found");
        return (e.vehicle, e.dataHash, e.timestamp, e.severity, e.active);
    }

    /**
     * @notice Verify an emergency event.
     * @param _eventId The event identifier to verify.
     */
    function verifyEmergency(bytes32 _eventId) external {
        require(emergencies[_eventId].eventId != bytes32(0), "Emergency not found");
        require(!verified[_eventId], "Already verified");

        verified[_eventId] = true;
        emit EmergencyVerified(_eventId, msg.sender, block.timestamp);
    }

    /**
     * @notice Resolve (close) an emergency event.
     * @param _eventId The event identifier to resolve.
     */
    function resolveEmergency(bytes32 _eventId) external onlyOwner {
        require(emergencies[_eventId].eventId != bytes32(0), "Emergency not found");
        require(!resolved[_eventId], "Already resolved");

        emergencies[_eventId].active = false;
        resolved[_eventId] = true;

        emit EmergencyResolved(_eventId, msg.sender, block.timestamp);
    }

    /**
     * @notice Check if an emergency is verified.
     * @param _eventId The event identifier.
     * @return True if verified.
     */
    function isVerified(bytes32 _eventId) external view returns (bool) {
        return verified[_eventId];
    }

    /**
     * @notice Check if an emergency is resolved.
     * @param _eventId The event identifier.
     * @return True if resolved.
     */
    function isResolved(bytes32 _eventId) external view returns (bool) {
        return resolved[_eventId];
    }

    /**
     * @notice Get the total number of emergencies.
     * @return The count.
     */
    function getTotalEmergencies() external view returns (uint256) {
        return totalEmergencies;
    }
}
