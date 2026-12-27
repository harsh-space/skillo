/**
 * Skillo AI v3 — Browser-Local Roadmap Persistence (`localStorage`)
 * =================================================================
 *
 * Stores generated roadmaps, quiz progress, and local history strictly in the
 * user's browser — zero accounts, zero Firebase, zero server-side storage.
 */

import type { RoadmapData, RoadmapStep } from './api';

const STORAGE_KEY = 'skillo_v3_roadmaps';
const SCHEMA_VERSION = 1;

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

function readState(): StoredState {
  if (typeof window === 'undefined') {
    return { version: SCHEMA_VERSION, activeId: null, roadmaps: [] };
  }
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return { version: SCHEMA_VERSION, activeId: null, roadmaps: [] };
    }
    const parsed = JSON.parse(raw) as StoredState;
    if (!parsed || !Array.isArray(parsed.roadmaps)) {
      return { version: SCHEMA_VERSION, activeId: null, roadmaps: [] };
    }
    return {
      version: SCHEMA_VERSION,
      activeId: parsed.activeId || null,
      roadmaps: parsed.roadmaps,
    };
  } catch {
    return { version: SCHEMA_VERSION, activeId: null, roadmaps: [] };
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

  // Keep up to 30 most recent roadmaps locally so storage stays lean
  const nextList = [entry, ...state.roadmaps].slice(0, 30);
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
