'use client';

import React, { useState, useEffect } from 'react';
import GoalInput from '../components/GoalInput';
import Dashboard from '../components/Dashboard';
import OrbitBackground from '../components/OrbitBackground';
import HistoryDrawer from '../components/HistoryDrawer';
import {
  SavedRoadmapEntry,
  getActiveRoadmap,
  saveRoadmapResult,
  updateSavedRoadmapSteps,
} from '../lib/localStorage';
import { RoadmapData, RoadmapStep } from '../lib/api';
import { History, AlertTriangle } from 'lucide-react';

export default function Home() {
  const [currentStep, setCurrentStep] = useState<'onboarding' | 'dashboard'>('onboarding');
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);
  const [activeEntry, setActiveEntry] = useState<SavedRoadmapEntry | null>(null);
  const [storageWarning, setStorageWarning] = useState<string | null>(null);

  // Restore last active roadmap from browser localStorage on mount
  useEffect(() => {
    const saved = getActiveRoadmap();
    if (saved) {
      setActiveEntry(saved);
      setCurrentStep('dashboard');
    }
  }, []);

  const handleRoadmapGenerated = (
    data: RoadmapData,
    goalText: string,
    currentSkills: string[]
  ) => {
    const result = saveRoadmapResult(data, goalText, currentSkills);
    setActiveEntry(result.entry);
    if (!result.saved) {
      setStorageWarning(
        result.reason === 'unsupported_schema_version'
          ? 'This roadmap could not be saved because existing browser data uses a newer schema version.'
          : 'This roadmap is shown for this session, but browser storage is full or unavailable.'
      );
    } else {
      setStorageWarning(null);
    }
    setCurrentStep('dashboard');
  };

  const handleSelectSavedEntry = (entry: SavedRoadmapEntry) => {
    setActiveEntry(entry);
    setCurrentStep('dashboard');
  };

  const handleStepsUpdated = (
    updatedSteps: RoadmapStep[],
    newlyMasteredSkill?: string | null
  ) => {
    if (!activeEntry) return;
    const updated = updateSavedRoadmapSteps(activeEntry.id, updatedSteps, newlyMasteredSkill);
    if (updated) {
      setActiveEntry(updated);
      return;
    }

    // Keep session-only (unsaved) roadmaps fully interactive when storage is unavailable or read-only.
    const now = new Date().toISOString();
    setActiveEntry((prev) => {
      if (!prev) return prev;
      const nextSkills =
        newlyMasteredSkill && !prev.current_skills.includes(newlyMasteredSkill)
          ? [...prev.current_skills, newlyMasteredSkill]
          : prev.current_skills;
      return {
        ...prev,
        current_skills: nextSkills,
        data: {
          ...prev.data,
          roadmap: updatedSteps,
          total_estimated_hours: Number(
            updatedSteps.reduce((acc, s) => acc + (s.estimated_hours || 0), 0).toFixed(1)
          ),
          updated_at: now,
        },
        updated_at: now,
      };
    });
  };

  const handleReset = () => {
    setCurrentStep('onboarding');
  };

  return (
    <main className="min-h-screen relative overflow-x-hidden flex flex-col">
      <OrbitBackground isDashboard={currentStep === 'dashboard'} />

      {/* Compact Floating Obsidian Pill Navbar */}
      <header className="sticky top-0 z-40 pt-4 sm:pt-5 px-3 pointer-events-none flex justify-center">
        <nav
          aria-label="Primary"
          className="nav-pill pointer-events-auto w-fit rounded-full px-2.5 sm:px-3 py-1.5 flex items-center gap-2 sm:gap-2.5"
        >
          {/* Brand Mark (returns to Goal input) */}
          <button
            type="button"
            onClick={() => setCurrentStep('onboarding')}
            className="flex items-center gap-0.5 pl-2 pr-1.5 py-1 rounded-full font-mono text-sm font-semibold tracking-tight text-[#f5f1ec] hover:opacity-85 transition-opacity cursor-pointer shrink-0"
            title="Skillo home"
          >
            <span className="text-[#e07b53]">&lt;/</span>
            <span>skillo</span>
            <span className="text-[#e07b53]">&gt;</span>
          </button>

          <span className="h-4 w-px bg-[rgba(255,242,232,0.12)]" aria-hidden="true" />

          {/* Active Roadmap Switcher (only shown once a roadmap exists) */}
          {activeEntry && (
            <button
              type="button"
              onClick={() => setCurrentStep('dashboard')}
              className={`px-3 py-1 rounded-full text-xs sm:text-[13px] font-medium transition-colors cursor-pointer ${
                currentStep === 'dashboard'
                  ? 'bg-[#2a2420] text-[#f5f1ec]'
                  : 'text-[#b4aba2] hover:text-[#f5f1ec]'
              }`}
            >
              Roadmap
            </button>
          )}

          {/* Local Saved Roadmaps Drawer */}
          <button
            type="button"
            onClick={() => setIsHistoryOpen(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs sm:text-[13px] font-medium text-[#b4aba2] hover:text-[#f5f1ec] transition-colors cursor-pointer"
          >
            <History className="w-3.5 h-3.5" />
            <span>Saved</span>
          </button>

          {/* White Pill CTA (shown when viewing a roadmap) */}
          {currentStep === 'dashboard' && (
            <button
              type="button"
              onClick={handleReset}
              className="btn-white-pill px-3.5 py-1 text-xs sm:text-[13px] cursor-pointer whitespace-nowrap"
            >
              New path
            </button>
          )}
        </nav>
      </header>

      {/* Main Content Area */}
      <div className="relative z-10 w-full flex-1 flex flex-col">
        {storageWarning && (
          <div className="max-w-3xl mx-auto w-full px-4 pt-4">
            <div
              role="status"
              className="flex items-center gap-2.5 text-xs text-[#e8c58b] bg-[rgba(224,161,83,0.10)] border border-[rgba(224,161,83,0.28)] rounded-2xl px-4 py-2.5"
            >
              <AlertTriangle className="w-4 h-4 shrink-0 text-[#e0a153]" />
              <span>{storageWarning}</span>
            </div>
          </div>
        )}

        <div className="w-full flex-1">
          {currentStep === 'onboarding' ? (
            <GoalInput onComplete={handleRoadmapGenerated} />
          ) : activeEntry ? (
            <Dashboard
              key={activeEntry.id}
              entry={activeEntry}
              onStepsUpdated={handleStepsUpdated}
              onRegenerated={handleRoadmapGenerated}
              onReset={handleReset}
            />
          ) : null}
        </div>
      </div>

      {/* Minimal Footer */}
      <footer className="relative z-10 border-t border-[rgba(255,242,232,0.06)] py-6 px-4 mt-auto">
        <div className="max-w-5xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-[#8d837a]">
          <span className="font-mono">
            <span className="text-[#e07b53]">&lt;/</span>skillo
            <span className="text-[#e07b53]">&gt;</span> · Stateless career roadmap engine
          </span>
          <span>Zero accounts · Saved privately in your browser</span>
        </div>
      </footer>

      {/* Browser-local Saved Roadmaps Drawer */}
      <HistoryDrawer
        isOpen={isHistoryOpen}
        onClose={() => setIsHistoryOpen(false)}
        activeEntryId={activeEntry?.id || null}
        onSelectEntry={handleSelectSavedEntry}
        onNewRoadmap={() => {
          setCurrentStep('onboarding');
        }}
      />
    </main>
  );
}
