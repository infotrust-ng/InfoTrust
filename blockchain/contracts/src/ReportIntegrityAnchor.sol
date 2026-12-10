// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {IReportIntegrityAnchor} from "./IReportIntegrityAnchor.sol";

/// @title ReportIntegrityAnchor
/// @notice Records Merkle roots of published report fingerprints.
///         Stores no report content, no personal data and makes no claim
///         about whether any report is true. Integrity layer only.
/// @dev Operational role & key management guidance:
///      - `DEFAULT_ADMIN_ROLE`: Assign to a multisig outside local/testnet environments.
///        Controls `grantRole` and `revokeRole` for `ANCHOR_ROLE` and admin rotation.
///      - `ANCHOR_ROLE`: Assign to an isolated, dedicated relayer/signer EOA used solely
///        to submit `anchorRoot` transactions (kept distinct from deployer and admin keys).
///      - Monitoring: Index and alert on `RootAnchored`, `RoleGranted`, and `RoleRevoked`
///        events to audit anchored batches and detect unexpected role changes.
contract ReportIntegrityAnchor is IReportIntegrityAnchor, AccessControl {
    bytes32 public constant ANCHOR_ROLE = keccak256("ANCHOR_ROLE");

    struct Anchor {
        bytes32 merkleRoot;
        uint64 leafCount;
        bytes32 schemaHash;
        address submitter;
    }

    mapping(bytes32 => Anchor) private _anchors;

    error ZeroAddress();
    error ZeroBatchId();
    error ZeroRoot();
    error ZeroLeafCount();
    error ZeroSchemaHash();
    error BatchAlreadyAnchored(bytes32 batchId);
    error BatchNotFound(bytes32 batchId);

    /// @param admin Holder of DEFAULT_ADMIN_ROLE (use a multisig outside testnet).
    /// @param anchorer Initial signer or relayer allowed to anchor roots.
    constructor(address admin, address anchorer) {
        if (admin == address(0) || anchorer == address(0)) revert ZeroAddress();
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(ANCHOR_ROLE, anchorer);
    }

    /// @inheritdoc IReportIntegrityAnchor
    function anchorRoot(bytes32 batchId, bytes32 merkleRoot, uint64 leafCount, bytes32 schemaHash)
        external
        onlyRole(ANCHOR_ROLE)
    {
        if (batchId == bytes32(0)) revert ZeroBatchId();
        if (merkleRoot == bytes32(0)) revert ZeroRoot();
        if (leafCount == 0) revert ZeroLeafCount();
        if (schemaHash == bytes32(0)) revert ZeroSchemaHash();
        if (_anchors[batchId].submitter != address(0)) revert BatchAlreadyAnchored(batchId);

        _anchors[batchId] = Anchor(merkleRoot, leafCount, schemaHash, msg.sender);
        emit RootAnchored(batchId, merkleRoot, leafCount, schemaHash, msg.sender);
    }

    /// @inheritdoc IReportIntegrityAnchor
    function getRoot(bytes32 batchId)
        external
        view
        returns (bytes32 merkleRoot, uint64 leafCount, bytes32 schemaHash, address submitter)
    {
        Anchor memory a = _anchors[batchId];
        if (a.submitter == address(0)) revert BatchNotFound(batchId);
        return (a.merkleRoot, a.leafCount, a.schemaHash, a.submitter);
    }

    /// @inheritdoc IReportIntegrityAnchor
    function isAnchored(bytes32 batchId) external view returns (bool) {
        return _anchors[batchId].submitter != address(0);
    }
}
