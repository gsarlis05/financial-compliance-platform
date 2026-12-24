// Customers' payments: every issued invoice on credit with what is still owed, a form to record
// what came in, and the invoice's PDF to open, or to share from a phone.
import { type SyntheticEvent, useState } from "react";
import { useBankAccounts } from "../../src/api/hooks";
import { useInvoices } from "../../src/api/invoices";
import {
  FieldError,
  Loading,
  Page,
  ProblemMessage,
} from "../../src/components/common";
import { useI18n } from "../../src/i18n/I18n";
import Decimal from "decimal.js";
import { type Balance, useBalances, useRecordPayment } from "./api";
import { formatAmount, today } from "./format";
import { useText } from "./text";

const left = (b: Balance) => new Decimal(b.open).minus(new Decimal(b.pending));

export function PaymentsPage() {
  const text = useText();
  const balances = useBalances();
  const [all, setAll] = useState(false);
  const rows = (balances.data ?? []).filter((b) => all || b.open !== "0.00");
  return (
    <Page title={text("payments")}>
      <p className="muted">{text("paymentsHelp")}</p>
      <div className="segmented" role="group" aria-label={text("status")}>
        {[false, true].map((value) => (
          <button
            key={String(value)}
            type="button"
            aria-pressed={all === value}
            className={all === value ? "active" : ""}
            onClick={() => setAll(value)}
          >
            {text(value ? "all" : "unpaid")}
          </button>
        ))}
      </div>
      {balances.isPending ? <Loading /> : null}
      <ProblemMessage error={balances.error} />
      {balances.data && !rows.length ? <p>{text("noUnpaid")}</p> : null}
      <ul className="ip-list">
        {rows.map((b) => (
          <InvoiceRow key={b.invoice_id} balance={b} />
        ))}
      </ul>
    </Page>
  );
}

function InvoiceRow({ balance: b }: { balance: Balance }) {
  const text = useText();
  const { locale } = useI18n();
  const [open, setOpen] = useState(false);
  const late = b.open !== "0.00" && b.due_date !== null && b.due_date < today();
  const pdf = useInvoices().pdfUrl(b.invoice_id, locale);
  const pending = b.pending !== "0.00";
  return (
    <li className="ip-row ip-invoice">
      <div>
        <strong>{b.number}</strong> · {b.customer_name}
        <p className={late ? "ip-late" : "muted"}>
          {text("due")} {b.due_date ?? "—"}
          {late ? ` · ${text("overdue")}` : ""}
        </p>
        <p className="muted">
          {text("total")} {formatAmount(b.gross, locale)} · {text("paid")}{" "}
          {formatAmount(b.paid, locale)}
          {pending
            ? ` · ${text("pending")} ${formatAmount(b.pending, locale)}`
            : ""}
        </p>
      </div>
      <div className="ip-owed">
        {b.open === "0.00" ? (
          <span className="badge badge-posted">{text("paidInFull")}</span>
        ) : (
          <>
            <span className="muted">{text("stillOwed")}</span>
            <strong>{formatAmount(b.open, locale)}</strong>
          </>
        )}
      </div>
      <div className="ip-row-actions">
        {left(b).gt(0) && !open ? (
          <button
            type="button"
            className="primary"
            onClick={() => setOpen(true)}
          >
            {text("record")}
          </button>
        ) : null}
        <a className="button" href={pdf} target="_blank" rel="noreferrer">
          {text("pdf")}
        </a>
        <ShareButton url={pdf} name={`${b.number}.pdf`} />
      </div>
      {open ? <PaymentForm balance={b} close={() => setOpen(false)} /> : null}
    </li>
  );
}

/** Opens the phone's own share sheet (mail, messages…) with the PDF; hidden where unsupported. */
function ShareButton({ url, name }: { url: string; name: string }) {
  const text = useText();
  const [error, setError] = useState<unknown>(null);
  const probe = new File([], name, { type: "application/pdf" });
  const can = "canShare" in navigator && navigator.canShare({ files: [probe] });
  if (!can) {
    return null;
  }
  const share = async () => {
    setError(null);
    try {
      const response = await fetch(url, { credentials: "same-origin" });
      if (!response.ok) {
        throw new Error(response.statusText);
      }
      const file = new File([await response.blob()], name, {
        type: "application/pdf",
      });
      await navigator.share({ files: [file], title: name });
    } catch (problem) {
      // Closing the share sheet is not an error.
      if (!(problem instanceof DOMException && problem.name === "AbortError")) {
        setError(problem);
      }
    }
  };
  return (
    <>
      <button type="button" onClick={() => void share()}>
        {text("share")}
      </button>
      <ProblemMessage error={error} />
    </>
  );
}

function PaymentForm({
  balance,
  close,
}: {
  balance: Balance;
  close: () => void;
}) {
  const text = useText();
  const banks = useBankAccounts();
  const save = useRecordPayment();
  const [amount, setAmount] = useState(left(balance).toFixed(2));
  const [paidOn, setPaidOn] = useState(today());
  const [chosen, setChosen] = useState("");
  const active = (banks.data ?? []).filter((b) => b.status === "ACTIVE");
  const bank = chosen || (active[0]?.id ?? "");
  const submit = (event: SyntheticEvent) => {
    event.preventDefault();
    save.mutate(
      {
        invoiceId: balance.invoice_id,
        bank_account_id: bank,
        paid_on: paidOn,
        amount: amount.trim().replace(",", "."),
      },
      { onSuccess: close },
    );
  };
  if (banks.data && !active.length) {
    return <p role="alert">{text("noBank")}</p>;
  }
  return (
    <form className="ip-form ip-inline" onSubmit={submit}>
      <label>
        {text("amount")}
        <input
          inputMode="decimal"
          value={amount}
          required
          onChange={(e) => setAmount(e.target.value)}
        />
        <FieldError error={save.error} field="amount" />
      </label>
      <label>
        {text("paidOn")}
        <input
          type="date"
          value={paidOn}
          max={today()}
          required
          onChange={(e) => setPaidOn(e.target.value)}
        />
        <FieldError error={save.error} field="paid_on" />
      </label>
      <label>
        {text("into")}
        <select value={bank} onChange={(e) => setChosen(e.target.value)}>
          {active.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </select>
      </label>
      <ProblemMessage error={save.error} />
      <div className="ip-row-actions">
        <button
          type="submit"
          className="primary"
          disabled={save.isPending || !bank}
        >
          {text("save")}
        </button>
        <button type="button" onClick={close}>
          {text("cancel")}
        </button>
      </div>
    </form>
  );
}
