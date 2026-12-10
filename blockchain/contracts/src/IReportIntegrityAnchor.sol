// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

/// @title IReportIntegrityAnchor
/// @notice Interface for recording and querying Merkle roots of published report fingerprints.
///         Stores no report content, no personal data, and makes no claim
///         about whether any report is factually true. Integrity layer only.
interface IReportIntegrityAnchor {
    /// @notice Emitted when a batch Merkle root is anchored on-chain.
    /// @param batchId Unique deterministic identifier for the batch.
    /// @param merkleRoot Merkle root covering the batch's report hashes.
    /// @param leafCount Number of report hashes included in the batch.
    /// @param schemaHash Hash identifying the manifest/schema version.
    /// @param submitter Authorised relayer address that submitted the anchor.
    event RootAnchored(
        bytes32 indexed batchId,
        bytes32 indexed merkleRoot,
        uint64 leafCount,
        bytes32 schemaHash,
        address indexed submitter
    );

    /// @notice Anchor a new batch Merkle root.
    /// @dev Restricted to accounts holding `ANCHOR_ROLE`. Reverts if any argument is zero
    ///      or if `batchId` has already been anchored.
    /// @param batchId Unique deterministic identifier for the batch.
    /// @param merkleRoot Non-zero Merkle root for the batch.
    /// @param leafCount Number of leaves in the batch (must be > 0).
    /// @param schemaHash Non-zero schema identifier hash.
    function anchorRoot(bytes32 batchId, bytes32 merkleRoot, uint64 leafCount, bytes32 schemaHash) external;

    /// @notice Return the stored anchor record for `batchId`.
    /// @dev Reverts with `BatchNotFound` if `batchId` has not been anchored.
    /// @param batchId Batch identifier to query.
    /// @return merkleRoot Stored Merkle root for the batch.
    /// @return leafCount Number of leaves in the batch.
    /// @return schemaHash Schema identifier hash recorded with the batch.
    /// @return submitter Address that submitted the anchor transaction.
    function getRoot(bytes32 batchId)
        external
        view
        returns (bytes32 merkleRoot, uint64 leafCount, bytes32 schemaHash, address submitter);

    /// @notice Return whether `batchId` has been anchored.
    /// @param batchId Batch identifier to query.
    /// @return True if `batchId` has an anchored root, false otherwise.
    function isAnchored(bytes32 batchId) external view returns (bool);
}
