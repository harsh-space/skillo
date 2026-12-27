'use client';

import React from 'react';
import { X, Sparkles, Network, Target, CheckCircle2, ShieldCheck } from 'lucide-react';
import { RoadmapStep } from '../lib/api';

interface XaiDrawerProps {
  step: RoadmapStep | null;
  targetRole: string;
  isOpen: boolean;
  onClose: () => void;
}

export default function XaiDrawer({ step, targetRole, isOpen, onClose }: XaiDrawerProps) {
  if (!isOpen || !step) return null;

  return (
    <div className="sticky top-24 glass-card rounded-[20px] p-5 border border-[rgba(224,123,83,0.3)] space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between pb-3 border-b border-[rgba(255,242,232,0.08)]">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-full bg-[rgba(224,123,83,0.12)] border border-[rgba(224,123,83,0.28)] text-[#e07b53] flex items-center justify-center shrink-0">
            <Sparkles className="w-3.5 h-3.5" />
          </div>
          <div>
            <h3 className="text-[11px] font-medium text-[#e07b53] uppercase tracking-[0.14em]">
              Why this step
            </h3>
            <span className="font-mono text-[10px] text-[#8d837a]">
              Step {String(step.step).padStart(2, '0')} · {step.difficulty_stage || 'core'}
            </span>
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="p-1.5 rounded-full text-[#8d837a] hover:text-[#f5f1ec] hover:bg-[#2a2420] transition-colors cursor-pointer"
          aria-label="Close explanation panel"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Title */}
      <div>
        <span
          className={`text-[10px] uppercase font-mono px-2.5 py-0.5 rounded-full inline-block mb-2 border ${
            step.is_remedial
              ? 'bg-[rgba(224,161,83,0.12)] text-[#e0a153] border-[rgba(224,161,83,0.3)]'
              : 'eyebrow-pill'
          }`}
        >
          {step.is_remedial ? 'Remedial Module' : `Milestone ${step.step}`}
        </span>
        <h2 className="font-serif text-2xl text-[#f5f1ec] leading-tight">{step.skill_name}</h2>
      </div>

      {/* Grounded Rationale */}
      <div className="p-4 rounded-2xl border border-[rgba(224,123,83,0.25)] bg-[rgba(224,123,83,0.06)]">
        <div className="flex items-center gap-1.5 text-[11px] font-medium text-[#e09a7c] mb-1.5">
          <ShieldCheck className="w-3.5 h-3.5 text-[#e07b53] shrink-0" />
          <span>DAG-grounded rationale</span>
        </div>
        <p className="text-[13px] text-[#e8e2da] leading-relaxed">
          {step.explanation ||
            'Recommended to satisfy prerequisite dependencies and close core skill gaps identified from your goal.'}
        </p>
      </div>

      {/* Fact Matrix */}
      <div className="space-y-2 text-xs">
        <h4 className="text-[10px] font-medium text-[#8d837a] uppercase tracking-[0.14em]">
          Underlying signals
        </h4>

        <div className="p-3 rounded-xl bg-[#14110f] border border-[rgba(255,242,232,0.07)] flex items-center gap-2.5">
          <Target className="w-3.5 h-3.5 text-[#e07b53] shrink-0" />
          <div className="min-w-0">
            <span className="text-[10px] text-[#8d837a] block">Target role</span>
            <span className="text-xs font-medium text-[#f5f1ec] truncate block">{targetRole}</span>
          </div>
        </div>

        <div className="p-3 rounded-xl bg-[#14110f] border border-[rgba(255,242,232,0.07)] flex items-start gap-2.5">
          <Network className="w-3.5 h-3.5 text-[#b4aba2] mt-0.5 shrink-0" />
          <div className="min-w-0 flex-1">
            <span className="text-[10px] text-[#8d837a] block">Prerequisites</span>
            {step.prerequisites && step.prerequisites.length > 0 ? (
              <div className="flex flex-wrap gap-1.5 mt-1.5">
                {step.prerequisites.map((p, idx) => (
                  <span
                    key={idx}
                    className="px-2 py-0.5 rounded-full bg-[#211d1a] border border-[rgba(255,242,232,0.1)] text-[#cfc7bd] text-[10px]"
                  >
                    {p}
                  </span>
                ))}
              </div>
            ) : (
              <span className="text-[11px] text-[#cfc7bd]">Foundational entry point</span>
            )}
          </div>
        </div>

        <div className="p-3 rounded-xl bg-[#14110f] border border-[rgba(255,242,232,0.07)] flex items-center gap-2.5">
          <CheckCircle2 className="w-3.5 h-3.5 text-[#6fb88a] shrink-0" />
          <div className="min-w-0">
            <span className="text-[10px] text-[#8d837a] block">Prior skill similarity</span>
            <span className="text-xs font-mono text-[#f5f1ec]">
              {step.gap_score ? `${(step.gap_score * 100).toFixed(0)}% profile match` : '0% prior coverage'}
            </span>
          </div>
        </div>
      </div>

      <button
        type="button"
        onClick={onClose}
        className="w-full py-2 rounded-full bg-[#241f1b] hover:bg-[#2e2823] border border-[rgba(255,242,232,0.1)] text-[#cfc7bd] hover:text-[#f5f1ec] text-xs font-medium transition-colors cursor-pointer"
      >
        Dismiss
      </button>
    </div>
  );
}
