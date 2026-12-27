'use client';

import React, { useState, useEffect } from 'react';
import { Sparkles, ArrowRight, ArrowLeft, CheckCircle, Search, Layers, AlertCircle } from 'lucide-react';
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

export default function GoalInput({ onComplete }: GoalInputProps) {
  const [activeStep, setActiveStep] = useState<number>(0);
  const [goalText, setGoalText] = useState('I want to become a backend developer');
  const [allSkills, setAllSkills] = useState<Skill[]>([]);
  const [selectedSkills, setSelectedSkills] = useState<string[]>(['HTML', 'CSS', 'Python (basic)']);
  const [searchQuery, setSearchQuery] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [ambiguousChoices, setAmbiguousChoices] = useState<CandidateRole[] | null>(null);

  useEffect(() => {
    fetchTaxonomy()
      .then((data) => {
        if (data.skills) setAllSkills(data.skills);
      })
      .catch((err) => console.log('Taxonomy load warning:', err));
  }, []);

  const toggleSkill = (skillName: string) => {
    setSelectedSkills((prev) =>
      prev.includes(skillName) ? prev.filter((s) => s !== skillName) : [...prev, skillName]
    );
  };

  const generateForRole = async (targetRoleId: string) => {
    setIsLoading(true);
    setErrorMsg(null);
    setAmbiguousChoices(null);
    try {
      const roadmap = await generateRoadmap({
        target_role_id: targetRoleId,
        current_skills: selectedSkills,
      });
      onComplete(roadmap, goalText.trim(), selectedSkills);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Failed to generate roadmap. Please try again.');
    } finally {
      setIsLoading(false);
    }
  };

  const handleSubmit = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!goalText.trim()) {
      setActiveStep(0);
      return;
    }

    setIsLoading(true);
    setErrorMsg(null);
    setAmbiguousChoices(null);

    try {
      const goalRes = await parseGoal(goalText.trim());

      if (goalRes.status === 'out_of_scope') {
        setErrorMsg(
          'Your goal does not closely match a supported role yet. Try describing a software, AI/ML, frontend, backend, full-stack, or DevOps goal.'
        );
        setActiveStep(0);
        return;
      }

      if (goalRes.status === 'ambiguous' && goalRes.candidate_roles?.length > 1) {
        setAmbiguousChoices(goalRes.candidate_roles);
        setActiveStep(0);
        return;
      }

      if (goalRes.target_role_id) {
        const roadmap = await generateRoadmap({
          target_role_id: goalRes.target_role_id,
          current_skills: selectedSkills,
        });
        onComplete(roadmap, goalText.trim(), selectedSkills);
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
    <div className="max-w-4xl mx-auto pt-10 sm:pt-14 md:pt-18 pb-8 px-4">
      <div className="text-center mb-6 space-y-1">
        <div className="max-w-2xl mx-auto">
          <p className="text-lg sm:text-xl font-semibold text-slate-200 tracking-tight">
            Map your skills.{' '}
            <span className="bg-gradient-to-r from-indigo-300 to-cyan-300 bg-clip-text text-transparent font-bold">
              Chart your path.
            </span>
          </p>
        </div>
      </div>

      <form onSubmit={handleSubmit}>
        <div
          className="glass-card rounded-2xl border border-slate-800/80 shadow-2xl relative overflow-hidden flex flex-col"
          style={{ minHeight: '340px' }}
        >
          <div className="flex-1 p-5 sm:p-6 min-h-0 flex flex-col gap-3">
            {/* Step 0: Career Goal */}
            {activeStep === 0 && (
              <div className="flex flex-col gap-3 h-full animate-in fade-in duration-200 justify-between">
                <div className="flex items-center gap-2.5 text-slate-100 font-bold text-lg">
                  <div className="w-8 h-8 rounded-lg bg-indigo-500/20 text-indigo-400 flex items-center justify-center">
                    <Sparkles className="w-4 h-4 text-indigo-400" />
                  </div>
                  <span>What career goal do you want to reach?</span>
                </div>

                <textarea
                  value={goalText}
                  onChange={(e) => {
                    setGoalText(e.target.value);
                    setErrorMsg(null);
                    setAmbiguousChoices(null);
                  }}
                  className="w-full flex-1 min-h-[140px] bg-slate-900/90 border border-slate-700/80 focus:border-indigo-500 rounded-xl p-4 text-sm text-slate-100 placeholder-slate-500 focus:outline-none transition-colors resize-none leading-relaxed"
                  placeholder="Describe what you want to become or learn (e.g., I want to become an AI engineer building LLM apps)"
                  autoFocus
                />

                {errorMsg && (
                  <div className="flex items-start gap-2 text-xs text-amber-300 bg-amber-950/40 border border-amber-500/30 rounded-xl p-3">
                    <AlertCircle className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
                    <span>{errorMsg}</span>
                  </div>
                )}

                {ambiguousChoices && (
                  <div className="bg-indigo-950/40 border border-indigo-500/30 rounded-xl p-3 space-y-2">
                    <p className="text-xs font-semibold text-indigo-200">
                      Your goal matches multiple roles closely — pick one to continue:
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {ambiguousChoices.map((choice) => (
                        <button
                          key={choice.role_id}
                          type="button"
                          onClick={() => generateForRole(choice.role_id)}
                          disabled={isLoading}
                          className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold cursor-pointer transition-colors"
                        >
                          {choice.name} ({Math.round(choice.score * 100)}%)
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* Step 1: Current Skills */}
            {activeStep === 1 && (
              <div className="flex flex-col gap-3 h-full animate-in fade-in duration-200">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2.5 text-slate-100 font-bold text-lg">
                    <div className="w-8 h-8 rounded-lg bg-indigo-500/20 text-indigo-400 flex items-center justify-center">
                      <Layers className="w-4 h-4" />
                    </div>
                    <span>Select your current skills</span>
                  </div>
                  <span className="text-[11px] text-indigo-400 bg-indigo-500/10 px-2.5 py-0.5 rounded-full font-medium border border-indigo-500/20">
                    {selectedSkills.length} selected
                  </span>
                </div>
                <div className="relative">
                  <Search className="w-3.5 h-3.5 absolute left-3.5 top-2.5 text-slate-500" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Filter skills (e.g., Python, SQL, Docker)..."
                    className="w-full bg-slate-900/90 border border-slate-700 rounded-xl pl-9 pr-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                  />
                </div>
                <div className="flex flex-wrap gap-1.5 overflow-y-auto pr-1 flex-1 max-h-[190px] content-start">
                  {(filteredSkills.length > 0 ? filteredSkills : allSkills).map((skill) => {
                    const isSelected = selectedSkills.includes(skill.name);
                    return (
                      <button
                        key={skill.skill_id}
                        type="button"
                        onClick={() => toggleSkill(skill.name)}
                        className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium transition-all cursor-pointer self-start ${
                          isSelected
                            ? 'bg-indigo-600 text-white shadow-sm shadow-indigo-600/30'
                            : 'bg-slate-800/70 text-slate-300 hover:bg-slate-700 hover:text-white border border-slate-700/60'
                        }`}
                      >
                        {isSelected && <CheckCircle className="w-3 h-3 text-indigo-200" />}
                        {skill.name}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>

          {/* Bottom Strip */}
          <div className="flex items-center justify-between px-5 sm:px-6 py-3 border-t border-slate-800/60 bg-slate-950/30">
            <span className="text-xs text-slate-400 font-medium tracking-wide">
              Step {activeStep + 1} of 2
            </span>

            <div className="flex items-center gap-2">
              <button
                type="submit"
                disabled={isLoading || !goalText.trim()}
                title="Generate Personalized Roadmap"
                className="inline-flex items-center gap-1.5 px-3.5 h-8 rounded-xl bg-gradient-to-r from-indigo-500 to-indigo-600 hover:from-indigo-600 hover:to-indigo-700 text-white text-xs font-semibold shadow-md shadow-indigo-500/25 border border-indigo-400/30 transition-all transform active:scale-95 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
              >
                {isLoading ? (
                  <div className="w-3.5 h-3.5 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                ) : (
                  <Sparkles className="w-3.5 h-3.5 text-indigo-100" />
                )}
                <span>Generate</span>
              </button>
              <button
                type="button"
                onClick={() => setActiveStep((prev) => Math.max(0, prev - 1))}
                disabled={activeStep === 0}
                title="Previous step"
                className="inline-flex items-center justify-center w-8 h-8 rounded-xl bg-slate-800/90 hover:bg-slate-700 text-slate-300 hover:text-white border border-slate-700/80 transition-all transform active:scale-95 disabled:opacity-30 disabled:cursor-not-allowed cursor-pointer"
              >
                <ArrowLeft className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setActiveStep((prev) => Math.min(1, prev + 1))}
                disabled={activeStep === 1}
                title="Next step"
                className="inline-flex items-center justify-center w-8 h-8 rounded-xl bg-indigo-950/60 hover:bg-indigo-900/60 text-indigo-200 hover:text-white border border-indigo-500/40 transition-all transform active:scale-95 disabled:opacity-30 disabled:cursor-not-allowed cursor-pointer"
              >
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>
      </form>
    </div>
  );
}
