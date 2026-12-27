'use client';

import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import {
  X,
  Plus,
  Compass,
  CheckCircle2,
  Trash2,
  HardDrive,
  ChevronRight,
  MessageSquare,
} from 'lucide-react';
import {
  SavedRoadmapEntry,
  listSavedRoadmaps,
  setActiveRoadmap,
  deleteSavedRoadmap,
} from '../lib/localStorage';

interface HistoryDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  activeEntryId: string | null;
  onSelectEntry: (entry: SavedRoadmapEntry) => void;
  onNewRoadmap: () => void;
}

export default function HistoryDrawer({
  isOpen,
  onClose,
  activeEntryId,
  onSelectEntry,
  onNewRoadmap,
}: HistoryDrawerProps) {
  const [mounted, setMounted] = useState(false);
  const [entries, setEntries] = useState<SavedRoadmapEntry[]>([]);

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    if (isOpen) {
      setEntries(listSavedRoadmaps());
    }
  }, [isOpen, activeEntryId]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && isOpen) onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  const handleSelect = (entry: SavedRoadmapEntry) => {
    setActiveRoadmap(entry.id);
    onSelectEntry(entry);
    onClose();
  };

  const handleDelete = (e: React.MouseEvent, id: string, wasActive: boolean) => {
    e.stopPropagation();
    const remaining = deleteSavedRoadmap(id);
    setEntries(remaining);
    if (remaining.length === 0) {
      onNewRoadmap();
    } else if (wasActive) {
      onSelectEntry(remaining[0]);
    }
  };

  if (!mounted) return null;

  const drawerContent = (
    <div
      className={`fixed inset-0 z-50 transition-visibility duration-300 ${
        isOpen ? 'opacity-100 pointer-events-auto' : 'opacity-0 pointer-events-none delay-200'
      }`}
    >
      <div
        onClick={onClose}
        className={`fixed inset-0 bg-black/70 backdrop-blur-sm transition-opacity duration-300 ${
          isOpen ? 'opacity-100' : 'opacity-0'
        }`}
      />

      <aside
        className={`fixed top-0 left-0 bottom-0 w-full sm:w-80 md:w-88 bg-slate-950/95 border-r border-slate-800/90 shadow-2xl z-50 flex flex-col backdrop-blur-2xl transition-transform duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] ${
          isOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {/* Top Header */}
        <div className="p-3.5 sm:p-4 border-b border-slate-800/80 flex items-center justify-between bg-slate-900/50">
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-indigo-600/20 text-indigo-400 flex items-center justify-center font-bold">
              <Compass className="w-4 h-4" />
            </div>
            <div>
              <span className="font-bold text-sm text-white tracking-tight block leading-tight">
                Saved Roadmaps
              </span>
              <span className="text-[10px] text-slate-400 flex items-center gap-1">
                <HardDrive className="w-2.5 h-2.5 text-emerald-400" />
                Stored locally in browser
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors cursor-pointer"
            title="Close"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* New Roadmap Button */}
        <div className="p-3 pb-2">
          <button
            type="button"
            onClick={() => {
              onNewRoadmap();
              onClose();
            }}
            className="w-full py-2 px-3 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-semibold text-xs flex items-center justify-center gap-1.5 shadow-md shadow-indigo-950/30 transition-all cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>New Career Roadmap</span>
          </button>
        </div>

        {/* Recent Roadmaps List */}
        <div className="px-3 pt-1 pb-2">
          <span className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider px-1">
            Recent Paths ({entries.length})
          </span>
        </div>

        <div className="flex-1 overflow-y-auto px-3 pb-4 space-y-1.5 min-h-0">
          {entries.length === 0 ? (
            <div className="py-12 text-center space-y-3 px-3">
              <MessageSquare className="w-8 h-8 text-slate-600 mx-auto" />
              <h4 className="text-xs font-bold text-slate-300">No Saved Roadmaps Yet</h4>
              <p className="text-[11px] text-slate-400 leading-relaxed">
                Your generated roadmaps are saved privately on this device with no account required.
              </p>
            </div>
          ) : (
            entries.map((entry) => {
              const isActive = entry.id === activeEntryId;
              const steps = entry.data.roadmap || [];
              const completed = steps.filter((s) => s.status === 'completed').length;
              const total = steps.length;
              const pct = total > 0 ? Math.round((completed / total) * 100) : 0;
              const formattedDate = new Date(entry.updated_at).toLocaleDateString(undefined, {
                month: 'short',
                day: 'numeric',
              });

              return (
                <div
                  key={entry.id}
                  onClick={() => handleSelect(entry)}
                  className={`group w-full p-2.5 rounded-xl border text-left transition-all cursor-pointer relative flex items-center justify-between gap-2 ${
                    isActive
                      ? 'bg-indigo-950/40 border-indigo-500/50 shadow-md shadow-indigo-950/20'
                      : 'bg-slate-900/40 border-slate-800/80 hover:bg-slate-800/60 hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-center gap-2.5 min-w-0 flex-1">
                    <div
                      className={`w-7 h-7 rounded-lg flex items-center justify-center flex-shrink-0 ${
                        isActive
                          ? 'bg-indigo-500 text-white shadow-sm shadow-indigo-500/30'
                          : 'bg-slate-800 text-slate-400 group-hover:text-slate-200 group-hover:bg-slate-700'
                      }`}
                    >
                      <Compass className="w-3.5 h-3.5" />
                    </div>

                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <span className="font-semibold text-xs text-white truncate block">
                          {entry.data.target_role}
                        </span>
                        {isActive && (
                          <span className="text-[9px] font-bold uppercase tracking-wider px-1.5 py-0.2 rounded bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                            Active
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5 text-[11px] text-slate-400 mt-0.5">
                        <span className="flex items-center gap-1 text-emerald-400">
                          <CheckCircle2 className="w-3 h-3" />
                          {completed}/{total}
                        </span>
                        <span>•</span>
                        <span>{pct}%</span>
                        <span>•</span>
                        <span className="text-slate-500">{formattedDate}</span>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={(e) => handleDelete(e, entry.id, isActive)}
                      title="Delete roadmap"
                      className="opacity-0 group-hover:opacity-100 p-1.5 rounded-lg text-slate-500 hover:text-rose-400 hover:bg-slate-800 transition-all cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                    <ChevronRight className="w-3.5 h-3.5 text-slate-500 group-hover:text-slate-300 transition-colors" />
                  </div>
                </div>
              );
            })
          )}
        </div>
      </aside>
    </div>
  );

  return createPortal(drawerContent, document.body);
}
