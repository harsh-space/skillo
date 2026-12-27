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
 * Limitations (deliberate stateless trade-off):
 *   - Progress is scoped to one browser & device (no account sync).
 *   - Clearing site data removes saved roadmaps.
 *   - Malformed/corrupted or unsupported-version payloads recover safely to an
 *     empty state without throwing.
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
}

function emptyState(): StoredState {
  return { version: SCHEMA_VERSION, activeId: null, roadmaps: [] };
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
    Array.isArray(e.data.roadmap) &&
    typeof e.updated_at === 'string'
  );
}

/** Migrate legacy/unversioned stored payloads into the current schema version. */
function migrateState(raw: unknown): StoredState {
  if (!raw || typeof raw !== 'object') return emptyState();
  const obj = raw as Partial<StoredState>;

  // Future schema migrations can branch explicitly on `obj.version` here.
  if (obj.version !== undefined && typeof obj.version !== 'number') {
    return emptyState();
  }
  if (typeof obj.version === 'number' && obj.version > SCHEMA_VERSION) {
    // Unknown future schema: refuse to overwrite destructively by returning empty view.
    console.warn(`[LocalStorage] Unsupported future schema version ${obj.version}.`);
    return emptyState();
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

function writeState(state: StoredState): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch (err) {
    console.warn('[LocalStorage] Could not save roadmaps (quota or disabled):', err);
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

export function saveRoadmap(
  data: RoadmapData,
  goalText: string,
  currentSkills: string[]
): SavedRoadmapEntry {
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

  const nextList = [entry, ...state.roadmaps].slice(0, MAX_SAVED_ROADMAPS);
  writeState({ version: SCHEMA_VERSION, activeId: id, roadmaps: nextList });
  return entry;
}

export function updateSavedRoadmapSteps(
  id: string,
  updatedSteps: RoadmapStep[],
  newlyMasteredSkill?: string | null
): SavedRoadmapEntry | null {
  const state = readState();
  const idx = state.roadmaps.findIndex((r) => r.id === id);
  if (idx === -1) return null;

  const existing = state.roadmaps[idx];
  const nextSkills =
    newlyMasteredSkill && !existing.current_skills.includes(newlyMasteredSkill)
      ? [...existing.current_skills, newlyMasteredSkill]
      : existing.current_skills;

  const updated: SavedRoadmapEntry = {
    ...existing,
    current_skills: nextSkills,
    data: {
      ...existing.data,
      roadmap: updatedSteps,
      total_estimated_hours: Number(
        updatedSteps.reduce((acc, s) => acc + (s.estimated_hours || 0), 0).toFixed(1)
      ),
      updated_at: new Date().toISOString(),
    },
    updated_at: new Date().toISOString(),
  };

  state.roadmaps[idx] = updated;
  writeState(state);
  return updated;
}

export function setActiveRoadmap(id: string): SavedRoadmapEntry | null {
  const state = readState();
  const found = state.roadmaps.find((r) => r.id === id) || null;
  if (found) {
    state.activeId = found.id;
    writeState(state);
  }
  return found;
}

export function deleteSavedRoadmap(id: string): SavedRoadmapEntry[] {
  const state = readState();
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
