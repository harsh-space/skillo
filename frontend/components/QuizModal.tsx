'use client';

import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { X, Award, AlertTriangle, CheckCircle, Flame, ArrowRight } from 'lucide-react';
import { RoadmapStep, sendFeedback } from '../lib/api';

interface QuizModalProps {
  steps: RoadmapStep[];
  step: RoadmapStep;
  isOpen: boolean;
  onClose: () => void;
  onFeedbackApplied: (result: any) => void;
}

export default function QuizModal({
  steps,
  step,
  isOpen,
  onClose,
  onFeedbackApplied,
}: QuizModalProps) {
  const [mounted, setMounted] = useState(false);
  const [selectedScore, setSelectedScore] = useState<number>(40);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [feedbackResult, setFeedbackResult] = useState<any>(null);

  useEffect(() => {
    setMounted(true);
  }, []);

  if (!isOpen || !mounted) return null;

  const handleScoreSubmit = async (score: number) => {
    setIsSubmitting(true);
    try {
      const res = await sendFeedback(steps, step.step_id, 'quiz_score', score);
      setFeedbackResult(res);
      onFeedbackApplied(res);
    } catch (err) {
      console.error('Quiz submission error:', err);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleMarkComplete = async () => {
    setIsSubmitting(true);
    try {
      const res = await sendFeedback(steps, step.step_id, 'completed');
      setFeedbackResult(res);
      onFeedbackApplied(res);
    } catch (err) {
      console.error('Complete error:', err);
    } finally {
      setIsSubmitting(false);
    }
  };

  const modalContent = (
    <div
      className="fixed inset-0 z-[9999] flex items-center justify-center p-4 bg-black/80 backdrop-blur-md"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="quiz-modal-title"
    >
      <div
        className="w-full max-w-lg rounded-[24px] border border-[rgba(255,242,232,0.12)] p-6 shadow-2xl relative max-h-[92vh] overflow-y-auto bg-[#171412]"
        onClick={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          onClick={onClose}
          className="absolute top-5 right-5 text-[#8d837a] hover:text-[#f5f1ec] p-1.5 rounded-full hover:bg-[#2a2420] transition-colors cursor-pointer"
          aria-label="Close quiz simulator"
        >
          <X className="w-4 h-4" />
        </button>

        {/* Header */}
        <div className="flex items-center gap-3 mb-5 pr-8">
          <div className="w-10 h-10 rounded-full bg-[rgba(224,123,83,0.12)] border border-[rgba(224,123,83,0.28)] flex items-center justify-center text-[#e07b53] shrink-0">
            <Award className="w-5 h-5" />
          </div>
          <div className="min-w-0">
            <h3 id="quiz-modal-title" className="font-serif text-2xl text-[#f5f1ec] leading-tight">
              Adaptive feedback
            </h3>
            <p className="text-xs text-[#8d837a] truncate">
              Milestone: <span className="text-[#e09a7c] font-medium">{step.skill_name}</span>
            </p>
          </div>
        </div>

        {!feedbackResult ? (
          <div className="space-y-4">
            <p className="text-xs text-[#b4aba2] leading-relaxed">
              Simulate a quiz score to watch Skillo adapt your remaining DAG roadmap in real time.
            </p>

            {/* Quick Scenario Cards */}
            <div className="space-y-2.5">
              <button
                type="button"
                onClick={() => handleScoreSubmit(40)}
                disabled={isSubmitting}
                className="w-full text-left p-3.5 rounded-2xl bg-[rgba(224,161,83,0.08)] border border-[rgba(224,161,83,0.28)] hover:border-[rgba(224,161,83,0.55)] transition-colors flex items-start gap-3 cursor-pointer"
              >
                <AlertTriangle className="w-4 h-4 text-[#e0a153] mt-0.5 shrink-0" />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-[#f0cfa0]">Score 40% · Needs refresher</span>
                    <span className="font-mono text-[10px] text-[#e0a153]">&lt; 50%</span>
                  </div>
                  <p className="text-[11px] text-[#b4aba2] mt-1">
                    Inserts a remedial refresher step before advancing downstream.
                  </p>
                </div>
              </button>

              <button
                type="button"
                onClick={() => handleScoreSubmit(75)}
                disabled={isSubmitting}
                className="w-full text-left p-3.5 rounded-2xl bg-[rgba(111,184,138,0.08)] border border-[rgba(111,184,138,0.28)] hover:border-[rgba(111,184,138,0.55)] transition-colors flex items-start gap-3 cursor-pointer"
              >
                <CheckCircle className="w-4 h-4 text-[#6fb88a] mt-0.5 shrink-0" />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-[#b8e6c6]">Score 75% · Standard pass</span>
                    <span className="font-mono text-[10px] text-[#6fb88a]">50–89%</span>
                  </div>
                  <p className="text-[11px] text-[#b4aba2] mt-1">
                    Marks the milestone complete and activates the next prerequisite step.
                  </p>
                </div>
              </button>

              <button
                type="button"
                onClick={() => handleScoreSubmit(95)}
                disabled={isSubmitting}
                className="w-full text-left p-3.5 rounded-2xl bg-[rgba(224,123,83,0.09)] border border-[rgba(224,123,83,0.3)] hover:border-[rgba(224,123,83,0.6)] transition-colors flex items-start gap-3 cursor-pointer"
              >
                <Flame className="w-4 h-4 text-[#e07b53] mt-0.5 shrink-0" />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-[#f5bfa6]">Score 95% · Fast-track mastery</span>
                    <span className="font-mono text-[10px] text-[#e07b53]">&ge; 90%</span>
                  </div>
                  <p className="text-[11px] text-[#b4aba2] mt-1">
                    Completes this skill and flags downstream dependent topics as fast-track candidates.
                  </p>
                </div>
              </button>
            </div>

            {/* Custom Score Slider */}
            <div className="p-4 rounded-2xl bg-[#12100e] border border-[rgba(255,242,232,0.08)] space-y-3">
              <div className="flex items-center justify-between text-xs">
                <span className="text-[#cfc7bd]">Custom score</span>
                <span className="font-mono font-semibold text-[#e07b53] text-sm">
                  {selectedScore}%
                </span>
              </div>
              <input
                type="range"
                min="0"
                max="100"
                step="5"
                value={selectedScore}
                onChange={(e) => setSelectedScore(Number(e.target.value))}
                aria-label="Custom quiz score percentage"
                className="w-full h-1.5 bg-[#2a2420] rounded-lg appearance-none cursor-pointer accent-[#e07b53]"
              />
              <button
                type="button"
                onClick={() => handleScoreSubmit(selectedScore)}
                disabled={isSubmitting}
                className="btn-white-pill w-full py-2 text-xs cursor-pointer disabled:opacity-50"
              >
                {isSubmitting ? 'Applying signal…' : `Submit score (${selectedScore}%)`}
              </button>
            </div>

            {/* Footer Actions */}
            <div className="flex items-center justify-between pt-2 border-t border-[rgba(255,242,232,0.08)]">
              <button
                type="button"
                onClick={handleMarkComplete}
                disabled={isSubmitting}
                className="text-xs text-[#e09a7c] hover:text-[#e8ae95] font-medium cursor-pointer"
              >
                Mark complete without quiz →
              </button>
              <button
                type="button"
                onClick={onClose}
                className="px-4 py-1.5 rounded-full bg-[#241f1b] hover:bg-[#2e2823] text-[#cfc7bd] text-xs font-medium cursor-pointer transition-colors"
              >
                Cancel
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-4 py-1">
            <div
              className={`p-4 rounded-2xl border ${
                feedbackResult.adaptation_applied === 'remedial_insertion'
                  ? 'bg-[rgba(224,161,83,0.1)] border-[rgba(224,161,83,0.35)] text-[#f0cfa0]'
                  : feedbackResult.adaptation_applied === 'fast_track'
                  ? 'bg-[rgba(224,123,83,0.1)] border-[rgba(224,123,83,0.35)] text-[#f5bfa6]'
                  : 'bg-[rgba(111,184,138,0.1)] border-[rgba(111,184,138,0.35)] text-[#b8e6c6]'
              }`}
            >
              <div className="flex items-center gap-2 font-semibold text-sm mb-1">
                {feedbackResult.adaptation_applied === 'remedial_insertion' && (
                  <AlertTriangle className="w-4 h-4 text-[#e0a153]" />
                )}
                {feedbackResult.adaptation_applied === 'fast_track' && (
                  <Flame className="w-4 h-4 text-[#e07b53]" />
                )}
                {feedbackResult.adaptation_applied === 'step_completed' && (
                  <CheckCircle className="w-4 h-4 text-[#6fb88a]" />
                )}
                <span>Roadmap updated</span>
              </div>
              <p className="text-xs opacity-90 leading-relaxed">{feedbackResult.message}</p>
            </div>

            <button
              type="button"
              onClick={() => {
                setFeedbackResult(null);
                onClose();
              }}
              className="btn-white-pill w-full py-2.5 text-xs flex items-center justify-center gap-1.5 cursor-pointer"
            >
              <span>View updated roadmap</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        )}
      </div>
    </div>
  );

  return createPortal(modalContent, document.body);
}
