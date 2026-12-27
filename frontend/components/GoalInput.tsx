'use client';

import React, { useState, useEffect, useRef } from 'react';
import {
  Search,
  Check,
  AlertCircle,
  Compass,
  Layers,
  Sparkles,
  BookOpen,
  GitBranch,
  Award,
  ArrowRight,
  SlidersHorizontal,
} from 'lucide-react';
import {
  Skill,
  CandidateRole,
  RoadmapData,
  fetchTaxonomy,
  parseGoal,
  generateRoadmap,
} from '../lib/api';

interface GoalInputProps {
  onComplete: (data: RoadmapData, goalText: string, currentSkills: string[]) => void;
}

const QUICK_GOALS = [
  { label: 'Backend Engineer', prompt: 'I want to become a backend developer building APIs and databases' },
  { label: 'Frontend Engineer', prompt: 'I want to become a frontend engineer with React and Next.js' },
  { label: 'Full Stack', prompt: 'I want to become a full stack developer building end-to-end apps' },
  { label: 'AI Engineer', prompt: 'I want to become an AI engineer building LLMs and RAG systems' },
  { label: 'ML Engineer', prompt: 'I want to become a machine learning engineer training deep learning models' },
  { label: 'DevOps / Cloud', prompt: 'I want to become a devops engineer managing Docker, Kubernetes and CI/CD' },
];

export default function GoalInput({ onComplete }: GoalInputProps) {
  const [goalText, setGoalText] = useState('');
  const [activeChip, setActiveChip] = useState<string>('Backend Engineer');
  const [allSkills, setAllSkills] = useState<Skill[]>([]);
  const [selectedSkills, setSelectedSkills] = useState<string[]>(['HTML', 'CSS', 'Python (basic)']);
  const [searchQuery, setSearchQuery] = useState('');
  const [showSkillsPanel, setShowSkillsPanel] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [ambiguousChoices, setAmbiguousChoices] = useState<CandidateRole[] | null>(null);
  const goalInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    fetchTaxonomy()
      .then((data) => {
        if (data.skills) setAllSkills(data.skills);
      })
      .catch((err) => console.log('Taxonomy load warning:', err));
  }, []);

  // Support Ctrl/Cmd + K shortcut to focus the goal search bar (mirrors reference UI)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        goalInputRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const toggleSkill = (skillName: string) => {
    setSelectedSkills((prev) =>
      prev.includes(skillName) ? prev.filter((s) => s !== skillName) : [...prev, skillName]
    );
  };

  const generateForRole = async (targetRoleId: string, usedGoal: string) => {
    setIsLoading(true);
    setErrorMsg(null);
    setAmbiguousChoices(null);
    try {
      const roadmap = await generateRoadmap({
        target_role_id: targetRoleId,
        current_skills: selectedSkills,
      });
      onComplete(roadmap, usedGoal, selectedSkills);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Failed to generate roadmap. Please try again.');
    } finally {
      setIsLoading(false);
    }
  };

  const handleSubmit = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const effectiveGoal =
      goalText.trim() ||
      QUICK_GOALS.find((g) => g.label === activeChip)?.prompt ||
      'I want to become a backend developer';

    setIsLoading(true);
    setErrorMsg(null);
    setAmbiguousChoices(null);

    try {
      const goalRes = await parseGoal(effectiveGoal);

      if (goalRes.status === 'out_of_scope') {
        setErrorMsg(
          'Your goal does not closely match a supported role yet. Try describing a backend, frontend, full-stack, AI, ML, or DevOps goal.'
        );
        return;
      }

      if (goalRes.status === 'ambiguous' && goalRes.candidate_roles?.length > 1) {
        setAmbiguousChoices(goalRes.candidate_roles);
        return;
      }

      if (goalRes.target_role_id) {
        const roadmap = await generateRoadmap({
          target_role_id: goalRes.target_role_id,
          current_skills: selectedSkills,
        });
        onComplete(roadmap, effectiveGoal, selectedSkills);
      } else {
        setErrorMsg('Could not match a role from your goal. Please try rephrasing.');
      }
    } catch (err: any) {
      console.error('Roadmap generation error:', err);
      setErrorMsg(err?.message || 'Unable to reach the Skillo backend. Please try again.');
    } finally {
      setIsLoading(false);
    }
  };

  const filteredSkills = allSkills.filter((s) =>
    s.name.toLowerCase().includes(searchQuery.toLowerCase())
  );

  return (
    <div className="w-full">
      {/* ==================== HERO SECTION ==================== */}
      <section className="max-w-5xl mx-auto px-4 sm:px-6 min-h-[calc(100svh-40px)] flex flex-col justify-center pt-4 pb-12 text-center">
        <div>
        {/* Eyebrow Pill */}
        <div className="inline-flex items-center gap-2 eyebrow-pill rounded-full px-4 py-1 text-[11px] sm:text-xs font-medium tracking-wide mb-5">
          <span>Semantic AI · Prerequisite DAGs · Zero accounts</span>
        </div>

        {/* Editorial Serif Headline */}
        <h1 className="font-serif text-[44px] sm:text-[62px] md:text-[72px] font-normal leading-[1.03] tracking-[-0.02em] text-[#f5f1ec] mb-7">
          Hello, what do you
          <br />
          want to <span className="italic text-[#e07b53]">learn?</span>
        </h1>

        {/* Search / Goal Pill Form */}
        <form onSubmit={handleSubmit} className="max-w-[820px] mx-auto">
          <div className="relative flex items-center bg-[#181512]/90 border border-[rgba(255,242,232,0.12)] focus-within:border-[rgba(224,123,83,0.55)] rounded-full px-4 sm:px-5 py-2.5 sm:py-3 shadow-card transition-colors">
            <Search className="w-4 h-4 sm:w-[18px] sm:h-[18px] text-[#8d837a] shrink-0 mr-3" />
            <input
              ref={goalInputRef}
              type="text"
              value={goalText}
              onChange={(e) => {
                setGoalText(e.target.value);
                setErrorMsg(null);
                setAmbiguousChoices(null);
              }}
              placeholder="Describe your goal (e.g., build LLM apps, backend APIs, DevOps)..."
              aria-label="Describe your career learning goal"
              className="w-full bg-transparent text-sm sm:text-[15px] text-[#f5f1ec] placeholder-[#8d837a] focus:outline-none pr-3"
            />
            <kbd className="hidden sm:inline-flex items-center px-2 py-0.5 rounded-md bg-[#231f1b] border border-[rgba(255,242,232,0.1)] font-mono text-[10px] text-[#8d837a] mr-2 shrink-0">
              Ctrl K
            </kbd>
            <button
              type="submit"
              disabled={isLoading}
              className="btn-white-pill inline-flex items-center gap-1.5 px-4 py-1.5 text-xs sm:text-[13px] cursor-pointer shrink-0 disabled:opacity-50"
            >
              {isLoading ? (
                <span className="w-3.5 h-3.5 border-2 border-[#12100e]/30 border-t-[#12100e] rounded-full animate-spin" />
              ) : (
                <>
                  <span>Generate</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </>
              )}
            </button>
          </div>

          {/* Quick Career Track Pills (single row on desktop, wraps on mobile) */}
          <div className="flex flex-wrap sm:flex-nowrap items-center justify-center gap-2 mt-5">
            {QUICK_GOALS.map((item) => {
              const isActive = activeChip === item.label && !goalText.trim();
              return (
                <button
                  key={item.label}
                  type="button"
                  onClick={() => {
                    setActiveChip(item.label);
                    setGoalText(item.prompt);
                    setErrorMsg(null);
                    setAmbiguousChoices(null);
                  }}
                  className={`px-3.5 py-1.5 rounded-full text-xs sm:text-[13px] font-medium whitespace-nowrap transition-all cursor-pointer border ${
                    isActive
                      ? 'bg-[#e07b53] border-[#e07b53] text-[#12100e] shadow-pill'
                      : 'bg-[#1a1613]/85 border-[rgba(255,242,232,0.1)] text-[#cfc7bd] hover:text-[#f5f1ec] hover:border-[rgba(255,242,232,0.22)]'
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>

          {/* Error / Ambiguous Role Disambiguation Feedback */}
          {errorMsg && (
            <div
              role="alert"
              className="mt-5 text-left flex items-start gap-2.5 text-xs sm:text-[13px] text-[#e8c58b] bg-[rgba(224,161,83,0.08)] border border-[rgba(224,161,83,0.28)] rounded-2xl p-3.5"
            >
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-[#e0a153]" />
              <span>{errorMsg}</span>
            </div>
          )}

          {ambiguousChoices && (
            <div className="mt-5 text-left bg-[rgba(224,123,83,0.08)] border border-[rgba(224,123,83,0.3)] rounded-2xl p-4 space-y-2.5">
              <p className="text-xs sm:text-[13px] font-medium text-[#f5f1ec]">
                Your goal closely matches multiple tracks — pick one to continue:
              </p>
              <div className="flex flex-wrap gap-2">
                {ambiguousChoices.map((choice) => (
                  <button
                    key={choice.role_id}
                    type="button"
                    onClick={() => generateForRole(choice.role_id, goalText.trim())}
                    disabled={isLoading}
                    className="px-3.5 py-1.5 rounded-full bg-[#e07b53] hover:bg-[#e88e6a] text-[#12100e] text-xs font-semibold cursor-pointer transition-colors"
                  >
                    {choice.name} · {Math.round(choice.score * 100)}%
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Collapsible Current Skills Selector */}
          <div className="mt-5">
            <button
              type="button"
              onClick={() => setShowSkillsPanel((prev) => !prev)}
              className="inline-flex items-center gap-2 text-xs sm:text-[13px] text-[#b4aba2] hover:text-[#f5f1ec] transition-colors cursor-pointer"
            >
              <SlidersHorizontal className="w-3.5 h-3.5 text-[#e07b53]" />
              <span>
                Customize current skills{' '}
                <span className="font-mono text-[#e07b53]">({selectedSkills.length} selected)</span>
              </span>
            </button>

            {showSkillsPanel && (
              <div className="mt-4 glass-card rounded-[20px] p-4 sm:p-5 text-left space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
                  <div className="flex items-center gap-2 text-sm font-medium text-[#f5f1ec]">
                    <Layers className="w-4 h-4 text-[#e07b53]" />
                    <span>Mark skills you already know</span>
                  </div>
                  <div className="relative sm:w-64">
                    <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-[#8d837a]" />
                    <input
                      type="text"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Filter skills..."
                      aria-label="Filter skills"
                      className="w-full bg-[#12100e] border border-[rgba(255,242,232,0.1)] focus:border-[rgba(224,123,83,0.5)] rounded-full pl-8 pr-3 py-1.5 text-xs text-[#f5f1ec] placeholder-[#8d837a] focus:outline-none"
                    />
                  </div>
                </div>

                <div className="flex flex-wrap gap-1.5 max-h-48 overflow-y-auto pr-1">
                  {(filteredSkills.length > 0 ? filteredSkills : allSkills).map((skill) => {
                    const isSelected = selectedSkills.includes(skill.name);
                    return (
                      <button
                        key={skill.skill_id}
                        type="button"
                        onClick={() => toggleSkill(skill.name)}
                        className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium transition-all cursor-pointer border ${
                          isSelected
                            ? 'bg-[#e07b53] border-[#e07b53] text-[#12100e]'
                            : 'bg-[#1f1b18] border-[rgba(255,242,232,0.09)] text-[#cfc7bd] hover:text-[#f5f1ec] hover:border-[rgba(255,242,232,0.22)]'
                        }`}
                      >
                        {isSelected && <Check className="w-3 h-3" />}
                        {skill.name}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        </form>

        {/* Signature Horizontal Stats Capsule (compact editorial pill) */}
        <div className="mt-8 max-w-2xl mx-auto rounded-[24px] sm:rounded-full bg-[#1a1613]/80 border border-[rgba(255,242,232,0.08)] shadow-card px-5 py-4 sm:px-7 sm:py-3.5 grid grid-cols-1 sm:grid-cols-3 gap-4 sm:gap-0 divide-y sm:divide-y-0 sm:divide-x divide-[rgba(255,242,232,0.08)]">
          <div className="flex items-center justify-center sm:justify-start gap-3 sm:pr-5">
            <div className="w-9 h-9 rounded-full bg-[rgba(224,123,83,0.1)] border border-[rgba(224,123,83,0.22)] flex items-center justify-center text-[#e07b53] shrink-0">
              <Compass className="w-4 h-4" />
            </div>
            <div className="text-left">
              <div className="text-xl font-bold tracking-tight text-[#f5f1ec] leading-tight">6</div>
              <div className="text-[9.5px] font-medium uppercase tracking-[0.12em] text-[#8d837a]">
                Career Tracks
              </div>
            </div>
          </div>

          <div className="flex items-center justify-center gap-3 pt-4 sm:pt-0 sm:px-5">
            <div className="w-9 h-9 rounded-full bg-[rgba(224,123,83,0.1)] border border-[rgba(224,123,83,0.22)] flex items-center justify-center text-[#e07b53] shrink-0">
              <BookOpen className="w-4 h-4" />
            </div>
            <div className="text-left">
              <div className="text-xl font-bold tracking-tight text-[#f5f1ec] leading-tight">36+</div>
              <div className="text-[9.5px] font-medium uppercase tracking-[0.12em] text-[#8d837a]">
                Mapped Skills
              </div>
            </div>
          </div>

          <div className="flex items-center justify-center sm:justify-end gap-3 pt-4 sm:pt-0 sm:pl-5">
            <div className="w-9 h-9 rounded-full bg-[rgba(224,123,83,0.1)] border border-[rgba(224,123,83,0.22)] flex items-center justify-center text-[#e07b53] shrink-0">
              <GitBranch className="w-4 h-4" />
            </div>
            <div className="text-left">
              <div className="text-xl font-bold tracking-tight text-[#f5f1ec] leading-tight">49</div>
              <div className="text-[9.5px] font-medium uppercase tracking-[0.12em] text-[#8d837a]">
                Verified Resources
              </div>
            </div>
          </div>
        </div>
        </div>
      </section>

      {/* ==================== EDITORIAL 3-STEP PROCESS SECTION ==================== */}
      <section className="max-w-5xl mx-auto px-4 sm:px-6 mt-6 py-16 sm:py-20 border-t border-[rgba(255,242,232,0.06)]">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-6 items-end mb-12">
          <div className="md:col-span-7">
            <div className="flex items-center gap-3 text-[11px] font-medium uppercase tracking-[0.16em] text-[#e07b53] mb-4">
              <span className="w-8 h-px bg-[#e07b53]/70" />
              <span>Process</span>
            </div>
            <h2 className="font-serif text-[38px] sm:text-[52px] leading-[1.06] tracking-[-0.02em] text-[#f5f1ec]">
              From goal to <span className="italic text-[#e07b53]">roadmap,</span>
              <br />
              in three steps.
            </h2>
          </div>
          <p className="md:col-span-5 text-sm text-[#b4aba2] leading-relaxed md:pb-2">
            No account setup, no generic checklists. Describe your aspiration and Skillo builds a
            prerequisite-ordered curriculum saved privately on your device.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 divide-y md:divide-y-0 md:divide-x divide-[rgba(255,242,232,0.08)] border-t border-[rgba(255,242,232,0.08)]">
          <div className="pt-7 pb-6 md:pr-8">
            <div className="flex items-center justify-between mb-6">
              <span className="font-mono text-xs text-[#e07b53]/85">01 / 03</span>
              <Sparkles className="w-4 h-4 text-[#8d837a]" />
            </div>
            <h3 className="font-serif text-2xl text-[#f5f1ec] mb-2.5">Describe your goal</h3>
            <p className="text-[13px] text-[#8d837a] leading-relaxed">
              Enter any career goal in plain English. Semantic embeddings resolve your target track
              and surface choices when intent spans multiple roles.
            </p>
          </div>

          <div className="pt-7 pb-6 md:px-8">
            <div className="flex items-center justify-between mb-6">
              <span className="font-mono text-xs text-[#e07b53]/85">02 / 03</span>
              <GitBranch className="w-4 h-4 text-[#8d837a]" />
            </div>
            <h3 className="font-serif text-2xl text-[#f5f1ec] mb-2.5">Map exact skill gaps</h3>
            <p className="text-[13px] text-[#8d837a] leading-relaxed">
              A hybrid matcher compares your existing skills against role prerequisites and orders
              only what you are missing in a cycle-free DAG sequence.
            </p>
          </div>

          <div className="pt-7 pb-6 md:pl-8">
            <div className="flex items-center justify-between mb-6">
              <span className="font-mono text-xs text-[#e07b53]/85">03 / 03</span>
              <Award className="w-4 h-4 text-[#8d837a]" />
            </div>
            <h3 className="font-serif text-2xl text-[#f5f1ec] mb-2.5">Adapt with feedback</h3>
            <p className="text-[13px] text-[#8d837a] leading-relaxed">
              Take quick milestone quizzes to trigger remedial refreshers below 50% or fast-track
              downstream modules at 90% and above.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
