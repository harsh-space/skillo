import test from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { existsSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';

// Allow Node's native ESM TS runner to resolve extensionless relative imports like `./env` -> `./env.ts`
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (
      (specifier.startsWith('./') || specifier.startsWith('../')) &&
      !path.extname(specifier) &&
      context.parentURL
    ) {
      const parentDir = path.dirname(fileURLToPath(context.parentURL));
      const candidate = path.resolve(parentDir, `${specifier}.ts`);
      if (existsSync(candidate)) {
        return { url: pathToFileURL(candidate).href, shortCircuit: true };
      }
    }
    return nextResolve(specifier, context);
  },
});

const api = await import('../lib/api.ts');
const ls = await import('../lib/localStorage.ts');

function installMockStorage() {
  const store = new Map();
  globalThis.window = {
    localStorage: {
      getItem: (k) => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => store.set(k, String(v)),
      removeItem: (k) => store.delete(k),
      clear: () => store.clear(),
    },
  };
  return store;
}

const mkRoadmap = (roleId, roleName) => ({
  target_role: roleName,
  target_role_id: roleId,
  roadmap: [
    {
      step_id: `step_1_${roleId}`,
      step: 1,
      skill_id: 'skill_python_advanced',
      skill_name: 'Python (advanced)',
      resource: {
        resource_id: 'res_py_adv_course',
        title: 'Fluent Python',
        url: 'https://realpython.com/learning-paths/advanced-python-concepts/',
        type: 'course',
        is_remedial: false,
        resource_status: 'verified',
      },
      type: 'course',
      status: 'in_progress',
      explanation: 'Core requirement.',
      is_remedial: false,
      prerequisites: ['Python (basic)'],
      gap_score: 0.2,
      difficulty_stage: 'core',
      estimated_hours: 6,
    },
  ],
  gap_summary: { missing_skills: ['Python (advanced)'], matched_skills: [], details: [] },
  total_estimated_hours: 6,
  updated_at: '2026-12-28T00:00:00.000Z',
});

test('full history lifecycle: save two, switch active, update progress, delete active', () => {
  installMockStorage();
  const r1 = ls.saveRoadmapResult(mkRoadmap('role_backend_developer', 'Backend Developer'), 'backend', ['HTML']);
  const r2 = ls.saveRoadmapResult(mkRoadmap('role_ai_engineer', 'AI Engineer'), 'ai', ['Python (basic)']);
  assert.equal(r1.saved, true);
  assert.equal(r2.saved, true);
  assert.equal(ls.listSavedRoadmaps().length, 2);
  assert.equal(ls.getActiveRoadmap()?.id, r2.entry.id);

  // Switch active back to r1
  ls.setActiveRoadmap(r1.entry.id);
  assert.equal(ls.getActiveRoadmap()?.id, r1.entry.id);

  // Complete step on r1
  const updated = ls.updateSavedRoadmapStepsResult(
    r1.entry.id,
    [{ ...r1.entry.data.roadmap[0], status: 'completed' }],
    'Python (advanced)'
  );
  assert.equal(updated?.saved, true);
  assert.equal(ls.getActiveRoadmap()?.data.roadmap[0].status, 'completed');

  // Delete active (r1) -> active falls back to r2
  const remaining = ls.deleteSavedRoadmap(r1.entry.id);
  assert.equal(remaining.length, 1);
  assert.equal(ls.getActiveRoadmap()?.id, r2.entry.id);
});

test('api parses structured 409 GOAL_AMBIGUOUS and 422 GOAL_OUT_OF_SCOPE errors', async () => {
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () =>
      new Response(
        JSON.stringify({
          detail: {
            code: 'GOAL_AMBIGUOUS',
            message: 'Close match between Backend and DevOps.',
            candidate_roles: [{ role_id: 'role_backend_developer', name: 'Backend Developer', score: 0.45 }],
          },
        }),
        { status: 409, headers: { 'content-type': 'application/json' } }
      );

    await assert.rejects(
      () => api.generateRoadmap({ goal_text: 'cloud and backend', current_skills: [] }),
      (err) => err instanceof api.ApiError && err.code === 'GOAL_AMBIGUOUS' && err.status === 409
    );

    globalThis.fetch = async () =>
      new Response(
        JSON.stringify({ detail: { code: 'GOAL_OUT_OF_SCOPE', message: 'Unsupported goal.' } }),
        { status: 422, headers: { 'content-type': 'application/json' } }
      );

    await assert.rejects(
      () => api.generateRoadmap({ goal_text: 'airline pilot', current_skills: [] }),
      (err) => err instanceof api.ApiError && err.code === 'GOAL_OUT_OF_SCOPE' && err.status === 422
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('api constructs REQUEST_CANCELLED distinctly from BACKEND_TIMEOUT', () => {
  const cancelErr = new api.ApiError('Request was cancelled.', 0, 'REQUEST_CANCELLED');
  const timeoutErr = new api.ApiError('Timed out.', 408, 'BACKEND_TIMEOUT');
  assert.equal(cancelErr.code, 'REQUEST_CANCELLED');
  assert.equal(cancelErr.status, 0);
  assert.equal(timeoutErr.code, 'BACKEND_TIMEOUT');
  assert.equal(timeoutErr.status, 408);
});
