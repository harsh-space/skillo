/**
 * Skillo AI v3 — Browser-Local Roadmap Persistence (`localStorage`)
 * =================================================================
 *
 * Schema (`STORAGE_KEY = "skillo_v3_roadmaps"`):
 *   {
 *     version: 1,
 *     activeId: string | null,
 *     roadmaps: SavedRoadmapEntry[]   // max 30 most recent entries
 *   }
 *
 * Safety & recovery:
 *   - Validates every stored entry, step, and resource object before returning.
 *   - If a stored payload has a newer schema version than `SCHEMA_VERSION`,
 *     storage enters read-only mode so mutation calls NEVER overwrite newer data.
 *   - Malformed JSON or invalid fields recover safely to an empty state.
 */

import type { RoadmapData, RoadmapStep } from './api';

export const STORAGE_KEY = 'skillo_v3_roadmaps';
export const SCHEMA_VERSION = 1;
export const MAX_SAVED_ROADMAPS = 30;

export interface SavedRoadmapEntry {
  id: string;
  goal_text: string;
  current_skills: string[];
  data: RoadmapData;
  created_at: string;
  updated_at: string;
}

interface StoredState {
  version: number;
  activeId: string | null;
  roadmaps: SavedRoadmapEntry[];
  readOnlyFutureVersion?: boolean;
}

const VALID_STEP_STATUSES = new Set(['not_started', 'in_progress', 'completed', 'skippable']);

function emptyState(readOnlyFutureVersion = false): StoredState {
  return {
    version: SCHEMA_VERSION,
    activeId: null,
    roadmaps: [],
    readOnlyFutureVersion,
  };
}

function isValidStep(value: unknown): value is RoadmapStep {
  if (!value || typeof value !== 'object') return false;
  const s = value as Partial<RoadmapStep>;
  if (
    typeof s.step_id !== 'string' ||
    typeof s.step !== 'number' ||
    typeof s.skill_id !== 'string' ||
    typeof s.skill_name !== 'string' ||
    typeof s.status !== 'string' ||
    !VALID_STEP_STATUSES.has(s.status) ||
    !s.resource ||
    typeof s.resource !== 'object'
  ) {
    return false;
  }
  const r = s.resource as Partial<RoadmapStep['resource']>;
  return typeof r.resource_id === 'string' && typeof r.title === 'string';
}

function isValidEntry(value: unknown): value is SavedRoadmapEntry {
  if (!value || typeof value !== 'object') return false;
  const e = value as Partial<SavedRoadmapEntry>;
  return (
    typeof e.id === 'string' &&
    e.id.length > 0 &&
    typeof e.goal_text === 'string' &&
    Array.isArray(e.current_skills) &&
    !!e.data &&
    typeof e.data === 'object' &&
    typeof e.data.target_role_id === 'string' &&
    typeof e.data.target_role === 'string' &&
    Array.isArray(e.data.roadmap) &&
    e.data.roadmap.every(isValidStep) &&
    typeof e.updated_at === 'string'
  );
}

/** Migrate legacy/unversioned payloads without overwriting newer schema versions. */
function migrateState(raw: unknown): StoredState {
  if (!raw || typeof raw !== 'object') return emptyState();
  const obj = raw as Partial<StoredState>;

  if (obj.version !== undefined && typeof obj.version !== 'number') {
    return emptyState();
  }
  if (typeof obj.version === 'number' && obj.version > SCHEMA_VERSION) {
    console.warn(
      `[LocalStorage] Stored schema v${obj.version} is newer than supported v${SCHEMA_VERSION}. Entering read-only mode to avoid data loss.`
    );
    return emptyState(true);
  }

  const validRoadmaps = Array.isArray(obj.roadmaps)
    ? obj.roadmaps.filter(isValidEntry).slice(0, MAX_SAVED_ROADMAPS)
    : [];

  const activeExists =
    typeof obj.activeId === 'string' && validRoadmaps.some((r) => r.id === obj.activeId);

  return {
    version: SCHEMA_VERSION,
    activeId: activeExists ? (obj.activeId as string) : validRoadmaps[0]?.id || null,
    roadmaps: validRoadmaps,
    readOnlyFutureVersion: false,
  };
}

function readState(): StoredState {
  if (typeof window === 'undefined') return emptyState();
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return emptyState();
    const parsed = JSON.parse(raw);
    return migrateState(parsed);
  } catch {
    return emptyState();
  }
}

function writeState(state: StoredState): boolean {
  if (typeof window === 'undefined') return false;
  if (state.readOnlyFutureVersion) {
    console.warn('[LocalStorage] Refusing to overwrite newer unsupported schema version.');
    return false;
  }
  try {
    const payload = {
      version: SCHEMA_VERSION,
      activeId: state.activeId,
      roadmaps: state.roadmaps,
    };
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
    return true;
  } catch (err) {
    console.warn('[LocalStorage] Could not save roadmaps (quota or disabled):', err);
    return false;
  }
}

export function listSavedRoadmaps(): SavedRoadmapEntry[] {
  const state = readState();
  return [...state.roadmaps].sort(
    (a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()
  );
}

export function getActiveRoadmapId(): string | null {
  return readState().activeId;
}

export function getActiveRoadmap(): SavedRoadmapEntry | null {
  const state = readState();
  if (!state.activeId) return null;
  return state.roadmaps.find((r) => r.id === state.activeId) || null;
}

export interface SaveRoadmapResult {
  saved: boolean;
  entry: SavedRoadmapEntry;
  reason?: 'unsupported_schema_version' | 'quota_or_unavailable';
}

export interface UpdateRoadmapResult {
  updated: SavedRoadmapEntry;
  saved: boolean;
  reason?: 'unsupported_schema_version' | 'quota_or_unavailable' | 'not_found';
}

/** Pure helper: returns a new entry with updated steps, mastered skills, and total hours. */
export function applyRoadmapStepsUpdate(
  existing: SavedRoadmapEntry,
  updatedSteps: RoadmapStep[],
  newlyMasteredSkill?: string | null
): SavedRoadmapEntry {
  const now = new Date().toISOString();
  const nextSkills =
    newlyMasteredSkill && !existing.current_skills.includes(newlyMasteredSkill)
      ? [...existing.current_skills, newlyMasteredSkill]
      : existing.current_skills;

  return {
    ...existing,
    current_skills: nextSkills,
    data: {
      ...existing.data,
      roadmap: updatedSteps,
      total_estimated_hours: Number(
        updatedSteps.reduce((acc, s) => acc + (s.estimated_hours || 0), 0).toFixed(1)
      ),
      updated_at: now,
    },
    updated_at: now,
  };
}

export function saveRoadmapResult(
  data: RoadmapData,
  goalText: string,
  currentSkills: string[]
): SaveRoadmapResult {
  const state = readState();
  const now = new Date().toISOString();
  const id = `rm_${data.target_role_id}_${Date.now()}`;

  const entry: SavedRoadmapEntry = {
    id,
    goal_text: goalText,
    current_skills: currentSkills,
    data,
    created_at: now,
    updated_at: now,
  };

  if (state.readOnlyFutureVersion) {
    return { saved: false, entry, reason: 'unsupported_schema_version' };
  }

  const nextList = [entry, ...state.roadmaps].slice(0, MAX_SAVED_ROADMAPS);
  const ok = writeState({ version: SCHEMA_VERSION, activeId: id, roadmaps: nextList });
  return ok
    ? { saved: true, entry }
    : { saved: false, entry, reason: 'quota_or_unavailable' };
}

export function saveRoadmap(
  data: RoadmapData,
  goalText: string,
  currentSkills: string[]
): SavedRoadmapEntry {
  return saveRoadmapResult(data, goalText, currentSkills).entry;
}

export function updateSavedRoadmapSteps(
  id: string,
  updatedSteps: RoadmapStep[],
  newlyMasteredSkill?: string | null
): SavedRoadmapEntry | null {
  const res = updateSavedRoadmapStepsResult(id, updatedSteps, newlyMasteredSkill);
  return res && res.saved ? res.updated : null;
}

export function updateSavedRoadmapStepsResult(
  id: string,
  updatedSteps: RoadmapStep[],
  newlyMasteredSkill?: string | null,
  fallbackEntry?: SavedRoadmapEntry
): UpdateRoadmapResult | null {
  const state = readState();
  if (state.readOnlyFutureVersion) {
    if (!fallbackEntry) return null;
    return {
      updated: applyRoadmapStepsUpdate(fallbackEntry, updatedSteps, newlyMasteredSkill),
      saved: false,
      reason: 'unsupported_schema_version',
    };
  }

  const idx = state.roadmaps.findIndex((r) => r.id === id);
  if (idx === -1) {
    if (!fallbackEntry) return null;
    return {
      updated: applyRoadmapStepsUpdate(fallbackEntry, updatedSteps, newlyMasteredSkill),
      saved: false,
      reason: 'not_found',
    };
  }

  const updated = applyRoadmapStepsUpdate(state.roadmaps[idx], updatedSteps, newlyMasteredSkill);
  state.roadmaps[idx] = updated;
  const saved = writeState(state);
  return saved
    ? { updated, saved: true }
    : { updated, saved: false, reason: 'quota_or_unavailable' };
}

export function setActiveRoadmap(id: string): SavedRoadmapEntry | null {
  const state = readState();
  if (state.readOnlyFutureVersion) return null;
  const found = state.roadmaps.find((r) => r.id === id) || null;
  if (found) {
    state.activeId = found.id;
    writeState(state);
  }
  return found;
}

export function deleteSavedRoadmap(id: string): SavedRoadmapEntry[] {
  const state = readState();
  if (state.readOnlyFutureVersion) return [];
  const remaining = state.roadmaps.filter((r) => r.id !== id);
  const nextActive =
    state.activeId === id
      ? remaining.length > 0
        ? remaining[0].id
        : null
      : state.activeId;
  writeState({ version: SCHEMA_VERSION, activeId: nextActive, roadmaps: remaining });
  return remaining;
}
