// The pages of the app, grouped as in the main menu (M2-11). The menu and the "Tell me" search
// (#276) both use this list, so a page added here is found in both.
import { useParams } from "react-router";
import { useWorkspace } from "../api/hooks";
import type { MessageKey } from "../i18n/messages";

export type NavLinkSpec = [string, MessageKey];
export type NavGroupSpec = { label: MessageKey; links: NavLinkSpec[] };

export function useNavGroups(base: string): NavGroupSpec[] {
  const { slug = "" } = useParams();
  // The client portfolio exists for firm workspaces only (doc 11 §5); the server enforces it.
  const kind = useWorkspace(slug).data?.kind;
  const firm = kind === "FIRM";
  // Personal workspaces get plain-words screens instead of journals and customers (doc 11 §5).
  const personal = kind === "PERSONAL";
  const money: NavGroupSpec = {
    label: "nav.group.money",
    links: [
      [`${base}/personal`, "nav.myOverview"],
      [`${base}/personal/transactions`, "nav.myTransactions"],
      [`${base}/personal/plan`, "nav.myPlan"],
    ],
  };
  const all: NavGroupSpec[] = [
    {
      label: "nav.group.bookkeeping",
      links: [
        [`${base}/entries`, "nav.entries"],
        [`${base}/journal`, "nav.journal"],
        [`${base}/approvals`, "nav.approvals"],
        [`${base}/bank`, "nav.bank"],
        [`${base}/fixed-assets`, "nav.fixedAssets"],
        [`${base}/payroll`, "nav.payroll"],
        [`${base}/fx-differences`, "nav.fxDifferences"],
        [`${base}/import`, "nav.import"],
      ],
    },
    {
      label: "nav.group.parties",
      links: [
        [`${base}/counterparties`, "nav.counterparties"],
        [`${base}/invoices`, "nav.invoices"],
        [`${base}/receivables`, "nav.receivables"],
      ],
    },
    {
      label: "nav.group.planning",
      links: [
        [`${base}/dashboard`, "nav.dashboard"],
        ...(firm
          ? [[`${base}/portfolio`, "nav.portfolio"] as NavLinkSpec]
          : []),
        [`${base}/cash-forecast`, "nav.cashForecast"],
        [`${base}/budgets`, "nav.budgets"],
        [`${base}/assumptions`, "nav.assumptions"],
        [`${base}/projections`, "nav.projections"],
        [`${base}/outlook`, "nav.outlook"],
        [`${base}/scenarios`, "nav.scenarios"],
        [`${base}/sensitivity`, "nav.sensitivity"],
        [`${base}/working-capital`, "nav.workingCapital"],
        [`${base}/kpis`, "nav.kpis"],
        [`${base}/custom-kpis`, "nav.customKpis"],
        [`${base}/goals`, "nav.goals"],
        [`${base}/alerts`, "nav.alerts"],
        [`${base}/commitments`, "nav.commitments"],
      ],
    },
    {
      label: "nav.group.reports",
      links: [
        [`${base}/trial-balance`, "nav.trialBalance"],
        [`${base}/statements`, "nav.statements"],
        [`${base}/ledgers`, "nav.ledgers"],
        [`${base}/report-packs`, "nav.packs"],
        [`${base}/vat`, "nav.vat"],
        [`${base}/vat-judgments`, "nav.vatJudgments"],
        [`${base}/tax-calendar`, "nav.taxCalendar"],
      ],
    },
    {
      label: "nav.group.setup",
      links: [
        [`${base}/accounts`, "nav.accounts"],
        [`${base}/dimensions`, "nav.dimensions"],
        [`${base}/mapping`, "nav.mapping"],
        [`${base}/periods`, "nav.periods"],
        [`${base}/ledger-settings`, "nav.ledgerSettings"],
        [`${base}/tax-rules`, "nav.taxRules"],
        [`${base}/rules`, "nav.rulesSources"],
        [`${base}/engagements`, "nav.engagements"],
        [`${base}/data`, "nav.data"],
      ],
    },
    {
      label: "nav.group.controls",
      links: [[`${base}/integrity`, "nav.integrity"]],
    },
  ];
  const hidden = new Set<string>([
    "nav.group.bookkeeping",
    "nav.group.parties",
  ]);
  return personal ? [money, ...all.filter((g) => !hidden.has(g.label))] : all;
}
