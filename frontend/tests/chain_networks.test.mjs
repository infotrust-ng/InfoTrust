import test from 'node:test';
import assert from 'node:assert';
import { readFileSync } from 'node:fs';
import { CHAIN_NETWORKS, describeAnchor } from '../src/services/chainNetworks.ts';

const SEPOLIA_CONTRACT = '0x244353C23f4922D174E6D95995021dc103ff7F5a';
const ONE_CONTRACT = '0xfa0adCE32c62862027E6eac315C49fB46e7E2899';
const TX = `0x${'ab'.repeat(32)}`;
const SYNTHETIC_TX = '0xe14855341b3d0a4df55452a081e52a38063e6e6bea1136812039b3c227e174b9';

function deployment(chainId) {
  return JSON.parse(readFileSync(new URL(`../../blockchain/deployments/deployment_${chainId}.json`, import.meta.url), 'utf8'));
}

test('network table matches the recorded contract deployments', () => {
  for (const chainId of [421614, 42161]) {
    const record = deployment(chainId);
    assert.strictEqual(CHAIN_NETWORKS[chainId].contractAddress.toLowerCase(), record.contract_address.toLowerCase());
    assert.strictEqual(record.chain_id, chainId);
  }
});

test('Arbitrum Sepolia proofs are labelled as test-network anchors with the Sepolia explorer', () => {
  const a = describeAnchor({ chain_id: 421614, contract_address: SEPOLIA_CONTRACT, transaction_hash: TX });
  assert.strictEqual(a.kind, 'testnet');
  assert.strictEqual(a.networkName, 'Arbitrum Sepolia');
  assert.strictEqual(a.transactionUrl, `https://sepolia.arbiscan.io/tx/${TX}`);
  assert.strictEqual(a.contractUrl, `https://sepolia.arbiscan.io/address/${SEPOLIA_CONTRACT}`);
  assert.ok(a.contractRecognised);
  assert.match(a.notice, /test network/);
});

test('Arbitrum One proofs use the mainnet explorer and are not called test anchors', () => {
  const a = describeAnchor({ chain_id: 42161, contract_address: ONE_CONTRACT.toLowerCase(), transaction_hash: TX });
  assert.strictEqual(a.kind, 'production');
  assert.strictEqual(a.networkName, 'Arbitrum One');
  assert.strictEqual(a.transactionUrl, `https://arbiscan.io/tx/${TX}`);
  assert.ok(a.contractRecognised, 'address comparison is case-insensitive');
  assert.doesNotMatch(a.notice, /test network|synthetic/i);
});

test('the committed synthetic fixture anchor is never presented as an election report', () => {
  const a = describeAnchor({ chain_id: 42161, contract_address: ONE_CONTRACT, transaction_hash: SYNTHETIC_TX });
  assert.strictEqual(a.kind, 'synthetic');
  assert.match(a.notice, /Synthetic test anchor/);
  assert.match(a.notice, /not a published election report/);
});

test('the synthetic list covers the committed sample proof package', () => {
  const pkg = JSON.parse(readFileSync(new URL('../../blockchain/deployments/sample_report/proof_package.json', import.meta.url), 'utf8'));
  assert.strictEqual(describeAnchor(pkg).kind, 'synthetic');
});

test('unknown chains get no network name and no explorer link', () => {
  const a = describeAnchor({ chain_id: 1, contract_address: ONE_CONTRACT, transaction_hash: TX });
  assert.strictEqual(a.kind, 'unknown-network');
  assert.strictEqual(a.networkName, null);
  assert.strictEqual(a.transactionUrl, null);
  assert.strictEqual(a.contractUrl, null);
  assert.match(a.notice, /Chain ID 1 is not a recognised InfoTrust network/);
});

test('a contract that does not match the recorded deployment is flagged', () => {
  const a = describeAnchor({ chain_id: 42161, contract_address: SEPOLIA_CONTRACT, transaction_hash: TX });
  assert.strictEqual(a.contractRecognised, false);
  assert.match(a.notice, /does not match InfoTrust's recorded deployment/);
});

test('malformed hashes and addresses never become explorer links', () => {
  const a = describeAnchor({
    chain_id: 421614,
    contract_address: 'javascript:alert(1)',
    transaction_hash: '0x12/../../evil',
  });
  assert.strictEqual(a.transactionUrl, null);
  assert.strictEqual(a.contractUrl, null);
  assert.strictEqual(a.contractAddress, null);
});

test('missing proof data yields a neutral description', () => {
  for (const proof of [undefined, null, {}]) {
    const a = describeAnchor(proof);
    assert.strictEqual(a.kind, 'unknown-network');
    assert.strictEqual(a.chainId, null);
    assert.strictEqual(a.transactionUrl, null);
  }
});
