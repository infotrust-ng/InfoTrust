// Network-aware descriptions of integrity anchors.
//
// The network shown to users is derived only from the proof's own chain ID and
// checked against InfoTrust's recorded contract deployments
// (blockchain/deployments/deployment_<chainId>.json). Unknown chains get no
// explorer link and no network name: the UI must not guess.

export interface ChainNetwork {
  chainId: number;
  name: string;
  explorerBaseUrl: string;
  testnet: boolean;
  /** InfoTrust ReportIntegrityAnchor address recorded for this chain. */
  contractAddress: string;
}

export const CHAIN_NETWORKS: Readonly<Record<number, ChainNetwork>> = {
  421614: {
    chainId: 421614,
    name: 'Arbitrum Sepolia',
    explorerBaseUrl: 'https://sepolia.arbiscan.io',
    testnet: true,
    contractAddress: '0x244353C23f4922D174E6D95995021dc103ff7F5a',
  },
  42161: {
    chainId: 42161,
    name: 'Arbitrum One',
    explorerBaseUrl: 'https://arbiscan.io',
    testnet: false,
    contractAddress: '0xfa0adCE32c62862027E6eac315C49fB46e7E2899',
  },
};

// Anchors known to be synthetic fixtures rather than published election
// reports (blockchain/deployments/sample_report: "Synthetic integrity fixture;
// not a factual election claim"). Keyed by lower-case transaction hash.
export const SYNTHETIC_ANCHOR_TRANSACTIONS: ReadonlySet<string> = new Set([
  '0xe14855341b3d0a4df55452a081e52a38063e6e6bea1136812039b3c227e174b9',
]);

export type AnchorKind = 'production' | 'testnet' | 'synthetic' | 'unknown-network';

export interface AnchorDescription {
  kind: AnchorKind;
  chainId: number | null;
  /** Display name, or null when the chain is not a recognised InfoTrust network. */
  networkName: string | null;
  contractAddress: string | null;
  /** True only when the proof's contract matches the recorded deployment for its chain. */
  contractRecognised: boolean;
  transactionUrl: string | null;
  contractUrl: string | null;
  /** One sentence suitable for display next to the proof. */
  notice: string;
}

const HEX_TX = /^0x[0-9a-fA-F]{64}$/;
const HEX_ADDRESS = /^0x[0-9a-fA-F]{40}$/;

export function describeAnchor(proof?: {
  chain_id?: number | null;
  contract_address?: string | null;
  transaction_hash?: string | null;
} | null): AnchorDescription {
  const chainId = typeof proof?.chain_id === 'number' ? proof.chain_id : null;
  const network = chainId !== null ? CHAIN_NETWORKS[chainId] : undefined;
  const contract = proof?.contract_address && HEX_ADDRESS.test(proof.contract_address) ? proof.contract_address : null;
  const tx = proof?.transaction_hash && HEX_TX.test(proof.transaction_hash) ? proof.transaction_hash : null;

  if (!network) {
    return {
      kind: 'unknown-network',
      chainId,
      networkName: null,
      contractAddress: contract,
      contractRecognised: false,
      transactionUrl: null,
      contractUrl: null,
      notice: chainId === null
        ? 'No network is recorded for this proof.'
        : `Chain ID ${chainId} is not a recognised InfoTrust network; no explorer link is shown.`,
    };
  }

  const contractRecognised = contract !== null && contract.toLowerCase() === network.contractAddress.toLowerCase();
  const synthetic = tx !== null && SYNTHETIC_ANCHOR_TRANSACTIONS.has(tx.toLowerCase());
  const kind: AnchorKind = synthetic ? 'synthetic' : network.testnet ? 'testnet' : 'production';

  let notice: string;
  if (synthetic) {
    notice = `Synthetic test anchor on ${network.name}; it is not a published election report.`;
  } else if (network.testnet) {
    notice = `Anchored on ${network.name}, a public test network used for demonstration, not a production record.`;
  } else {
    notice = `Anchored on ${network.name}.`;
  }
  if (!contractRecognised) {
    notice += ' The contract address does not match InfoTrust\'s recorded deployment for this network.';
  }

  return {
    kind,
    chainId,
    networkName: network.name,
    contractAddress: contract,
    contractRecognised,
    transactionUrl: tx ? `${network.explorerBaseUrl}/tx/${tx}` : null,
    contractUrl: contract ? `${network.explorerBaseUrl}/address/${contract}` : null,
    notice,
  };
}
