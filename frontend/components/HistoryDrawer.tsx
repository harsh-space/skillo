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
      className={`fixed inset-0 z-50 transition-opacity duration-300 ${
        isOpen ? 'opacity-100 pointer-events-auto' : 'opacity-0 pointer-events-none'
      }`}
    >
      <div
        onClick={onClose}
        className="fixed inset-0 bg-black/75 backdrop-blur-sm"
        aria-hidden="true"
      />

      <aside
        aria-label="Saved roadmaps"
        className={`fixed top-0 left-0 bottom-0 w-full sm:w-80 bg-[#14110f]/95 border-r border-[rgba(255,242,232,0.08)] shadow-2xl z-50 flex flex-col backdrop-blur-2xl transition-transform duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] ${
          isOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {/* Header */}
        <div className="p-4 border-b border-[rgba(255,242,232,0.08)] flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-full bg-[rgba(224,123,83,0.12)] border border-[rgba(224,123,83,0.28)] text-[#e07b53] flex items-center justify-center">
              <Compass className="w-4 h-4" />
            </div>
            <div>
              <span className="font-serif text-xl text-[#f5f1ec] block leading-tight">
                Saved paths
              </span>
              <span className="text-[10px] text-[#8d837a] flex items-center gap-1">
                <HardDrive className="w-2.5 h-2.5 text-[#6fb88a]" />
                Stored locally in browser
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-full text-[#8d837a] hover:text-[#f5f1ec] hover:bg-[#2a2420] transition-colors cursor-pointer"
            aria-label="Close saved paths drawer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* New Roadmap CTA */}
        <div className="p-3.5 pb-2">
          <button
            type="button"
            onClick={() => {
              onNewRoadmap();
              onClose();
            }}
            className="btn-white-pill w-full py-2.5 px-4 text-xs flex items-center justify-center gap-1.5 cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>New career roadmap</span>
          </button>
        </div>

        <div className="px-4 pt-2 pb-1.5">
          <span className="text-[10px] font-medium text-[#8d837a] uppercase tracking-[0.14em]">
            Recent paths ({entries.length})
          </span>
        </div>

        <div className="flex-1 overflow-y-auto px-3.5 pb-4 space-y-2 min-h-0">
          {entries.length === 0 ? (
            <div className="py-12 text-center space-y-2.5 px-3">
              <MessageSquare className="w-7 h-7 text-[#4a433d] mx-auto" />
              <h4 className="font-serif text-lg text-[#cfc7bd]">No saved paths yet</h4>
              <p className="text-[11px] text-[#8d837a] leading-relaxed">
                Generated roadmaps are saved privately on this device with no account required.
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
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      handleSelect(entry);
                    }
                  }}
                  className={`group w-full p-3 rounded-2xl border text-left transition-all cursor-pointer flex items-center justify-between gap-2 ${
                    isActive
                      ? 'bg-[rgba(224,123,83,0.1)] border-[rgba(224,123,83,0.4)]'
                      : 'bg-[#1a1613]/70 border-[rgba(255,242,232,0.07)] hover:bg-[#221d19] hover:border-[rgba(255,242,232,0.16)]'
                  }`}
                >
                  <div className="flex items-center gap-2.5 min-w-0 flex-1">
                    <div
                      className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 ${
                        isActive
                          ? 'bg-[#e07b53] text-[#12100e]'
                          : 'bg-[#241f1b] text-[#b4aba2] group-hover:text-[#f5f1ec]'
                      }`}
                    >
                      <Compass className="w-3.5 h-3.5" />
                    </div>

                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-1.5">
                        <span className="font-medium text-xs text-[#f5f1ec] truncate block">
                          {entry.data.target_role}
                        </span>
                        {isActive && (
                          <span className="text-[9px] font-mono uppercase tracking-wider px-1.5 py-0.5 rounded-full bg-[rgba(224,123,83,0.18)] text-[#e09a7c]">
                            Active
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5 text-[11px] text-[#8d837a] mt-0.5 font-mono">
                        <span className="inline-flex items-center gap-1 text-[#6fb88a]">
                          <CheckCircle2 className="w-3 h-3" />
                          {completed}/{total}
                        </span>
                        <span>·</span>
                        <span>{pct}%</span>
                        <span>·</span>
                        <span>{formattedDate}</span>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-0.5">
                    <button
                      type="button"
                      onClick={(e) => handleDelete(e, entry.id, isActive)}
                      title="Delete roadmap"
                      aria-label={`Delete ${entry.data.target_role} roadmap`}
                      className="opacity-0 group-hover:opacity-100 focus:opacity-100 p-1.5 rounded-full text-[#8d837a] hover:text-[#d96b6b] hover:bg-[#2a2420] transition-all cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                    <ChevronRight className="w-3.5 h-3.5 text-[#6e655d] group-hover:text-[#cfc7bd]" />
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
