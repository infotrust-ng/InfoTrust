# BLOCKCHAIN.md

# Blockchain Engineering Specification

**Project:** Electoral Information, Verification and Early-Warning Platform  
**Workstream:** Blockchain Engineering  
**Owner:** Blockchain Engineer  
**Status:** Implementation Specification  
**Version:** 1.0  
**Date:** 12 November 2026

---

> **Note:** Sections 1–2 and most of section 3 were not included in the supplied source text. Only the boundary rule from section 3 survived and is reproduced below.

## 3. Ownership and team boundaries

### Boundary rule

The blockchain engineer builds the cryptographic and smart-contract components and defines their integration interface.

The backend engineer integrates those components into the application infrastructure, manages records and jobs, and exposes the necessary API endpoints.

The blockchain engineer must not independently build a separate application backend, authentication system, crawler or notification system.

---

## 4. Technical architecture

The recommended MVP architecture uses off-chain storage and on-chain integrity anchoring.

```text
             APPROVED REPORT VERSION
                       |
                       v
              CANONICALISATION
                       |
                       v
                SHA-256 HASH
                       |
                       v
             APPEND-ONLY AUDIT EVENT
                       |
                       v
                MERKLE LEAF
                       |
                       v
               MERKLE TREE
                       |
                       v
                MERKLE ROOT
                       |
                       v
             EVM TESTNET CONTRACT
                       |
                       v
              TRANSACTION RECEIPT
                       |
                       v
             CONFIRMATION CHECK
                       |
                       v
              ANCHOR PROOF PACKAGE
                       |
                       v
           BACKEND API / FRONTEND
                       |
                       v
             INDEPENDENT VERIFICATION
```

### Design requirements

- Full report content stays off-chain.
- Supporting documents and media stay off-chain.
- Private user information stays off-chain.
- Only hashes, Merkle roots and minimal anchor metadata are placed on-chain.
- Blockchain anchoring happens after the appropriate review and publication workflow.
- Corrections create new versions and new integrity records.
- Proof verification must be possible independently of the original AI model.

## 5. Technology stack

| Technology | Purpose |
|---|---|
| Solidity | EVM smart contract development |
| Ethereum-compatible testnet | Initial integrity anchoring |
| SHA-256 | Report and audit-record fingerprints |
| Merkle trees | Efficient batching and inclusion proofs |
| Python | Hashing, batching and proof-service integration where appropriate |
| Web3.py or an equivalent maintained EVM client | EVM transaction interaction |
| Foundry | Smart contract development and testing |
| OpenZeppelin Contracts | Established access-control and contract components where appropriate |
| PostgreSQL | Persisting integrity records and transaction states |
| FastAPI | Application APIs, owned by backend engineer |
| Git | Version control and review |

### Technology constraints

1. The initial blockchain deployment must use a testnet.
2. Do not deploy to mainnet without an explicit project decision.
3. Do not introduce a token or cryptocurrency.
4. Do not build a speculative decentralised voting system.
5. Do not store full reports on-chain.
6. Do not store raw uploaded media on-chain.
7. Do not store personal information on-chain.
8. Use established cryptographic libraries.
9. Avoid custom cryptographic algorithms.
10. Keep the contract as small and auditable as practical.

The team must select the specific EVM testnet after checking developer access, RPC reliability, explorer support, transaction costs and availability. Do not assume a network before this decision is made.

## 6. Record integrity model

The integrity system must identify exactly which version of a report was committed.

Each report version should have a canonical representation called a report manifest.

A manifest contains the public information whose integrity the system wants to prove.

Illustrative manifest:

```json
{
  "schema_version": "1.0",
  "report_id": "report_001",
  "report_version": 1,
  "status": "PUBLISHED",
  "classification": "SUPPORTED",
  "claim": "Example electoral information claim",
  "summary": "Example human-reviewed explanation",
  "evidence_references": [
    {
      "evidence_id": "evidence_001",
      "source_type": "official",
      "source_url": "https://example.org/official-document",
      "content_hash": "example-content-hash"
    }
  ],
  "review": {
    "decision": "APPROVED",
    "reviewed_at": "2026-11-12T10:00:00Z"
  },
  "published_at": "2026-11-12T10:15:00Z"
}
```

This is an illustrative structure, not a final application schema.

The backend engineer and blockchain engineer must agree on the exact manifest fields before implementation.

### Manifest rules

- Include a schema version.
- Include a stable report identifier.
- Include the report version.
- Include only the information intended to be integrity-protected.
- Use stable evidence identifiers.
- Include relevant public evidence references where appropriate.
- Use consistent UTC timestamps.
- Exclude private user information.
- Exclude secrets and credentials.
- Exclude private uploaded media.
- Exclude internal-only reviewer information.
- Do not include information that should not become publicly inferable.

The manifest must represent the exact public report version that the application presents to users.

## 7. Canonicalisation

Hashing arbitrary JSON strings is unsafe because semantically identical JSON objects may have different byte representations.

For example:

```json
{"claim":"Example","version":1}
```

and:

```json
{
  "version": 1,
  "claim": "Example"
}
```

may represent the same logical object but have different byte sequences.

Before hashing, the blockchain layer must convert the manifest into a deterministic byte representation.

### Recommended approach

Use the JSON Canonicalization Scheme (JCS), RFC 8785, through a properly tested implementation.

The canonicalisation process must define:

1. Exact fields included in the manifest.
2. JSON canonicalisation procedure.
3. Character encoding.
4. Date and timestamp representation.
5. Numeric representation.
6. Handling of null and omitted fields.
7. Schema version.
8. Hashing algorithm.
9. Hash domain separator.

Do not rely on a generic JSON serializer with unspecified key ordering.

### Hash computation

The report fingerprint should be computed from the canonical manifest bytes.

Conceptually:

```text
canonical_bytes = JCS(report_manifest)

report_hash = SHA256(
    "ELECTION_REPORT:v1" ||
    0x00 ||
    canonical_bytes
)
```

The domain separator prevents accidental reuse of the same bytes in a different hashing context.

The final byte-level format must be documented and implemented identically in every component.

### Hash requirements

- Use SHA-256 for the initial MVP.
- Encode the result as a 32-byte value internally.
- Use a consistent hexadecimal representation in APIs.
- Do not hash a formatted display string.
- Do not truncate hashes.
- Do not substitute a transaction hash for a report hash.
- Keep the algorithm and schema version in the proof metadata.

### Reproducibility requirement

Given the same manifest and canonicalisation specification, two independent implementations must produce the same report hash.

This must be covered by test vectors.

## 8. Privacy and data minimisation

Blockchain data is publicly inspectable and difficult or impossible to remove.

Therefore, the following must never be placed directly on-chain:

- Names of private users.
- Phone numbers.
- Email addresses.
- Private messages.
- Uploaded images.
- Audio recordings.
- Video files.
- Full PDF documents.
- Authentication credentials.
- API keys.
- Private reviewer details.
- Confidential evidence.

### Hash privacy warning

A hash is not automatically private.

If the underlying data has a small number of predictable possibilities, an observer may guess candidate values and compare their hashes.

Therefore:

- Do not hash private identifiers and assume they are protected.
- Do not publish hashes of confidential low-entropy information without a reviewed commitment design.
- Keep private source material off-chain.
- Anchor only approved public report manifests and appropriately minimised audit commitments.
- Review every field included in the manifest.

If a salted commitment is considered, document who holds the nonce, how verification works and how nonce disclosure is controlled. Do not add a salt that makes public proof verification impossible without designing the proof package.

## 9. Append-only audit history

The application should preserve a history of significant report lifecycle events.

Possible events:

- `REPORT_CREATED`
- `ASSESSMENT_COMPLETED`
- `REVIEW_REQUESTED`
- `REVIEW_APPROVED`
- `REPORT_PUBLISHED`
- `REPORT_CORRECTED`
- `REPORT_WITHDRAWN`
- `INTEGRITY_ANCHORED`

The backend owns the audit-event database and application-level event persistence.

The blockchain engineer defines the integrity representation and the commitments that should be anchored.

### Audit-event requirements

Each event should contain:

- Stable event identifier.
- Related report identifier.
- Related report version, where applicable.
- Event type.
- Event timestamp.
- Data or manifest hash.
- Previous-event reference or hash where the selected audit design requires it.
- Schema version.

Do not silently overwrite historical events.

### Corrections and withdrawals

If a report is corrected:

1. Preserve the previous report version.
2. Create a new report version.
3. Record the correction event.
4. Generate a new manifest.
5. Compute a new hash.
6. Include the new version in a subsequent Merkle batch.
7. Anchor the new batch root.
8. Link the new version to the previous version.

If a report is withdrawn, record a withdrawal event. Do not delete the previous integrity record or pretend the original report never existed.

The user interface must communicate that integrity proof does not mean a report remains factually current.

## 10. Merkle tree implementation

Merkle trees allow many report hashes to be represented by a single root hash.

Instead of submitting one blockchain transaction for every report, the system can batch multiple report fingerprints into a Merkle tree and anchor the root.

### Basic structure

```text
                 MERKLE ROOT
                  /       \
                 /         \
              HASH         HASH
             /   \         /   \
            /     \       /     \
         HASH     HASH  HASH     HASH
          |        |      |        |
        REPORT   REPORT REPORT   REPORT
        HASH     HASH   HASH     HASH
```

### Hashing convention

Use an explicit, documented tree convention.

Recommended initial convention:

```text
leaf_hash = SHA256(0x00 || report_hash)

parent_hash = SHA256(
    0x01 ||
    left_child ||
    right_child
)
```

The prefixes distinguish leaf hashing from internal-node hashing.

### Tree requirements

- Preserve a deterministic record order.
- Define how an odd number of nodes is handled.
- Preserve left/right ordering.
- Define the proof representation.
- Include the batch index for each leaf.
- Include the tree algorithm version.
- Use the same convention in construction and verification.
- Never silently change the algorithm for existing proofs.

For the initial implementation, use a deterministic rule for an odd final node, such as duplicating that node at the current level. Document this convention and test it.

Do not sort sibling pairs unless the chosen proof format explicitly uses a sorted-pair convention. Construction and verification must follow the same algorithm.

### Merkle proof contents

A proof package should contain:

- Report identifier.
- Report version.
- Canonical manifest or an authorised copy of it.
- Report hash.
- Merkle leaf hash.
- Merkle root.
- Batch identifier.
- Leaf index.
- Sibling hashes.
- Left/right direction information, where required.
- Hash algorithm.
- Canonicalisation version.
- Merkle algorithm version.
- Chain identifier.
- Contract address.
- Transaction hash.
- Anchor confirmation information.

A verifier must be able to reconstruct the report hash, reconstruct the Merkle path and compare the resulting root against the anchored root.

## 11. Smart contract specification

The smart contract should be deliberately small.

Its primary responsibility is to record Merkle roots and minimal batch metadata.

It must not attempt to store or interpret complete electoral reports.

### 11.1 Required functionality

The contract should support:

1. Anchoring a Merkle root.
2. Associating a root with a unique batch identifier.
3. Recording the batch leaf count.
4. Recording the relevant manifest or schema version identifier.
5. Emitting an event for each successful anchor.
6. Preventing unauthorised anchor operations.
7. Preventing accidental reuse of a batch identifier.
8. Exposing enough information for external verification.

### 11.2 Illustrative Solidity interface

```solidity
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

interface IReportIntegrityAnchor {
    event RootAnchored(
        bytes32 indexed batchId,
        bytes32 indexed merkleRoot,
        uint64 leafCount,
        bytes32 schemaHash,
        address indexed submitter
    );

    function anchorRoot(
        bytes32 batchId,
        bytes32 merkleRoot,
        uint64 leafCount,
        bytes32 schemaHash
    ) external;

    function getRoot(
        bytes32 batchId
    )
        external
        view
        returns (
            bytes32 merkleRoot,
            uint64 leafCount,
            bytes32 schemaHash,
            address submitter
        );
}
```

This is an interface proposal, not a complete production-ready contract.

The blockchain engineer must implement and test the concrete contract.

### 11.3 Access control

Only an authorised application signer or relayer should be allowed to anchor roots.

Requirements:

- Use established access-control patterns.
- Define an explicit anchor role.
- Define how administrators are controlled.
- Protect administrative privileges.
- Consider multisig ownership for production.
- Provide a safe revocation process for compromised signers.
- Do not permit arbitrary users to overwrite existing batches.

The MVP should avoid unnecessary upgradeability and complex contract features.

### 11.4 Contract events

Events should allow backend services and independent verifiers to discover anchors.

At minimum, the event should expose:

- Batch identifier.
- Merkle root.
- Leaf count.
- Schema hash or version identifier.
- Submitter address.

Do not emit private report content, user information or raw evidence.

### 11.5 Contract constraints

- Do not store full reports.
- Do not store uploaded media.
- Do not store private evidence.
- Do not create a token.
- Do not implement voting functionality.
- Do not let the contract label claims as true or false.
- Do not use the contract as an authentication replacement.

## 12. Blockchain anchoring lifecycle

The recommended lifecycle is:

1. A report version reaches the required approval state.
2. The backend provides the approved public manifest.
3. The integrity service validates the manifest.
4. The manifest is canonicalised.
5. The report hash is computed.
6. The hash is recorded in the integrity database.
7. The report hash is added to a pending Merkle batch.
8. The Merkle root is computed.
9. The backend submits or schedules the anchor transaction through the agreed interface.
10. The smart contract records the root.
11. The transaction receipt is obtained.
12. Confirmation and reorganisation status are monitored.
13. The proof package is generated and stored.
14. The backend exposes the proof through its API.

### Important publication rule

Do not automatically treat every AI-generated assessment as an approved public report.

The default public anchoring workflow should commit report versions that have passed the required human review and publication process.

Internal draft integrity may be recorded separately if the team has a clear reason, but it must not be confused with a published verification record.

## 13. Transaction management and chain finality

A transaction being submitted does not mean it has been confirmed.

The blockchain integration must track transaction state.

Suggested states:

| State | Meaning |
|---|---|
| `CREATED` | Integrity record exists locally |
| `BATCHED` | Record has been included in a Merkle batch |
| `SUBMITTED` | Anchor transaction was broadcast |
| `CONFIRMED` | Transaction satisfies the agreed confirmation policy |
| `FAILED` | Transaction failed |
| `REPLACED` | Transaction was replaced by another transaction |
| `REORGED` | Previously observed transaction is no longer in the canonical chain |
| `RETRY_PENDING` | A retry is scheduled |

The final naming should be agreed with the backend engineer.

### Required behaviour

- Handle RPC timeouts.
- Handle transaction submission errors.
- Handle insufficient gas funds.
- Handle nonce conflicts.
- Handle transaction replacements.
- Monitor receipts.
- Monitor block confirmations or the selected chain's finality mechanism.
- Detect relevant chain reorganisations.
- Reconcile local records against chain state.
- Avoid duplicate anchoring.
- Use idempotent batch identifiers.
- Preserve failed transaction information for diagnosis.

### Confirmation policy

Define the required confirmation or finality policy for the chosen network.

Do not treat a single observed transaction submission as final proof.

The user interface should distinguish:

- Pending anchor.
- Submitted transaction.
- Confirmed anchor.
- Verification unavailable.

## 14. Proof verification

A user or independent verifier should be able to confirm that a report version matches a fingerprint included in an anchored Merkle root.

### Verification procedure

1. Obtain the report manifest.
2. Canonicalise the manifest using the documented version.
3. Recompute its SHA-256 report hash.
4. Derive the Merkle leaf hash.
5. Rebuild the Merkle path using the supplied siblings and directions.
6. Obtain the resulting Merkle root.
7. Retrieve the anchor information from the specified contract.
8. Confirm that the stored root matches the calculated root.
9. Confirm the chain identifier and contract address.
10. Confirm the transaction's required confirmation state.

### Verification outcomes

Use clear outcomes:

| Outcome | Meaning |
|---|---|
| `VERIFIED` | The manifest produces an inclusion proof matching a confirmed anchor |
| `INVALID_MANIFEST` | The manifest cannot be canonicalised or validated |
| `HASH_MISMATCH` | The supplied content does not match the proof's report hash |
| `INVALID_MERKLE_PROOF` | The proof does not produce the expected root |
| `ANCHOR_NOT_FOUND` | The batch is not present in the queried contract |
| `ANCHOR_PENDING` | The transaction has not reached the required confirmation state |
| `CHAIN_UNAVAILABLE` | The chain or RPC service cannot be reached |
| `UNSUPPORTED_VERSION` | The proof uses an unsupported schema or algorithm version |

`VERIFIED` means integrity verification succeeded. It does not mean the report's factual claims are true.

### Independent verification

The project should provide a documented verification method that does not require trusting the original application server.

At minimum, an independent verifier should be able to use:

- The manifest.
- The proof package.
- The published contract address.
- The chain identifier.
- A trusted RPC endpoint or blockchain explorer.

## 15. Backend integration contract

The blockchain engineer must define stable interfaces for the backend engineer.

The blockchain engineer owns the hashing, batching, proof and smart-contract components.

The backend engineer owns application endpoints, database persistence, background jobs and transaction orchestration.

### Required integration operations

The blockchain module should expose capabilities equivalent to:

```text
create_record_commitment(manifest)
add_commitment_to_batch(record_hash)
build_merkle_batch(batch_records)
get_merkle_proof(record_id, batch_id)
verify_merkle_proof(manifest, proof)
prepare_anchor_transaction(batch)
verify_anchor_confirmation(transaction_hash)
get_anchor_status(batch_id)
```

These are conceptual operations. The final interface may be implemented as a Python package, internal service or another agreed module.

### Illustrative integration input

```json
{
  "report_id": "report_001",
  "report_version": 1,
  "manifest": {
    "schema_version": "1.0",
    "status": "PUBLISHED",
    "classification": "SUPPORTED"
  }
}
```

### Illustrative response

```json
{
  "report_id": "report_001",
  "report_version": 1,
  "report_hash": "0x...",
  "batch_id": "0x...",
  "merkle_root": "0x...",
  "anchor_status": "SUBMITTED",
  "transaction_hash": "0x..."
}
```

The final schemas must be agreed with the backend engineer.

### Backend responsibilities

The backend engineer should implement the application-level endpoints and persistence required to expose capabilities such as:

- Requesting an integrity commitment.
- Retrieving an integrity status.
- Retrieving a proof package.
- Requesting independent verification.
- Viewing anchor transaction information.

Do not create competing API implementations inside the blockchain module.

## 16. Suggested data model

The blockchain engineer should specify the fields needed for integrity operations. The backend engineer owns the actual database implementation and migrations.

Potential entities:

### Integrity records

- `id`
- `report_id`
- `report_version`
- `manifest_schema_version`
- `canonicalisation_version`
- `hash_algorithm`
- `report_hash`
- `leaf_hash`
- `batch_id`
- `leaf_index`
- `created_at`

### Merkle batches

- `id`
- `batch_id`
- `merkle_algorithm_version`
- `merkle_root`
- `leaf_count`
- `schema_hash`
- `batch_status`
- `created_at`

### Chain anchors

- `id`
- `batch_id`
- `chain_id`
- `contract_address`
- `transaction_hash`
- `block_number`
- `block_hash`
- `confirmation_status`
- `confirmed_at`
- `last_checked_at`

### Merkle proof records

- `id`
- `integrity_record_id`
- `batch_id`
- `leaf_index`
- `proof_payload`
- `created_at`

Do not place credentials, private keys or seed phrases in application database records.

The final schema must account for retries, transaction replacement and chain reorganisations.

## 17. Key management and security

The anchor transaction signer is a sensitive component.

A compromised signing key could allow an attacker to submit misleading anchors or misuse the application's authority.

### Required controls

- Never commit private keys to Git.
- Never place seed phrases in source code.
- Do not expose private keys to frontend code.
- Do not send private keys to Gemini or JEV.
- Use environment-specific secrets management.
- Use a dedicated signer or relayer account.
- Restrict the signer to the required transaction function.
- Monitor signer activity.
- Keep testnet and production credentials separate.
- Apply appropriate access controls.
- Establish a key rotation and compromise response process.
- Use a secure signing service or key management system for production.

### Contract security

Test for:

- Unauthorised root submission.
- Duplicate batch identifiers.
- Invalid zero values.
- Incorrect role assignment.
- Administrative privilege misuse.
- Unexpected reverts.
- Integer boundary conditions.
- Event correctness.
- Replay or duplicate submission scenarios.

Use established Solidity security patterns.

Do not assume that successful compilation means the contract is secure.

## 18. Testing requirements

### 18.1 Unit tests

Implement tests for:

- Canonicalisation.
- SHA-256 report hashing.
- Domain separation.
- Hash encoding.
- Merkle leaf calculation.
- Merkle parent calculation.
- Empty tree handling.
- Single-leaf tree.
- Odd number of leaves.
- Multiple tree levels.
- Proof generation.
- Proof verification.
- Invalid proof rejection.
- Manifest version handling.

### 18.2 Test vectors

Create deterministic test vectors.

For each vector, document:

- Input manifest.
- Canonical output bytes.
- Expected report hash.
- Expected leaf hash.
- Expected Merkle root.
- Expected proof.
- Expected verification result.

At least two independent implementations or test fixtures should agree on the canonical bytes and hash results.

### 18.3 Smart contract tests

Test:

- Authorised anchoring.
- Unauthorised submission rejection.
- Successful root storage.
- Event emission.
- Duplicate batch rejection.
- Invalid input rejection.
- Access-control changes.
- Role revocation.
- Transaction reverts.

### 18.4 Integration tests

Test:

- Backend-to-integrity-module interaction.
- Report commitment creation.
- Batch construction.
- Contract submission.
- Receipt retrieval.
- Confirmation tracking.
- Proof retrieval.
- Proof verification.
- RPC failure handling.
- Transaction retry behaviour.
- Reorganisation handling where test infrastructure permits.

### 18.5 Security testing

Include:

- Invalid manifests.
- Altered report content.
- Altered hashes.
- Altered sibling hashes.
- Incorrect leaf indices.
- Wrong contract address.
- Wrong chain identifier.
- Malicious proof payloads.
- Replayed batch requests.
- Compromised or unauthorised signer scenarios.

## 19. Performance and cost optimisation

The objective is to make integrity anchoring affordable and reliable.

### Requirements

- Batch multiple report fingerprints.
- Avoid one transaction per report unless justified.
- Define a batch size or time-based batching policy.
- Monitor gas usage.
- Track average anchoring cost.
- Track confirmation delay.
- Avoid unnecessary on-chain storage.
- Reuse established RPC infrastructure where appropriate.
- Handle provider rate limits.
- Cache public anchor lookups where safe.
- Monitor transaction failures.

### Batching policy

The team must decide:

- Maximum records per batch.
- Maximum waiting time before anchoring.
- Whether high-priority public reports can trigger immediate batching.
- Whether empty batches are prohibited.
- How failed batches are retried.
- How duplicate records are handled.

Do not optimise batch size without considering proof-generation cost, publication delay and operational reliability.

### Metrics

Track:

- Reports committed.
- Average batch size.
- Merkle tree construction time.
- Proof generation time.
- Proof verification time.
- Average gas used per anchor.
- Estimated cost per anchored report.
- Transaction failure rate.
- Average confirmation delay.
- Reorganisation count.
- RPC error rate.

## 20. Corrections, withdrawals and historical integrity

A report may be corrected after publication.

The blockchain layer must preserve integrity history rather than attempt to rewrite history.

Example:

```text
REPORT VERSION 1
        |
        v
HASH VERSION 1
        |
        v
ANCHOR VERSION 1
        |
        v
REPORT CORRECTED
        |
        v
REPORT VERSION 2
        |
        v
HASH VERSION 2
        |
        v
ANCHOR VERSION 2
```

The new version should reference the previous version in the off-chain report history.

A user verifying version 1 should still be able to verify its historical integrity. The interface should also indicate whether a newer version, correction or withdrawal exists.

A valid integrity proof does not mean the content is still current or accurate.

## 21. Implementation phases

### Phase 1: Architecture and cryptographic specification

Deliver:

- Blockchain architecture diagram.
- Manifest schema proposal.
- Canonicalisation specification.
- Hashing specification.
- Merkle tree specification.
- Initial chain-selection recommendation.
- Backend integration contract proposal.

**Exit condition:** Backend and blockchain engineers agree on the data and interface boundaries.

### Phase 2: Hashing and canonicalisation

Implement:

- Manifest validation.
- Deterministic canonicalisation.
- SHA-256 report hash.
- Domain separation.
- Deterministic test vectors.

**Exit condition:** Independent tests produce identical hashes for identical manifests.

### Phase 3: Merkle tree implementation

Implement:

- Leaf construction.
- Parent-node hashing.
- Batch construction.
- Odd-node handling.
- Proof generation.
- Proof verification.

**Exit condition:** Valid proofs verify and altered manifests or proofs fail.

### Phase 4: Smart contract

Implement:

- Minimal Solidity anchor contract.
- Access control.
- Root storage.
- Batch identifier protection.
- Event emission.
- Foundry test suite.

**Exit condition:** Contract tests demonstrate authorised anchoring and reject invalid or unauthorised operations.

### Phase 5: Testnet deployment

Implement:

- Testnet configuration.
- Contract deployment.
- Contract verification where supported.
- Signer configuration.
- Transaction submission.
- Receipt monitoring.
- Confirmation handling.

**Exit condition:** A batch root can be anchored and independently inspected on the selected testnet.

### Phase 6: Backend integration

Implement:

- Agreed module interface.
- Batch submission interface.
- Proof generation and retrieval.
- Anchor status integration.
- Error handling.
- Transaction reconciliation.

**Exit condition:** Backend can request an anchor and retrieve a verifiable proof package.

### Phase 7: End-to-end verification

Demonstrate:

1. A human-reviewed report is approved for publication.
2. The backend provides the approved manifest.
3. The blockchain module canonicalises it.
4. A deterministic report hash is generated.
5. The report hash enters a Merkle batch.
6. The batch root is anchored on the testnet.
7. The transaction reaches the defined confirmation state.
8. A proof package is returned.
9. The manifest and proof are independently verified.
10. Changing one character in the report causes verification to fail.

**Exit condition:** The complete integrity lifecycle works and its limits are clearly communicated.

## 22. Required deliverables

| Deliverable | Acceptance evidence |
|---|---|
| Blockchain architecture | Reviewed architecture and data-flow specification |
| Manifest specification | Agreed versioned manifest schema |
| Canonicalisation module | Deterministic implementation and test vectors |
| Hashing module | SHA-256 implementation with domain separation |
| Merkle implementation | Tree construction and proof verification |
| Smart contract | Solidity source code and tests |
| Testnet deployment | Contract address, chain ID and deployment transaction |
| Transaction integration | Working anchor submission and status handling |
| Proof package | Machine-readable inclusion proof |
| Verification tool | Independent proof verification |
| Security tests | Access-control and invalid-proof tests |
| Cost analysis | Gas and batching measurements |
| Integration documentation | Backend interface and error specifications |
| Operations documentation | Deployment, monitoring and key-management guidance |

## 23. Definition of done

The blockchain workstream is complete only when:

- The report manifest schema is agreed.
- Canonicalisation is deterministic.
- SHA-256 hashing is implemented and tested.
- Hash domain separation is documented.
- Merkle construction is deterministic.
- Merkle proofs can be generated.
- Valid Merkle proofs verify successfully.
- Invalid or altered proofs are rejected.
- The smart contract has appropriate access controls.
- The contract passes its test suite.
- A contract is deployed to the agreed testnet.
- An anchor transaction can be submitted and confirmed.
- Transaction failures are handled.
- Proof packages can be retrieved.
- Independent verification works without trusting the original application server.
- Corrections preserve historical versions.
- No private user data or raw media is stored on-chain.
- Backend integration tests pass.
- Costs and known limitations are documented.

## 24. Immediate execution checklist

- [ ] Agree blockchain/backend ownership boundaries.
- [ ] Agree which report lifecycle events require integrity commitments.
- [ ] Define the public report manifest.
- [ ] Define canonicalisation and hash versions.
- [ ] Implement SHA-256 hashing with domain separation.
- [ ] Create deterministic hashing test vectors.
- [ ] Implement Merkle tree construction.
- [ ] Implement proof generation and verification.
- [ ] Define odd-node handling and proof format.
- [ ] Implement the minimal Solidity anchoring contract.
- [ ] Add contract access control and tests.
- [ ] Select an EVM testnet with the team.
- [ ] Deploy and verify the testnet contract.
- [ ] Implement transaction and confirmation handling.
- [ ] Define the backend integration contract.
- [ ] Implement proof-package generation.
- [ ] Implement independent verification.
- [ ] Test corrections and historical versions.
- [ ] Document key management, security and operational procedures.
- [ ] Measure gas, batch size and confirmation delay.

## 25. Non-negotiable engineering rules

1. Never claim blockchain proves factual truth.
2. Never store private user data or raw media on-chain.
3. Never place credentials or private keys in source control.
4. Never hash arbitrary JSON without deterministic canonicalisation.
5. Never truncate cryptographic hashes.
6. Never use a transaction hash as a substitute for a report hash.
7. Never treat transaction submission as confirmation.
8. Never silently overwrite historical report versions.
9. Never allow an unauthorised account to anchor roots.
10. Never add a token or speculative blockchain feature without a clear product requirement.
11. Never describe an AI assessment as verified solely because its hash is anchored.
12. Never change a hashing or Merkle convention without versioning and a migration plan.

---

## Final engineering rule

The blockchain layer is not the verification engine. It is the integrity layer.

The first meaningful milestone is:

**Take an approved report, create a deterministic cryptographic fingerprint, include that fingerprint in a Merkle tree, anchor the root on an EVM testnet, and independently prove that the exact report version belongs to that anchored root.**

If changing the report does not cause verification to fail, the integrity system is not working.
