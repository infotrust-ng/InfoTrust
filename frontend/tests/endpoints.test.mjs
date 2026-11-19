import test from 'node:test';
import assert from 'node:assert';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const rootDir = path.resolve(__dirname, '..');

test('ApiClient service covers all 30 backend routes', () => {
  const apiServiceContent = fs.readFileSync(path.join(rootDir, 'src/services/api.ts'), 'utf-8');

  const expectedMethods = [
    'getLive',
    'getReady',
    'getMetrics',
    'getDevToken',
    'getMe',
    'getFeed',
    'getReport',
    'getReportVersions',
    'getReportManifest',
    'verifyReportManifest',
    'publishReport',
    'createSubmission',
    'getSubmission',
    'getSubmissionResult',
    'getPublicSources',
    'getAdminSources',
    'getAdminSource',
    'createAdminSource',
    'seedAdminSources',
    'patchAdminSource',
    'deleteAdminSource',
    'crawlAdminSource',
    'getReviewQueue',
    'getUnextractedQueue',
    'getClaimDetail',
    'proposeCorrection',
    'decideAssessment',
    'getNotifications',
    'updateNotificationPreferences',
    'askQa',
  ];

  for (const method of expectedMethods) {
    const hasMethod = apiServiceContent.includes(`async ${method}(`);
    assert.strictEqual(hasMethod, true, `ApiClient is missing method: ${method}`);
  }
  assert.strictEqual(expectedMethods.length, 30);
});

test('ApiContext exposes comprehensive live actions without omitting endpoints', () => {
  const contextContent = fs.readFileSync(path.join(rootDir, 'src/context/ApiContext.tsx'), 'utf-8');

  const expectedContextActions = [
    'fetchFeed',
    'askQaAction',
    'fetchReport',
    'fetchReportVersions',
    'fetchReportManifest',
    'verifyReportManifestAction',
    'publishReportAction',
    'createSubmissionAction',
    'fetchSubmission',
    'fetchSubmissionResult',
    'fetchSources',
    'fetchAdminSource',
    'createSourceAction',
    'seedSourcesAction',
    'patchSourceAction',
    'deleteSourceAction',
    'crawlSourceAction',
    'fetchReviewQueue',
    'fetchUnextractedQueue',
    'fetchClaimDetail',
    'decideAssessmentAction',
    'proposeCorrectionAction',
    'fetchNotifications',
    'updatePreferencesAction',
    'fetchMetrics',
  ];

  for (const action of expectedContextActions) {
    const isExposed = contextContent.includes(`${action},`) || contextContent.includes(`${action}:`);
    assert.strictEqual(isExposed, true, `ApiContext does not expose: ${action}`);
  }
});

test('ApiExplorerView catalogs all 30 backend endpoints with valid configurations', () => {
  const explorerContent = fs.readFileSync(
    path.join(rootDir, 'src/components/endpoints/ApiExplorerView.tsx'),
    'utf-8'
  );

  const expectedEndpointIds = [
    'health_live',
    'health_ready',
    'metrics',
    'auth_dev_token',
    'auth_me',
    'feed_get',
    'qa_ask',
    'reports_get',
    'reports_versions',
    'reports_manifest',
    'reports_verify',
    'reports_publish',
    'submissions_create',
    'submissions_get',
    'submissions_result',
    'sources_public',
    'sources_admin_list',
    'sources_admin_create',
    'sources_seed',
    'sources_admin_get',
    'sources_admin_patch',
    'sources_admin_delete',
    'sources_crawl',
    'review_queue',
    'review_unextracted',
    'review_claim_detail',
    'review_claim_corrections',
    'review_decision',
    'notifications_history',
    'preferences_update',
  ];

  assert.strictEqual(expectedEndpointIds.length, 30);

  for (const id of expectedEndpointIds) {
    const hasEndpoint = explorerContent.includes(`id: '${id}'`);
    assert.strictEqual(hasEndpoint, true, `ApiExplorerView missing endpoint spec for id: ${id}`);
  }
});
