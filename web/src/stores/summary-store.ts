import { create } from 'zustand';
import type { Summary } from '@/types/api';

type SummaryStore = {
    summary: Summary | null;
    // Newest slot on the page when the summary arrived: its last
    // `recent` slots end about there.
    asOf: number | null;
    setSummary: (summary: Summary, asOf: number | null) => void;
};

const useSummaryStore = create<SummaryStore>((set) => ({
    summary: null,
    asOf: null,
    setSummary: (summary, asOf) => set({ summary, asOf }),
}));

export const useSummary = () => useSummaryStore((s) => s.summary);
export const useSetSummary = () => useSummaryStore((s) => s.setSummary);
export const useSummaryAsOf = () => useSummaryStore((s) => s.asOf);
