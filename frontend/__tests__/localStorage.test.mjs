import test from 'node:test';
import assert from 'node:assert/strict';

// Minimal in-memory localStorage mock attached to globalThis.window
function installMockStorage(initial = {}, throwOnSet = false) {
  const store = new Map(Object.entries(initial));
  globalThis.window = {
    localStorage: {
      getItem: (k) => (store.has(k) ? store.get(k) : null),
      setItem: (k, v) => {
        if (throwOnSet) throw new Error('QuotaExceededError');
        store.set(k, String(v));
      },
      removeItem: (k) => store.delete(k),
      clear: () => store.clear(),
    },
  };
  return store;
}

const sampleRoadmap = {
  target_role: 'Backend Developer',
  target_role_id: 'role_backend_developer',
  roadmap: [
    {
      step_id: 'step_1_skill_python_advanced',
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
      explanation: 'Core backend requirement.',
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
};

const ls = await import('../lib/localStorage.ts');

test('saveRoadmapResult saves and restores active roadmap', () => {
  installMockStorage();
  const res = ls.saveRoadmapResult(sampleRoadmap, 'Become backend dev', ['HTML']);
  assert.equal(res.saved, true);
  const restored = ls.getActiveRoadmap();
  assert.ok(restored);
  assert.equal(restored.id, res.entry.id);
  assert.equal(restored.data.target_role_id, 'role_backend_developer');
});

test('updateSavedRoadmapStepsResult updates mastered skills and total hours', () => {
  installMockStorage();
  const saved = ls.saveRoadmapResult(sampleRoadmap, 'Become backend dev', ['HTML']);
  const nextSteps = [{ ...sampleRoadmap.roadmap[0], status: 'completed', estimated_hours: 8 }];
  const updated = ls.updateSavedRoadmapStepsResult(
    saved.entry.id,
    nextSteps,
    'Python (advanced)'
  );
  assert.ok(updated);
  assert.equal(updated.saved, true);
  assert.equal(updated.updated.data.total_estimated_hours, 8);
  assert.ok(updated.updated.current_skills.includes('Python (advanced)'));
});

test('updateSavedRoadmapStepsResult reports quota failure without losing in-memory update', () => {
  const store = installMockStorage();
  const saved = ls.saveRoadmapResult(sampleRoadmap, 'Become backend dev', ['HTML']);
  // Switch storage to throwing on write
  globalThis.window.localStorage.setItem = () => {
    throw new Error('QuotaExceededError');
  };
  const nextSteps = [{ ...sampleRoadmap.roadmap[0], status: 'completed' }];
  const res = ls.updateSavedRoadmapStepsResult(saved.entry.id, nextSteps, 'Python (advanced)');
  assert.ok(res);
  assert.equal(res.saved, false);
  assert.equal(res.reason, 'quota_or_unavailable');
  assert.equal(res.updated.data.roadmap[0].status, 'completed');
  assert.ok(store.has(ls.STORAGE_KEY));
});

test('future schema version enters read-only mode and refuses overwrite', () => {
  const futurePayload = JSON.stringify({
    version: 99,
    activeId: 'future_id',
    roadmaps: [],
  });
  const store = installMockStorage({ [ls.STORAGE_KEY]: futurePayload });

  assert.equal(ls.listSavedRoadmaps().length, 0);
  const saveRes = ls.saveRoadmapResult(sampleRoadmap, 'New goal', []);
  assert.equal(saveRes.saved, false);
  assert.equal(saveRes.reason, 'unsupported_schema_version');

  // Original payload MUST remain untouched
  assert.equal(store.get(ls.STORAGE_KEY), futurePayload);

  // deleteSavedRoadmap must also refuse to overwrite
  ls.deleteSavedRoadmap('future_id');
  assert.equal(store.get(ls.STORAGE_KEY), futurePayload);
});

test('malformed JSON recovers safely to empty list', () => {
  installMockStorage({ [ls.STORAGE_KEY]: '{not-valid-json' });
  assert.deepEqual(ls.listSavedRoadmaps(), []);
  assert.equal(ls.getActiveRoadmap(), null);
});

test('updateSavedRoadmapStepsResult handles unsaved fallbackEntry with not_found reason', () => {
  installMockStorage();
  const unsavedEntry = {
    id: 'rm_unsaved_1',
    goal_text: 'Become backend dev',
    current_skills: ['HTML'],
    data: sampleRoadmap,
    created_at: '2026-12-28T00:00:00.000Z',
    updated_at: '2026-12-28T00:00:00.000Z',
  };
  const nextSteps = [{ ...sampleRoadmap.roadmap[0], status: 'completed', estimated_hours: 7 }];
  const res = ls.updateSavedRoadmapStepsResult(
    unsavedEntry.id,
    nextSteps,
    'Python (advanced)',
    unsavedEntry
  );
  assert.ok(res);
  assert.equal(res.saved, false);
  assert.equal(res.reason, 'not_found');
  assert.equal(res.updated.data.roadmap[0].status, 'completed');
  assert.equal(res.updated.data.total_estimated_hours, 7);
  assert.ok(res.updated.current_skills.includes('Python (advanced)'));
});
