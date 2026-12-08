// Judgment records (M9-4, #317): a person's decision on VAT lines the box rules cannot map,
// prepared by one person and approved by another (self-approved only in a one-person workspace).
// An approved judgment never changes; a new one supersedes it.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { useScope } from "./hooks";

export type LineKind = "OUTPUT_VAT" | "INPUT_VAT" | "NET_SALE" | "NET_PURCHASE";

export interface JudgmentSource {
  title: string;
  publisher: string;
  url: string;
  locator: string;
}

export interface Judgment {
  id: string;
  number: string;
  question: string;
  decision: string;
  rationale: string;
  sources: JudgmentSource[];
  evidence: string;
  uncertain: boolean;
  category: string;
  line_kind: LineKind;
  applies_from: string;
  applies_to: string | null;
  entries: string[];
  outcome: "MAPPED" | "EXCLUDED";
  boxes: string[];
  supersedes: string | null;
  superseded_by: string | null;
  status: "PROPOSED" | "APPROVED" | "REJECTED" | "SUPERSEDED";
  created_by_id: string;
  created_at: string;
  decided_by_id: string | null;
  decided_at: string | null;
  decision_note: string;
  self_approved: boolean;
  superseded_at: string | null;
}

export interface JudgmentInput {
  question: string;
  decision: string;
  rationale: string;
  sources: JudgmentSource[];
  evidence: string;
  uncertain: boolean;
  category: string;
  line_kind: LineKind;
  applies_from: string;
  applies_to: string | null;
  entries: string[];
  outcome: "MAPPED" | "EXCLUDED";
  boxes: string[];
  supersedes: string | null;
}

export function useJudgments() {
  const { base, entityId } = useScope();
  return useQuery({
    queryKey: ["vat-judgments", entityId],
    queryFn: () => api<Judgment[]>(`${base}/vat-judgments`),
  });
}

export function useJudgmentActions() {
  const { base } = useScope();
  const client = useQueryClient();
  const done = () => client.invalidateQueries({ queryKey: ["vat-judgments"] });
  return {
    prepare: useMutation({
      mutationFn: (body: JudgmentInput) =>
        api<Judgment>(`${base}/vat-judgments`, {
          method: "POST",
          body,
        }),
      onSuccess: done,
    }),
    decide: useMutation({
      mutationFn: ({
        id,
        what,
        note,
      }: {
        id: string;
        what: "approve" | "reject";
        note: string;
      }) =>
        api<Judgment>(`${base}/vat-judgments/${id}/${what}`, {
          method: "POST",
          body: { note },
        }),
      onSuccess: done,
    }),
  };
}
