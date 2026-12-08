// Payslips by e-mail (#306): the run's employees with their address and the last e-mail sent;
// the user chooses whom, then confirms the send on a second step that names every address.
// Only for a posted run; the server refuses a send that is not confirmed.
import { useState } from "react";
import { type PayRun, usePayslipEmails } from "../api/payroll";
import { Loading, ProblemMessage } from "../components/common";
import { useI18n } from "../i18n/I18n";

export function PayslipEmails({ run }: { run: PayRun }) {
  const { t, locale } = useI18n();
  const ready = run.live && run.entry_status === "POSTED";
  const { recipients, send } = usePayslipEmails(run.id, ready);
  const [chosen, setChosen] = useState<string[]>([]);
  const [confirming, setConfirming] = useState(false);
  if (!ready) return null;
  if (recipients.isPending) return <Loading />;
  if (recipients.error) return <ProblemMessage error={recipients.error} />;
  const list = recipients.data;
  const reachable = list.filter((r) => r.email);
  const picked = list.filter((r) => chosen.includes(r.employee_id));
  const toggle = (id: string, on: boolean) =>
    setChosen(on ? [...chosen, id] : chosen.filter((c) => c !== id));
  const submit = () =>
    send.mutate(
      { employee_ids: chosen, lang: locale, confirm: true },
      {
        onSuccess: () => {
          setChosen([]);
          setConfirming(false);
        },
      },
    );
  return (
    <section aria-labelledby={`pay-email-${run.id}`}>
      <h3 id={`pay-email-${run.id}`}>{t("pay.emailPayslips")}</h3>
      <p className="muted">{t("pay.emailHint")}</p>
      <table className="dense">
        <tbody>
          {list.map((r) => (
            <tr key={r.employee_id}>
              <td>
                <input
                  type="checkbox"
                  aria-label={`${r.employee_code} ${r.employee_name}`}
                  disabled={!r.email || confirming}
                  checked={chosen.includes(r.employee_id)}
                  onChange={(e) => toggle(r.employee_id, e.target.checked)}
                />
              </td>
              <td>
                {r.employee_code} · {r.employee_name}
              </td>
              <td>{r.email || t("pay.noEmail")}</td>
              <td className="muted">
                {r.last
                  ? t(
                      r.last.status === "SENT"
                        ? "pay.emailSent"
                        : "pay.emailFailed",
                    )
                      .replace(
                        "{when}",
                        r.last.sent_at.slice(0, 16).replace("T", " "),
                      )
                      .replace("{error}", r.last.error)
                  : ""}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <ProblemMessage error={send.error} />
      {confirming ? (
        <div role="alertdialog" aria-labelledby={`pay-confirm-${run.id}`}>
          <p id={`pay-confirm-${run.id}`}>
            <strong>
              {t("pay.emailConfirm").replace("{n}", String(picked.length))}
            </strong>
          </p>
          <ul>
            {picked.map((r) => (
              <li key={r.employee_id}>
                {r.employee_code} · {r.employee_name}: {r.email}
              </li>
            ))}
          </ul>
          <div className="actions">
            <button
              type="button"
              className="primary"
              disabled={send.isPending}
              onClick={submit}
            >
              {t("pay.emailSendNow")}
            </button>
            <button type="button" onClick={() => setConfirming(false)}>
              {t("pay.cancel")}
            </button>
          </div>
        </div>
      ) : (
        <div className="actions">
          <button
            type="button"
            disabled={reachable.length === 0}
            onClick={() =>
              setChosen(
                chosen.length === reachable.length
                  ? []
                  : reachable.map((r) => r.employee_id),
              )
            }
          >
            {t("pay.emailAll")}
          </button>
          <button
            type="button"
            disabled={chosen.length === 0}
            onClick={() => setConfirming(true)}
          >
            {t("pay.emailChosen").replace("{n}", String(chosen.length))}
          </button>
        </div>
      )}
    </section>
  );
}
