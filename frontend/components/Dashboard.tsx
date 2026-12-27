'use client';

import React, { useState, useEffect, useRef } from 'react';
import {
  RefreshCw,
  Compass,
  ChevronLeft,
  CheckCircle2,
  Clock,
  Network,
  X,
  ChevronDown,
  ChevronUp,
  Plus,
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
    <div className="max-w-6xl mx-auto py-10 px-4 sm:px-6 relative pb-24">
      {/* Editorial Header */}
      <div className="flex flex-wrap items-end justify-between gap-4 mb-8 pb-6 border-b border-[rgba(255,242,232,0.08)]">
        <div className="flex items-start gap-3.5">
          <button
            type="button"
            onClick={onReset}
            className="mt-1 p-2.5 rounded-full bg-[#1a1613] hover:bg-[#241f1b] border border-[rgba(255,242,232,0.1)] text-[#b4aba2] hover:text-[#f5f1ec] transition-colors cursor-pointer"
            title="Back to goal input"
            aria-label="Back to goal input"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
          <div>
            <div className="flex items-center gap-2.5 text-[11px] uppercase tracking-[0.14em] text-[#e07b53] font-medium mb-1">
              <Compass className="w-3.5 h-3.5" />
              <span>Target Roadmap</span>
              <span className="text-[#6e655d]">·</span>
              <span className="font-mono text-[#b4aba2] normal-case tracking-normal">
                ~{totalHours} hrs estimated
              </span>
            </div>
            <h1 className="font-serif text-[36px] sm:text-[48px] leading-[1.06] tracking-[-0.02em] text-[#f5f1ec]">
              {roadmapData.target_role}
            </h1>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={refreshRoadmap}
            disabled={isLoading}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#1a1613] hover:bg-[#241f1b] border border-[rgba(255,242,232,0.1)] text-[#cfc7bd] hover:text-[#f5f1ec] text-xs font-medium transition-colors cursor-pointer disabled:opacity-50"
            title="Recalculate fresh roadmap"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
          <button
            type="button"
            onClick={onReset}
            className="btn-white-pill inline-flex items-center gap-1.5 px-4 py-2 text-xs cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>New goal</span>
          </button>
        </div>
      </div>

      {isLoading ? (
        <div className="py-24 text-center">
          <div className="w-9 h-9 border-2 border-[#e07b53] border-t-transparent rounded-full animate-spin mx-auto mb-4" />
          <h3 className="font-serif text-2xl text-[#f5f1ec]">Recalculating your path…</h3>
          <p className="text-xs text-[#8d837a] mt-1">
            Running hybrid skill matching and DAG prerequisite ordering
          </p>
        </div>
      ) : (
        <div className="space-y-8">
          {/* Stats Capsule Toolbar */}
          <div ref={toolbarRef} className="relative z-20">
            <div className="glass-card rounded-[24px] p-2.5 sm:p-3 flex flex-wrap items-center gap-2 sm:gap-2.5">
              {/* Completion pill */}
              <div className="px-4 py-2 rounded-full bg-[#12100e] border border-[rgba(255,242,232,0.08)] flex items-center gap-2">
                <span className="text-sm font-mono font-semibold text-[#e07b53]">
                  {progressPct}%
                </span>
                <span className="text-[10px] uppercase tracking-[0.12em] text-[#8d837a] font-medium">
                  Done
                </span>
              </div>

              <button
                type="button"
                onClick={() => setActiveFloatingPanel((p) => (p === 'mastered' ? null : 'mastered'))}
                className={`px-3.5 py-2 rounded-full flex items-center gap-2 text-xs font-medium transition-colors cursor-pointer border ${
                  activeFloatingPanel === 'mastered'
                    ? 'bg-[rgba(111,184,138,0.14)] border-[rgba(111,184,138,0.4)] text-[#a8ddb9]'
                    : 'bg-[#1a1613] hover:bg-[#221d19] border-[rgba(255,242,232,0.08)] text-[#cfc7bd]'
                }`}
              >
                <CheckCircle2 className="w-3.5 h-3.5 text-[#6fb88a] shrink-0" />
                <span>Mastered</span>
                <span className="font-mono text-[11px] text-[#6fb88a]">{masteredTotal}</span>
                {activeFloatingPanel === 'mastered' ? (
                  <ChevronUp className="w-3.5 h-3.5 opacity-70" />
                ) : (
                  <ChevronDown className="w-3.5 h-3.5 opacity-70" />
                )}
              </button>

              <button
                type="button"
                onClick={() => setActiveFloatingPanel((p) => (p === 'gap' ? null : 'gap'))}
                className={`px-3.5 py-2 rounded-full flex items-center gap-2 text-xs font-medium transition-colors cursor-pointer border ${
                  activeFloatingPanel === 'gap'
                    ? 'bg-[rgba(224,123,83,0.14)] border-[rgba(224,123,83,0.4)] text-[#f2b59b]'
                    : 'bg-[#1a1613] hover:bg-[#221d19] border-[rgba(255,242,232,0.08)] text-[#cfc7bd]'
                }`}
              >
                <Clock className="w-3.5 h-3.5 text-[#e07b53] shrink-0" />
                <span>Remaining</span>
                <span className="font-mono text-[11px] text-[#e07b53]">{remainingGapCount}</span>
                {activeFloatingPanel === 'gap' ? (
                  <ChevronUp className="w-3.5 h-3.5 opacity-70" />
                ) : (
                  <ChevronDown className="w-3.5 h-3.5 opacity-70" />
                )}
              </button>

              <button
                type="button"
                onClick={() => setActiveFloatingPanel((p) => (p === 'trajectory' ? null : 'trajectory'))}
                className={`px-3.5 py-2 rounded-full flex items-center gap-2 text-xs font-medium transition-colors cursor-pointer border ${
                  activeFloatingPanel === 'trajectory'
                    ? 'bg-[rgba(255,242,232,0.1)] border-[rgba(255,242,232,0.28)] text-[#f5f1ec]'
                    : 'bg-[#1a1613] hover:bg-[#221d19] border-[rgba(255,242,232,0.08)] text-[#cfc7bd]'
                }`}
              >
                <Network className="w-3.5 h-3.5 text-[#b4aba2] shrink-0" />
                <span>DAG Trajectory</span>
                {activeFloatingPanel === 'trajectory' ? (
                  <ChevronUp className="w-3.5 h-3.5 opacity-70" />
                ) : (
                  <ChevronDown className="w-3.5 h-3.5 opacity-70" />
                )}
              </button>
            </div>

            {activeFloatingPanel && (
              <div className="mt-3 glass-card rounded-[20px] p-5">
                <div className="flex items-center justify-between pb-3 border-b border-[rgba(255,242,232,0.08)] mb-3.5">
                  <div className="font-serif text-xl text-[#f5f1ec]">
                    {activeFloatingPanel === 'mastered' && `Mastered competencies (${masteredTotal})`}
                    {activeFloatingPanel === 'gap' && `Remaining gaps (${remainingGapCount})`}
                    {activeFloatingPanel === 'trajectory' && 'Topological sequence & stages'}
                  </div>
                  <button
                    type="button"
                    onClick={() => setActiveFloatingPanel(null)}
                    className="p-1.5 rounded-full text-[#8d837a] hover:text-[#f5f1ec] hover:bg-[#241f1b] cursor-pointer"
                    aria-label="Close panel"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>

                {activeFloatingPanel === 'mastered' && (
                  <div className="flex flex-wrap gap-2 max-h-60 overflow-y-auto pr-1">
                    {entry.current_skills.map((skill, idx) => (
                      <span
                        key={`curr_${idx}`}
                        className="px-3 py-1 rounded-full bg-[rgba(111,184,138,0.1)] border border-[rgba(111,184,138,0.28)] text-[#a8ddb9] text-xs font-medium inline-flex items-center gap-1.5"
                      >
                        <CheckCircle2 className="w-3 h-3 text-[#6fb88a]" />
                        {skill}
                      </span>
                    ))}
                  </div>
                )}

                {activeFloatingPanel === 'gap' && (
                  <div className="flex flex-wrap gap-2 max-h-60 overflow-y-auto pr-1">
                    {roadmap
                      .filter((s) => s.status !== 'completed')
                      .map((s, idx) => (
                        <span
                          key={`rem_${idx}`}
                          className="px-3 py-1 rounded-full bg-[rgba(224,123,83,0.1)] border border-[rgba(224,123,83,0.28)] text-[#f2b59b] text-xs font-medium"
                        >
                          {s.skill_name}
                        </span>
                      ))}
                  </div>
                )}

                {activeFloatingPanel === 'trajectory' && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2.5 max-h-72 overflow-y-auto pr-1">
                    {roadmap.map((s) => (
                      <div
                        key={s.step_id}
                        className="px-3 py-2.5 rounded-xl border border-[rgba(255,242,232,0.08)] bg-[#14110f] text-xs flex items-center justify-between gap-2"
                      >
                        <div className="truncate">
                          <span className="font-mono text-[10px] text-[#e07b53] mr-1.5">
                            {String(s.step).padStart(2, '0')}
                          </span>
                          <span className="font-medium text-[#f5f1ec]">{s.skill_name}</span>
                        </div>
                        <span className="text-[10px] uppercase tracking-wider text-[#8d837a] shrink-0">
                          {s.difficulty_stage || 'core'} · {s.estimated_hours || 4}h
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Roadmap Timeline + Inline XAI Panel */}
          <div
            className={`w-full transition-all duration-300 ${
              activeExplainStep ? 'grid grid-cols-1 lg:grid-cols-12 gap-6 items-start' : ''
            }`}
          >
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
