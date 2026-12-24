// The companies the person has, and the one form that sets a new one up.
import { type SyntheticEvent, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useEntities, useWorkspaces } from "../../src/api/hooks";
import {
  FieldError,
  Loading,
  Page,
  ProblemMessage,
} from "../../src/components/common";
import { type CompanyIn, useSetUpCompany } from "./api";
import { type TextKey, useText } from "./text";

const EMPTY: CompanyIn = {
  name: "",
  registration_no: "",
  vat_no: "",
  address: "",
  email: "",
  phone: "",
  bank_name: "",
  iban: "",
};
const FIELDS: [keyof CompanyIn, TextKey, string, number][] = [
  ["name", "companyName", "text", 200],
  ["registration_no", "registrationNo", "text", 64],
  ["vat_no", "vatNo", "text", 20],
  ["address", "address", "text", 500],
  ["email", "email", "email", 200],
  ["phone", "phone", "tel", 40],
  ["bank_name", "bankName", "text", 100],
  ["iban", "iban", "text", 42],
];

export function CompaniesPage() {
  const text = useText();
  const companies = useWorkspaces();
  const create = useSetUpCompany();
  const navigate = useNavigate();
  const [form, setForm] = useState(EMPTY);
  const submit = (event: SyntheticEvent) => {
    event.preventDefault();
    create.mutate(form, {
      onSuccess: (made) =>
        void navigate(`/w/${made.slug}/e/${made.entity_id}/home`),
    });
  };
  return (
    <Page title={text("companies")}>
      {companies.isPending ? <Loading /> : null}
      <ProblemMessage error={companies.error} />
      {companies.data?.length === 0 ? <p>{text("noCompanies")}</p> : null}
      <ul className="ip-list">
        {(companies.data ?? []).map((w) => (
          <li key={w.slug}>
            <Link className="ip-row" to={`/w/${w.slug}`}>
              <strong>{w.name}</strong>
            </Link>
          </li>
        ))}
      </ul>
      <form className="panel ip-form" onSubmit={submit}>
        <h2>{text("addCompany")}</h2>
        <p className="muted">{text("addCompanyHelp")}</p>
        {FIELDS.map(([key, label, type, max]) => (
          <label key={key}>
            {text(label)}
            <input
              type={type}
              value={form[key]}
              maxLength={max}
              required={key === "name"}
              onChange={(e) => setForm({ ...form, [key]: e.target.value })}
            />
            <FieldError error={create.error} field={key} />
          </label>
        ))}
        <ProblemMessage error={create.error} />
        <button type="submit" className="primary" disabled={create.isPending}>
          {text("create")}
        </button>
      </form>
    </Page>
  );
}

/** /w/:slug opens the company's home. */
export function CompanyHome() {
  const { slug = "" } = useParams();
  const entities = useEntities(slug);
  const navigate = useNavigate();
  const first = entities.data?.[0]?.id;
  useEffect(() => {
    if (first) {
      void navigate(`/w/${slug}/e/${first}/home`, { replace: true });
    }
  }, [first, navigate, slug]);
  return entities.error ? (
    <ProblemMessage error={entities.error} />
  ) : (
    <Loading />
  );
}
