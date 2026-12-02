import { type SyntheticEvent, useState } from "react";
import { Link } from "react-router";
import {
  useCounterparties,
  useCounterpartyMutations,
  usePaymentBehaviour,
  useSetDaysLateOverride,
} from "../api/hooks";
import type {
  Counterparty,
  CounterpartyKind,
  PaymentBehaviour,
} from "../api/types";
import {
  FieldError,
  Loading,
  Page,
  ProblemMessage,
} from "../components/common";
import { useScope } from "../api/hooks";
import { FastTab } from "../components/FastTab";
import { Fact, ListView } from "../components/ListView";
import { useI18n } from "../i18n/I18n";
import type { MessageKey } from "../i18n/messages";

const KINDS: CounterpartyKind[] = [
  "CUSTOMER",
  "SUPPLIER",
  "BOTH",
  "EMPLOYEE",
  "TAX_AUTHORITY",
  "LENDER",
];
const EMPTY = {
  code: "",
  name: "",
  kind: "CUSTOMER" as CounterpartyKind,
  vat_no: "",
  country: "",
  email: "",
  payment_terms_days: 30,
};

function OverrideCell({ row }: { row: PaymentBehaviour }) {
  const { t } = useI18n();
  const save = useSetDaysLateOverride();
  const [value, setValue] = useState(
    row.override === null ? "" : String(row.override),
  );
  const label = `${t("pb.override")} ${row.counterparty_code}`;
  return (
    <form
      className="inline-form"
      onSubmit={(event: SyntheticEvent) => {
        event.preventDefault();
        save.mutate({
          id: row.counterparty_id,
          days: value.trim() === "" ? null : Number(value),
        });
      }}
    >
      <input
        type="number"
        min={-60}
        max={365}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        aria-label={label}
        className="narrow"
      />
      <button type="submit" disabled={save.isPending}>
        {t("pb.save")}
      </button>
      {row.override !== null ? (
        <button
          type="button"
          onClick={() => {
            setValue("");
            save.mutate({ id: row.counterparty_id, days: null });
          }}
        >
          {t("pb.clear")}
        </button>
      ) : null}
      <ProblemMessage error={save.error} />
    </form>
  );
}

function PaymentBehaviourSection() {
  const { t } = useI18n();
  const today = new Date().toISOString().slice(0, 10);
  const rows = usePaymentBehaviour(today);
  return (
    <section aria-labelledby="pb-heading">
      <h2 id="pb-heading">{t("pb.title")}</h2>
      <p className="muted">{t("pb.help")}</p>
      {rows.isPending ? <Loading /> : null}
      <ProblemMessage error={rows.error} />
      {rows.data?.length === 0 ? <p>{t("pb.none")}</p> : null}
      {rows.data?.length ? (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">{t("pb.customer")}</th>
                <th scope="col" className="amount">
                  {t("pb.observed")}
                </th>
                <th scope="col" className="amount">
                  {t("pb.sample")}
                </th>
                <th scope="col">{t("pb.override")}</th>
                <th scope="col" className="amount">
                  {t("pb.used")}
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.data.map((b) => (
                <tr key={b.counterparty_id} title={b.note}>
                  <td>
                    {b.counterparty_code}
                    <div className="muted small">{b.note}</div>
                  </td>
                  <td className="amount">
                    {b.observed_days_late ?? t("pb.notEnough")}
                  </td>
                  <td className="amount">{b.sample}</td>
                  <td>
                    <OverrideCell
                      key={`${b.counterparty_id}-${b.override}`}
                      row={b}
                    />
                  </td>
                  <td className="amount">{b.days_late}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}

export function CounterpartiesPage() {
  const { t } = useI18n();
  const { slug, entityId } = useScope();
  const list = useCounterparties();
  const { create } = useCounterpartyMutations();
  const [form, setForm] = useState(EMPTY);
  const [adding, setAdding] = useState(false);
  const [kind, setKind] = useState("");
  const [opened, setOpened] = useState<string | null>(null);
  const [status, setStatus] = useState("ACTIVE");

  function add(event: SyntheticEvent) {
    event.preventDefault();
    create.mutate(form, {
      onSuccess: () => setForm({ ...EMPTY, kind: form.kind }),
    });
  }
  const kindLabel = (k: CounterpartyKind) => t(`cp.kind.${k}` as MessageKey);
  const rows = (list.data ?? []).filter(
    (c) => (!kind || c.kind === kind) && (!status || c.status === status),
  );

  return (
    <Page
      title={t("cp.title")}
      actions={
        <button
          type="button"
          className="primary"
          aria-expanded={adding}
          onClick={() => setAdding(!adding)}
        >
          {t("lv.new")}
        </button>
      }
    >
      {list.isPending ? <Loading /> : null}
      <ProblemMessage error={list.error} />
      {adding ? (
        <form className="panel form inline" onSubmit={add}>
          <h2>{t("cp.add")}</h2>
          <label>
            {t("cp.code")}
            <input
              value={form.code}
              onChange={(e) => setForm({ ...form, code: e.target.value })}
              required
              maxLength={30}
            />
            <FieldError error={create.error} field="code" />
          </label>
          <label>
            {t("cp.name")}
            <input
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              required
              maxLength={200}
            />
          </label>
          <label>
            {t("cp.kind")}
            <select
              value={form.kind}
              onChange={(e) =>
                setForm({ ...form, kind: e.target.value as CounterpartyKind })
              }
            >
              {KINDS.map((k) => (
                <option key={k} value={k}>
                  {t(`cp.kind.${k}`)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("cp.vat")}
            <input
              value={form.vat_no}
              onChange={(e) => setForm({ ...form, vat_no: e.target.value })}
              maxLength={30}
            />
          </label>
          <label>
            {t("cp.country")}
            <input
              value={form.country}
              onChange={(e) =>
                setForm({ ...form, country: e.target.value.toUpperCase() })
              }
              pattern="[A-Za-z]{2}"
              maxLength={2}
              placeholder="CY"
              aria-describedby="cp-country-help"
            />
            <small id="cp-country-help">{t("cp.countryHelp")}</small>
            <FieldError error={create.error} field="country" />
          </label>
          <label>
            {t("cp.email")}
            <input
              type="email"
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
            />
          </label>
          <label>
            {t("cp.terms")}
            <input
              type="number"
              min={0}
              max={365}
              value={form.payment_terms_days}
              onChange={(e) =>
                setForm({ ...form, payment_terms_days: Number(e.target.value) })
              }
            />
          </label>
          <ProblemMessage error={create.error} />
          <button type="submit" disabled={create.isPending}>
            {t("cp.add")}
          </button>
        </form>
      ) : null}
      {opened ? (
        <CounterpartyCard
          key={opened}
          party={list.data?.find((c) => c.id === opened)}
          onClose={() => setOpened(null)}
        />
      ) : null}
      <ListView<Counterparty>
        label={t("cp.title")}
        onOpen={(c) => setOpened(c.id)}
        rows={rows}
        rowKey={(c) => c.id}
        emptyText={t("cp.none")}
        searchText={(c) => `${c.code} ${c.name} ${c.vat_no} ${c.email}`}
        activeFilters={(kind ? 1 : 0) + (status ? 1 : 0)}
        columns={[
          { key: "code", header: t("cp.code"), cell: (c) => c.code },
          { key: "name", header: t("cp.name"), cell: (c) => c.name },
          { key: "kind", header: t("cp.kind"), cell: (c) => kindLabel(c.kind) },
          { key: "vat", header: t("cp.vat"), cell: (c) => c.vat_no },
          { key: "country", header: t("cp.country"), cell: (c) => c.country },
          {
            key: "terms",
            header: t("cp.terms"),
            amount: true,
            cell: (c) => c.payment_terms_days,
          },
        ]}
        filters={
          <div className="form">
            <label>
              {t("lv.kind")}
              <select value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="">{t("lv.all")}</option>
                {KINDS.map((k) => (
                  <option key={k} value={k}>
                    {kindLabel(k)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {t("lv.status")}
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value)}
              >
                <option value="">{t("lv.all")}</option>
                <option value="ACTIVE">{t("lv.active")}</option>
                <option value="INACTIVE">{t("lv.inactive")}</option>
              </select>
            </label>
          </div>
        }
        details={(c) => (
          <>
            <h2>
              {c.code} · {c.name}
            </h2>
            <dl className="details-facts">
              <Fact label={t("cp.kind")}>{kindLabel(c.kind)}</Fact>
              <Fact label={t("cp.vat")}>{c.vat_no || "—"}</Fact>
              <Fact label={t("cp.country")}>{c.country || "—"}</Fact>
              <Fact label={t("cp.email")}>{c.email || "—"}</Fact>
              <Fact label={t("cp.terms")}>{c.payment_terms_days}</Fact>
              <Fact label={t("lv.status")}>
                {t(c.status === "ACTIVE" ? "lv.active" : "lv.inactive")}
              </Fact>
            </dl>
            <div className="actions">
              <button type="button" onClick={() => setOpened(c.id)}>
                {t("lv.open")}
              </button>
              <Link to={`/w/${slug}/e/${entityId}/receivables`}>
                {t("lv.openItems")}
              </Link>
            </div>
          </>
        )}
      />
      <PaymentBehaviourSection />
    </Page>
  );
}

/** A customer or supplier as a card (#279): sections for general details, invoicing and
 * payments, each showing its key values when closed. The code and kind cannot change. */
function CounterpartyCard({
  party,
  onClose,
}: {
  party: Counterparty | undefined;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const { update } = useCounterpartyMutations();
  const [form, setForm] = useState(() => ({
    name: party?.name ?? "",
    status: party?.status ?? "ACTIVE",
    vat_no: party?.vat_no ?? "",
    country: party?.country ?? "",
    email: party?.email ?? "",
    payment_terms_days: party?.payment_terms_days ?? 30,
  }));
  const [saved, setSaved] = useState(false);
  if (!party) {
    return null;
  }
  const change = (patch: Partial<typeof form>) => {
    setForm({ ...form, ...patch });
    setSaved(false);
  };
  function save(event: SyntheticEvent) {
    event.preventDefault();
    if (!party) {
      return;
    }
    update.mutate(
      { id: party.id, body: form },
      { onSuccess: () => setSaved(true) },
    );
  }
  return (
    <form
      className="panel card-page"
      aria-label={`${party.code} · ${party.name}`}
      onSubmit={save}
    >
      <header className="page-header">
        <h2>
          {party.code} · {form.name}
        </h2>
        <div className="actions">
          <button type="submit" className="primary" disabled={update.isPending}>
            {t("ft.save")}
          </button>
          <button type="button" onClick={onClose}>
            {t("ft.close")}
          </button>
        </div>
      </header>
      <FastTab
        title={t("ft.general")}
        summary={`${t(`cp.kind.${party.kind}` as MessageKey)} · ${t(
          form.status === "ACTIVE" ? "lv.active" : "lv.inactive",
        )}`}
      >
        <div className="card-grid form">
          <label>
            {t("cp.code")}
            <input value={party.code} readOnly />
          </label>
          <label>
            {t("cp.name")}
            <input
              value={form.name}
              required
              maxLength={200}
              onChange={(e) => change({ name: e.target.value })}
            />
          </label>
          <label>
            {t("cp.kind")}
            <input value={t(`cp.kind.${party.kind}` as MessageKey)} readOnly />
          </label>
          <label>
            {t("lv.status")}
            <select
              value={form.status}
              onChange={(e) =>
                change({ status: e.target.value as Counterparty["status"] })
              }
            >
              <option value="ACTIVE">{t("lv.active")}</option>
              <option value="INACTIVE">{t("lv.inactive")}</option>
            </select>
          </label>
        </div>
      </FastTab>
      <FastTab
        title={t("ft.invoicing")}
        summary={[form.vat_no, form.country, form.email]
          .filter(Boolean)
          .join(" · ")}
      >
        <div className="card-grid form">
          <label>
            {t("cp.vat")}
            <input
              value={form.vat_no}
              maxLength={30}
              onChange={(e) => change({ vat_no: e.target.value })}
            />
          </label>
          <label>
            {t("cp.country")}
            <input
              value={form.country}
              maxLength={2}
              pattern="[A-Za-z]{2}"
              placeholder="CY"
              onChange={(e) =>
                change({ country: e.target.value.toUpperCase() })
              }
            />
            <FieldError error={update.error} field="country" />
          </label>
          <label>
            {t("cp.email")}
            <input
              type="email"
              value={form.email}
              onChange={(e) => change({ email: e.target.value })}
            />
          </label>
        </div>
      </FastTab>
      <FastTab
        title={t("ft.payments")}
        summary={`${t("cp.terms")}: ${form.payment_terms_days}`}
      >
        <div className="card-grid form">
          <label>
            {t("cp.terms")}
            <input
              type="number"
              min={0}
              max={365}
              value={form.payment_terms_days}
              onChange={(e) =>
                change({ payment_terms_days: Number(e.target.value) })
              }
            />
          </label>
        </div>
      </FastTab>
      <ProblemMessage error={update.error} />
      <p aria-live="polite" className="muted">
        {saved ? t("ft.saved") : ""}
      </p>
    </form>
  );
}
