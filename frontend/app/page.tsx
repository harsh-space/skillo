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
import { History, HardDrive, AlertTriangle } from 'lucide-react';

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
    <main
      className={`min-h-screen relative overflow-x-hidden ${
        currentStep === 'onboarding'
          ? 'md:overflow-y-hidden md:h-screen overflow-y-auto min-h-screen'
          : ''
      }`}
    >
      <OrbitBackground isDashboard={currentStep === 'dashboard'} />

      {/* Top Brand Header */}
      <header className="border-b border-slate-800/80 bg-slate-950/50 backdrop-blur-md sticky top-0 z-40 py-2.5 sm:py-3.5 shadow-lg shadow-black/20 px-3 sm:px-8">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          {/* Left History Drawer Trigger */}
          <div className="w-auto sm:w-40 flex items-center justify-start">
            <button
              type="button"
              onClick={() => setIsHistoryOpen(true)}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-900/80 hover:bg-slate-800 border border-slate-800 hover:border-slate-700 text-slate-200 text-xs font-semibold shadow-sm transition-all cursor-pointer active:scale-95 group"
              title="View roadmaps saved locally in this browser"
            >
              <History className="w-3.5 h-3.5 text-indigo-400 group-hover:rotate-[-20deg] transition-transform" />
              <span className="hidden sm:inline">Saved Paths</span>
            </button>
          </div>

          {/* Centered Brand Title */}
          <div className="flex flex-col items-center justify-center text-center gap-0.5 mx-auto">
            <span className="font-black text-2xl sm:text-3xl bg-gradient-to-r from-white via-indigo-200 to-indigo-400 bg-clip-text text-transparent tracking-tight cursor-default select-none">
              Skillo AI
            </span>
            <span className="text-[10px] sm:text-[11px] font-semibold tracking-wider text-indigo-300/80 uppercase">
              Personalized • Career Roadmap • Local & Private
            </span>
          </div>

          {/* Right Local-Only Badge */}
          <div className="w-auto sm:w-40 flex items-center justify-end">
            <div
              className="hidden sm:flex items-center gap-1.5 bg-slate-900/80 border border-slate-800 rounded-full px-2.5 py-1 text-[11px] text-slate-300"
              title="No account required. Roadmaps are saved privately in this browser."
            >
              <HardDrive className="w-3 h-3 text-emerald-400" />
              <span>Local Storage</span>
            </div>
          </div>
        </div>
      </header>

      {/* Main Content Area */}
      <div className="relative z-10 w-full">
        {storageWarning && (
          <div className="max-w-4xl mx-auto px-4 pt-3">
            <div className="flex items-center gap-2 text-xs text-amber-300 bg-amber-950/60 border border-amber-500/30 rounded-xl px-3.5 py-2.5">
              <AlertTriangle className="w-4 h-4 shrink-0 text-amber-400" />
              <span>{storageWarning}</span>
            </div>
          </div>
        )}
        <div className="w-full overflow-hidden">
          <div
            className={`flex items-start w-[200%] transition-transform duration-700 ease-[cubic-bezier(0.16,1,0.3,1)] ${
              currentStep === 'dashboard' ? '-translate-x-1/2' : 'translate-x-0'
            }`}
          >
            {/* Panel 1: Goal & Skills Input */}
            <div
              className={`w-1/2 flex-shrink-0 transition-opacity duration-500 ${
                currentStep === 'dashboard'
                  ? 'opacity-0 pointer-events-none h-0 overflow-hidden'
                  : 'opacity-100'
              }`}
            >
              <GoalInput onComplete={handleRoadmapGenerated} />
            </div>

            {/* Panel 2: Roadmap Dashboard */}
            <div
              className={`w-1/2 flex-shrink-0 transition-opacity duration-700 ${
                currentStep === 'dashboard'
                  ? 'opacity-100 pointer-events-auto'
                  : 'opacity-0 pointer-events-none h-0 overflow-hidden'
              }`}
            >
              {activeEntry ? (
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
        </div>
      </div>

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
