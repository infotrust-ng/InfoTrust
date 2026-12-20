import test from 'node:test';
import assert from 'node:assert';
import { canAccessTab, showsInMenu } from '../src/lib/access.ts';

const anonymous = { subject: 'anonymous', role: 'public_user' };
const citizen = { subject: 'c1', role: 'public_user' };
const reviewer = { subject: 'r1', role: 'reviewer' };
const admin = { subject: 'a1', role: 'admin' };
const ALL = ['portal', 'feed', 'report', 'sources', 'submissions', 'notifications', 'review', 'auth', 'health', 'demo', 'api-explorer'];
// Claim submission is closed unless the build sets VITE_SUBMISSIONS_OPEN=true.
const PUBLIC = ['portal', 'feed', 'report', 'sources', 'notifications'];
const menu = (account) => ALL.filter((tab) => showsInMenu(tab, account));

test('each role sees only its own menu entries', () => {
  assert.deepStrictEqual(menu(anonymous), [...PUBLIC, 'auth']);
  assert.deepStrictEqual(menu(citizen), PUBLIC);
  assert.deepStrictEqual(menu(reviewer), [...PUBLIC, 'review']);
  assert.deepStrictEqual(menu(admin), [...PUBLIC, 'review', 'health', 'demo', 'api-explorer']);
});

test('restricted pages stay closed to lower roles', () => {
  for (const tab of ['health', 'demo', 'api-explorer']) {
    for (const account of [anonymous, citizen, reviewer]) assert.equal(canAccessTab(tab, account), false, tab);
    assert.equal(canAccessTab(tab, admin), true);
  }
  assert.equal(canAccessTab('review', citizen), false);
  assert.equal(canAccessTab('review', reviewer), true);
});

test('an anonymous session never passes on a stale elevated role', () => {
  assert.equal(canAccessTab('api-explorer', { subject: 'anonymous', role: 'admin' }), false);
});
