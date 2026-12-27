'use client';

import React, { useState, useEffect, useRef } from 'react';
import {
  RefreshCw,
  Compass,
  Sparkles,
  ChevronLeft,
  CheckCircle2,
  Clock,
  Network,
  X,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import RoadmapTimeline from './RoadmapTimeline';
import QuizModal from './QuizModal';
import XaiDrawer from './XaiDrawer';
import { RoadmapStep, RoadmapData, generateRoadmap, FeedbackResult } from '../lib/api';
import { SavedRoadmapEntry } from '../lib/localStorage';

interface DashboardProps {
  entry: SavedRoadmapEntry;
  onStepsUpdated: (steps: RoadmapStep[], newlyMasteredSkill?: string | null) => void;
  onRegenerated: (data: RoadmapData, goalText: string, currentSkills: string[]) => void;
  onReset: () => void;
}

export default function Dashboard({
  entry,
  onStepsUpdated,
  onRegenerated,
  onReset,
}: DashboardProps) {
  const [isLoading, setIsLoading] = useState(false);
  const [activeExplainStep, setActiveExplainStep] = useState<RoadmapStep | null>(null);
  const [activeQuizStep, setActiveQuizStep] = useState<RoadmapStep | null>(null);
  const [activeFloatingPanel, setActiveFloatingPanel] = useState<'mastered' | 'gap' | 'trajectory' | null>(null);
  const toolbarRef = useRef<HTMLDivElement>(null);

  const roadmapData = entry.data;
  const roadmap = roadmapData.roadmap || [];

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (toolbarRef.current && !toolbarRef.current.contains(event.target as Node)) {
        setActiveFloatingPanel(null);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const refreshRoadmap = async () => {
    setIsLoading(true);
    try {
      const fresh = await generateRoadmap({
        target_role_id: roadmapData.target_role_id,
        current_skills: entry.current_skills,
      });
      onRegenerated(fresh, entry.goal_text, entry.current_skills);
    } catch (err) {
      console.error('Roadmap refresh error:', err);
    } finally {
      setIsLoading(false);
    }
  };

  const handleFeedbackApplied = (feedbackResponse: FeedbackResult) => {
    if (feedbackResponse?.updated_roadmap) {
      onStepsUpdated(feedbackResponse.updated_roadmap, feedbackResponse.newly_mastered_skill);
    }
  };

  const completedCount = roadmap.filter((s) => s.status === 'completed').length;
  const totalSteps = roadmap.length;
  const progressPct = totalSteps > 0 ? Math.round((completedCount / totalSteps) * 100) : 0;
  const masteredTotal = entry.current_skills.length + completedCount;
  const remainingGapCount = totalSteps - completedCount;
  const totalHours =
    roadmapData.total_estimated_hours ??
    Number(roadmap.reduce((acc, s) => acc + (s.estimated_hours || 0), 0).toFixed(1));

  return (
    <div className="max-w-7xl mx-auto py-8 px-4 sm:px-6 relative pb-24">
      {/* Header */}
      <div className="flex items-center justify-between gap-4 mb-6 pb-6 border-b border-slate-800/80">
        <div className="flex items-center gap-3">
          <button
            onClick={onReset}
            className="p-2.5 rounded-xl bg-slate-800/80 hover:bg-slate-700 text-slate-300 hover:text-white transition-colors cursor-pointer"
            title="Back to Goal & Skills"
          >
            <ChevronLeft className="w-5 h-5" />
          </button>
          <div>
            <div className="flex items-center gap-2 text-xs text-slate-400">
              <span className="font-semibold text-indigo-400">Target Roadmap</span>
              <span>•</span>
              <span>~{totalHours} hrs estimated</span>
            </div>
            <h1 className="text-2xl sm:text-3xl font-extrabold text-white mt-1 flex items-center gap-2">
              <Compass className="w-6 h-6 text-indigo-400" />
              <span className="bg-gradient-to-r from-indigo-400 to-cyan-400 bg-clip-text text-transparent">
                {roadmapData.target_role}
              </span>
            </h1>
          </div>
        </div>
      </div>

      {isLoading ? (
        <div className="py-24 text-center">
          <div className="w-10 h-10 border-3 border-indigo-500 border-t-transparent rounded-full animate-spin mx-auto mb-4" />
          <h3 className="text-base font-bold text-white">Recalculating Roadmap...</h3>
          <p className="text-xs text-slate-400 mt-1">Running hybrid skill matching and DAG ordering</p>
        </div>
      ) : (
        <div className="space-y-6">
          {/* Toolbar */}
          <div ref={toolbarRef} className="relative z-20">
            <div className="glass-card rounded-2xl p-2.5 sm:p-3 border border-slate-800/90 shadow-xl backdrop-blur-xl bg-slate-950/80 flex flex-wrap items-center justify-between gap-2.5 sm:gap-3">
              <div className="flex items-center gap-2 sm:gap-3 flex-wrap">
                <div className="px-3.5 py-1.5 rounded-xl bg-slate-900/90 border border-slate-800 flex items-center gap-2">
                  <span className="text-xs sm:text-sm font-mono font-bold bg-gradient-to-r from-indigo-300 to-cyan-300 bg-clip-text text-transparent">
                    {progressPct}%
                  </span>
                  <span className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                    Done
                  </span>
                </div>

                <button
                  type="button"
                  onClick={() => setActiveFloatingPanel((p) => (p === 'mastered' ? null : 'mastered'))}
                  className={`px-3 py-1.5 rounded-xl flex items-center gap-2 text-xs font-semibold transition-all cursor-pointer ${
                    activeFloatingPanel === 'mastered'
                      ? 'bg-emerald-600/30 border border-emerald-400 text-emerald-300'
                      : 'bg-slate-900/80 hover:bg-emerald-950/40 border border-slate-800 text-emerald-400'
                  }`}
                >
                  <CheckCircle2 className="w-4 h-4 shrink-0" />
                  <span>Mastered</span>
                  <span className="font-mono text-[11px] px-1.5 py-0.2 rounded bg-emerald-500/20 text-emerald-300">
                    {masteredTotal}
                  </span>
                  {activeFloatingPanel === 'mastered' ? <ChevronUp className="w-3.5 h-3.5 opacity-70" /> : <ChevronDown className="w-3.5 h-3.5 opacity-70" />}
                </button>

                <button
                  type="button"
                  onClick={() => setActiveFloatingPanel((p) => (p === 'gap' ? null : 'gap'))}
                  className={`px-3 py-1.5 rounded-xl flex items-center gap-2 text-xs font-semibold transition-all cursor-pointer ${
                    activeFloatingPanel === 'gap'
                      ? 'bg-rose-600/30 border border-rose-400 text-rose-300'
                      : 'bg-slate-900/80 hover:bg-rose-950/40 border border-slate-800 text-rose-400'
                  }`}
                >
                  <Clock className="w-4 h-4 shrink-0" />
                  <span>Remaining Gap</span>
                  <span className="font-mono text-[11px] px-1.5 py-0.2 rounded bg-rose-500/20 text-rose-300">
                    {remainingGapCount}
                  </span>
                  {activeFloatingPanel === 'gap' ? <ChevronUp className="w-3.5 h-3.5 opacity-70" /> : <ChevronDown className="w-3.5 h-3.5 opacity-70" />}
                </button>

                <button
                  type="button"
                  onClick={() => setActiveFloatingPanel((p) => (p === 'trajectory' ? null : 'trajectory'))}
                  className={`px-3 py-1.5 rounded-xl flex items-center gap-2 text-xs font-semibold transition-all cursor-pointer ${
                    activeFloatingPanel === 'trajectory'
                      ? 'bg-indigo-600/30 border border-indigo-400 text-indigo-300'
                      : 'bg-slate-900/80 hover:bg-indigo-950/40 border border-slate-800 text-indigo-400'
                  }`}
                >
                  <Network className="w-4 h-4 shrink-0" />
                  <span className="hidden sm:inline">DAG Trajectory</span>
                  <span className="sm:hidden">DAG</span>
                  {activeFloatingPanel === 'trajectory' ? <ChevronUp className="w-3.5 h-3.5 opacity-70" /> : <ChevronDown className="w-3.5 h-3.5 opacity-70" />}
                </button>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={refreshRoadmap}
                  disabled={isLoading}
                  className="px-3.5 py-1.5 rounded-xl bg-slate-900/80 hover:bg-slate-800 border border-slate-800 text-slate-200 text-xs font-semibold flex items-center gap-1.5 transition-all cursor-pointer"
                  title="Recalculate fresh roadmap"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
                  <span className="hidden sm:inline">Refresh</span>
                </button>

                <button
                  type="button"
                  onClick={onReset}
                  className="px-3.5 py-1.5 rounded-xl bg-gradient-to-r from-indigo-600 to-indigo-500 hover:from-indigo-500 hover:to-indigo-400 text-white text-xs font-semibold flex items-center gap-1.5 shadow-md shadow-indigo-600/30 transition-all cursor-pointer"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>New Goal</span>
                </button>
              </div>
            </div>

            {activeFloatingPanel && (
              <div className="mt-3 glass-card rounded-2xl p-5 border border-slate-700/80 shadow-2xl shadow-black/70 backdrop-blur-xl">
                <div className="flex items-center justify-between pb-3 border-b border-slate-800 mb-3">
                  <div className="flex items-center gap-2 font-bold text-sm text-white">
                    {activeFloatingPanel === 'mastered' && <span>Mastered Competencies ({masteredTotal})</span>}
                    {activeFloatingPanel === 'gap' && <span>Skill Gap Breakdown ({remainingGapCount} remaining)</span>}
                    {activeFloatingPanel === 'trajectory' && <span>Topological Trajectory & Stages</span>}
                  </div>
                  <button
                    type="button"
                    onClick={() => setActiveFloatingPanel(null)}
                    className="p-1 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 cursor-pointer"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>

                {activeFloatingPanel === 'mastered' && (
                  <div className="flex flex-wrap gap-2 max-h-60 overflow-y-auto pr-1">
                    {entry.current_skills.map((skill, idx) => (
                      <span
                        key={`curr_${idx}`}
                        className="px-3 py-1 rounded-lg bg-emerald-950/40 border border-emerald-500/30 text-emerald-300 text-xs font-medium flex items-center gap-1.5"
                      >
                        <CheckCircle2 className="w-3 h-3" />
                        {skill}
                      </span>
                    ))}
                  </div>
                )}

                {activeFloatingPanel === 'gap' && (
                  <div className="flex flex-wrap gap-2 max-h-60 overflow-y-auto pr-1">
                    {roadmap.filter((s) => s.status !== 'completed').map((s, idx) => (
                      <span
                        key={`rem_${idx}`}
                        className="px-3 py-1 rounded-lg bg-rose-950/40 border border-rose-500/30 text-rose-300 text-xs font-medium"
                      >
                        {s.skill_name}
                      </span>
                    ))}
                  </div>
                )}

                {activeFloatingPanel === 'trajectory' && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2 max-h-72 overflow-y-auto pr-1">
                    {roadmap.map((s) => (
                      <div
                        key={s.step_id}
                        className="p-2.5 rounded-xl border border-slate-800 bg-slate-900/60 text-xs flex items-center justify-between gap-2"
                      >
                        <div className="truncate">
                          <span className="font-mono text-[10px] text-slate-400 mr-1.5">#{s.step}</span>
                          <span className="font-semibold text-white">{s.skill_name}</span>
                        </div>
                        <span className="text-[10px] uppercase text-indigo-300 shrink-0">
                          {s.difficulty_stage || 'core'} · {s.estimated_hours || 4}h
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Roadmap Timeline + XAI Side Panel */}
          <div className={`w-full transition-all duration-300 ${activeExplainStep ? 'grid grid-cols-1 lg:grid-cols-12 gap-6 items-start' : ''}`}>
            <div className={activeExplainStep ? 'lg:col-span-7 xl:col-span-8' : 'w-full'}>
              <RoadmapTimeline
                roadmap={roadmap}
                targetRole={roadmapData.target_role}
                onExplainClick={(step) => {
                  if (activeExplainStep?.step_id === step.step_id) {
                    setActiveExplainStep(null);
                  } else {
                    setActiveExplainStep(step);
                  }
                }}
                onQuizClick={(step) => setActiveQuizStep(step)}
              />
            </div>

            {activeExplainStep && (
              <div className="lg:col-span-5 xl:col-span-4">
                <XaiDrawer
                  step={activeExplainStep}
                  targetRole={roadmapData.target_role}
                  isOpen={!!activeExplainStep}
                  onClose={() => setActiveExplainStep(null)}
                />
              </div>
            )}
          </div>
        </div>
      )}

      {activeQuizStep && (
        <QuizModal
          steps={roadmap}
          step={activeQuizStep}
          isOpen={!!activeQuizStep}
          onClose={() => setActiveQuizStep(null)}
          onFeedbackApplied={handleFeedbackApplied}
        />
      )}
    </div>
  );
}
