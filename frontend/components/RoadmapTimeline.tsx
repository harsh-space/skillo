'use client';

import React, { useState } from 'react';
import {
  CheckCircle2,
  HelpCircle,
  ExternalLink,
  BookOpen,
  Code2,
  Award,
  AlertTriangle,
  PlayCircle,
  ChevronDown,
  ChevronUp,
} from 'lucide-react';
import { RoadmapStep } from '../lib/api';

interface RoadmapTimelineProps {
  roadmap: RoadmapStep[];
  targetRole: string;
  onExplainClick: (step: RoadmapStep) => void;
  onQuizClick: (step: RoadmapStep) => void;
}

export default function RoadmapTimeline({
  roadmap,
  targetRole,
  onExplainClick,
  onQuizClick,
}: RoadmapTimelineProps) {
  const [expandedSteps, setExpandedSteps] = useState<Record<string, boolean>>({});

  const toggleCollapse = (stepKey: string) => {
    setExpandedSteps((prev) => ({
      ...prev,
      [stepKey]: !prev[stepKey],
    }));
  };

  if (!roadmap || roadmap.length === 0) {
    return (
      <div className="glass-card rounded-[20px] p-10 text-center text-[#8d837a]">
        No roadmap generated yet. Enter your goal above to build your path.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="font-serif text-3xl text-[#f5f1ec] tracking-[-0.01em]">
            Your learning path
          </h2>
          <p className="text-xs text-[#8d837a] mt-0.5">
            Ordered by prerequisite dependencies for {targetRole}
          </p>
        </div>
        <span className="px-3.5 py-1 rounded-full eyebrow-pill font-mono text-[11px]">
          {roadmap.length} milestones
        </span>
      </div>

      <div className="relative pl-7 sm:pl-9 space-y-4 before:content-[''] before:absolute before:left-[13px] sm:before:left-[15px] before:top-4 before:bottom-4 before:w-px before:bg-gradient-to-b before:from-[#e07b53] before:via-[rgba(255,242,232,0.16)] before:to-[#6fb88a]">
        {roadmap.map((step, idx) => {
          const isCompleted = step.status === 'completed';
          const isInProgress = step.status === 'in_progress';
          const isRemedial = step.is_remedial;
          const stepKey = step.step_id || `step_${step.step}_${idx}`;
          const isCollapsed = !expandedSteps[stepKey];

          return (
            <div key={stepKey} className="relative group flex items-start gap-3">
              {/* Timeline Node */}
              <div
                className={`absolute -left-7 sm:-left-9 top-5 w-7 h-7 sm:w-8 sm:h-8 rounded-full flex items-center justify-center border transition-transform group-hover:scale-105 z-10 ${
                  isCompleted
                    ? 'bg-[#213327] border-[#6fb88a] text-[#6fb88a]'
                    : isRemedial
                    ? 'bg-[#362417] border-[#e0a153] text-[#e0a153]'
                    : isInProgress
                    ? 'bg-[#e07b53] border-[#e07b53] text-[#12100e]'
                    : 'bg-[#1a1613] border-[rgba(255,242,232,0.16)] text-[#8d837a]'
                }`}
              >
                {isCompleted ? (
                  <CheckCircle2 className="w-4 h-4" />
                ) : isRemedial ? (
                  <AlertTriangle className="w-3.5 h-3.5" />
                ) : isInProgress ? (
                  <PlayCircle className="w-4 h-4" />
                ) : (
                  <span className="text-[11px] font-mono font-semibold">
                    {String(step.step).padStart(2, '0')}
                  </span>
                )}
              </div>

              {/* Milestone Card */}
              <div
                className={`flex-1 glass-card rounded-[20px] p-4 sm:p-5 transition-colors duration-200 ${
                  isRemedial
                    ? 'border-[rgba(224,161,83,0.4)]'
                    : isInProgress
                    ? 'border-[rgba(224,123,83,0.42)]'
                    : isCompleted
                    ? 'border-[rgba(111,184,138,0.28)]'
                    : 'hover:border-[rgba(255,242,232,0.18)]'
                }`}
              >
                {/* Header */}
                <div
                  onClick={() => toggleCollapse(stepKey)}
                  className="flex flex-wrap items-center justify-between gap-3 cursor-pointer select-none"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span className="font-mono text-[11px] text-[#e07b53] shrink-0">
                      {String(step.step).padStart(2, '0')} / {String(roadmap.length).padStart(2, '0')}
                    </span>
                    <h3 className="text-[15px] sm:text-base font-medium text-[#f5f1ec] group-hover:text-white transition-colors truncate">
                      {step.skill_name}
                    </h3>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        toggleCollapse(stepKey);
                      }}
                      className="p-1 rounded-full text-[#8d837a] hover:text-[#f5f1ec] hover:bg-[#2a2420] transition-colors shrink-0"
                      aria-label={isCollapsed ? 'Expand step details' : 'Collapse step details'}
                    >
                      {isCollapsed ? (
                        <ChevronDown className="w-4 h-4" />
                      ) : (
                        <ChevronUp className="w-4 h-4" />
                      )}
                    </button>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    {isRemedial && (
                      <span className="px-2.5 py-0.5 rounded-full bg-[rgba(224,161,83,0.12)] border border-[rgba(224,161,83,0.3)] text-[#e0a153] text-[10px] font-medium uppercase tracking-wider inline-flex items-center gap-1">
                        <AlertTriangle className="w-3 h-3" />
                        Remedial
                      </span>
                    )}
                    {isInProgress && (
                      <span className="px-2.5 py-0.5 rounded-full bg-[rgba(224,123,83,0.14)] border border-[rgba(224,123,83,0.35)] text-[#f2b59b] text-[10px] font-medium uppercase tracking-wider">
                        Active
                      </span>
                    )}
                    {isCompleted && (
                      <span className="px-2.5 py-0.5 rounded-full bg-[rgba(111,184,138,0.12)] border border-[rgba(111,184,138,0.3)] text-[#a8ddb9] text-[10px] font-medium uppercase tracking-wider">
                        Mastered
                      </span>
                    )}
                    {step.status === 'not_started' && !isRemedial && (
                      <span className="px-2.5 py-0.5 rounded-full bg-[#211d1a] text-[#8d837a] text-[10px] font-medium uppercase tracking-wider">
                        {step.difficulty_stage || 'core'} · {step.estimated_hours || 4}h
                      </span>
                    )}

                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onQuizClick(step);
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#241f1b] hover:bg-[#e07b53] border border-[rgba(255,242,232,0.12)] hover:border-[#e07b53] text-[#e8e2da] hover:text-[#12100e] text-xs font-medium transition-all cursor-pointer"
                      title="Take quiz or mark progress"
                    >
                      <Award className="w-3.5 h-3.5 shrink-0" />
                      <span className="hidden sm:inline">Quiz</span>
                    </button>
                  </div>
                </div>

                {/* Expanded Details */}
                {!isCollapsed && (
                  <div className="mt-4 pt-4 border-t border-[rgba(255,242,232,0.07)] space-y-3.5">
                    {step.prerequisites && step.prerequisites.length > 0 && (
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="text-[11px] text-[#8d837a] mr-1">Requires:</span>
                        {step.prerequisites.map((prereq, pIdx) => (
                          <span
                            key={pIdx}
                            className="px-2.5 py-0.5 rounded-full bg-[#1a1613] border border-[rgba(255,242,232,0.08)] text-[#cfc7bd] text-[11px]"
                          >
                            {prereq}
                          </span>
                        ))}
                      </div>
                    )}

                    {step.resource && (
                      <div className="p-3.5 rounded-2xl bg-[#14110f] border border-[rgba(255,242,232,0.08)] flex items-center justify-between gap-3">
                        <div className="flex items-center gap-3 min-w-0">
                          <div className="w-9 h-9 rounded-full bg-[rgba(224,123,83,0.1)] border border-[rgba(224,123,83,0.2)] text-[#e07b53] flex items-center justify-center shrink-0">
                            {step.resource.type === 'project' ? (
                              <Code2 className="w-4 h-4" />
                            ) : (
                              <BookOpen className="w-4 h-4" />
                            )}
                          </div>
                          <div className="min-w-0">
                            <span className="text-[10px] font-mono uppercase tracking-wider text-[#e07b53] block">
                              {step.resource.resource_status === 'unavailable' || !step.resource.url
                                ? 'Resource Pending'
                                : `${step.resource.type || 'course'} · ${step.estimated_hours || 4}h`}
                            </span>
                            {step.resource.url && step.resource.resource_status !== 'unavailable' ? (
                              <a
                                href={step.resource.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="text-xs sm:text-[13px] font-medium text-[#f5f1ec] hover:text-[#e07b53] truncate block transition-colors"
                              >
                                {step.resource.title}
                              </a>
                            ) : (
                              <span className="text-xs sm:text-[13px] font-medium text-[#8d837a] truncate block">
                                {step.resource.title}
                              </span>
                            )}
                          </div>
                        </div>

                        {step.resource.url && step.resource.resource_status !== 'unavailable' && (
                          <a
                            href={step.resource.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="shrink-0 p-2 rounded-full bg-[#1f1b18] hover:bg-[#e07b53] text-[#cfc7bd] hover:text-[#12100e] transition-colors"
                            title="Open resource"
                            aria-label="Open resource"
                          >
                            <ExternalLink className="w-3.5 h-3.5" />
                          </a>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Explainability '?' Trigger */}
              <div className="flex items-center self-center shrink-0">
                <button
                  type="button"
                  onClick={() => onExplainClick(step)}
                  title="Why this recommendation?"
                  aria-label="Why this recommendation?"
                  className="w-9 h-9 rounded-full bg-[#1a1613] hover:bg-[rgba(224,123,83,0.16)] text-[#b4aba2] hover:text-[#e07b53] border border-[rgba(255,242,232,0.12)] hover:border-[rgba(224,123,83,0.45)] flex items-center justify-center transition-all cursor-pointer"
                >
                  <HelpCircle className="w-4 h-4" />
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
