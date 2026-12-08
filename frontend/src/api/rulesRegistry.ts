// The rule registry (M9-1, #314): every rule version with its content hash, sources and review
// status, the source library with its gaps, and this workspace's professional verifications.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import { useScope } from "./hooks";
import type { ReviewStatus } from "./reviews";

export interface RuleCitation {
  source: string;
  title: string;
  locator: string;
  note: string;
}

export type VersionGap = "NO_SOURCE" | "NO_LOCATOR";
export type SourceGap = "NO_LINK" | "NO_PUBLISHER" | "NO_RETRIEVAL_DATE";

export interface RuleVersion {
  pack: string;
  pack_title: string;
  pack_title_el: string;
  version: string;
  effective_from: string | null;
  effective_to: string | null;
  content_hash: string;
  review_status: ReviewStatus;
  review_note: string;
  verified_here: boolean;
  citations: RuleCitation[];
  gaps: VersionGap[];
}

export interface RuleSource {
  id: string;
  publisher: string;
  title: string;
  language: string;
  url: string;
  retrieved_on: string | null;
  document_sha256: string;
  note: string;
  cited_by: string[];
  gaps: SourceGap[];
}

export interface Verification {
  id: string;
  pack: string;
  versions: string[];
  outcome: "VERIFIED" | "WITHDRAWN";
  professional: string;
  qualification: string;
  verified_on: string;
  scope: string;
  reference: string;
  recorded_by: string;
  recorded_at: string;
}

export type VerificationInput = Omit<
  Verification,
  "id" | "recorded_by" | "recorded_at"
>;

export function useRuleRegistry() {
  const { base, entityId } = useScope();
  const client = useQueryClient();
  const registry = useQuery({
    queryKey: ["rules", entityId],
    queryFn: () =>
      api<{ versions: RuleVersion[]; sources: RuleSource[] }>(`${base}/rules`),
  });
  const verifications = useQuery({
    queryKey: ["rules", entityId, "verifications"],
    queryFn: () => api<Verification[]>(`${base}/rules/verifications`),
  });
  const record = useMutation({
    mutationFn: (body: VerificationInput) =>
      api<Verification>(`${base}/rules/verifications`, {
        method: "POST",
        body,
      }),
    onSuccess: () =>
      client.invalidateQueries({ queryKey: ["rules", entityId] }),
  });
  return { registry, verifications, record };
}
