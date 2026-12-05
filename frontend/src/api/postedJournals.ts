// Posted journals (#289): one row per batch sent from a journal tab, other entries one row each.
import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import { useScope } from "./hooks";
import type { Amount, JournalEntry } from "./types";

export interface PostedJournal {
  key: string;
  no: number;
  created_at: string;
  user: string;
  journal: string;
  journal_name: string;
  entries: number;
  posted: number;
  waiting: number;
  sent_back: number;
  source_code: string; // PURCHASES, SALES, BANK, GENJNL, SPLIT, IMPORT, SYSTEM… (#291)
  first_entry: string;
  last_entry: string;
  first_entry_id: string | null;
  last_entry_id: string | null;
  total: Amount;
}

export interface PostedJournalDetail extends PostedJournal {
  items: JournalEntry[];
}

export function usePostedJournals() {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["posted-journals", entityId],
    queryFn: () => api<PostedJournal[]>(`${base}/posted-journals`),
  });
}

export function usePostedJournal(key: string) {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["posted-journals", entityId, key],
    queryFn: () => api<PostedJournalDetail>(`${base}/posted-journals/${key}`),
    enabled: !!key,
  });
}
