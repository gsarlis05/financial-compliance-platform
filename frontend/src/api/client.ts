// HTTP client for the backend-for-frontend API. The browser never holds tokens: requests carry
// the HttpOnly session cookie, and state-changing requests echo the CSRF cookie in a header.

export interface Problem {
  type: string;
  title: string;
  status: number;
  detail: string;
  code: string;
  correlation_id: string | null;
  errors?: Record<string, string[]>;
}

export class ApiError extends Error {
  readonly status: number;
  readonly problem: Problem;

  constructor(problem: Problem) {
    super(problem.detail);
    this.status = problem.status;
    this.problem = problem;
  }

  get code(): string {
    return this.problem.code;
  }

  fieldErrors(): Record<string, string[]> {
    return this.problem.errors ?? {};
  }
}

// Deployed over https the CSRF cookie is "__Host-fcp_csrftoken"; the local install on the
// owner's computer (plain http, where Safari keeps no Secure cookies) names it "fcp_csrftoken".
let csrfCookies = ["__Host-fcp_csrftoken", "fcp_csrftoken"];

/** The Invoicing & Payroll app has cookies of its own: both apps can run on one computer. */
export function setCsrfCookies(names: string[]): void {
  csrfCookies = names;
}

export function csrfToken(): string {
  const cookies = document.cookie.split("; ");
  for (const name of csrfCookies) {
    const match = cookies.find((c) => c.startsWith(`${name}=`));
    if (match) {
      return decodeURIComponent(match.slice(name.length + 1));
    }
  }
  return "";
}

async function toProblem(response: Response): Promise<Problem> {
  try {
    return (await response.json()) as Problem;
  } catch {
    return {
      type: "about:blank",
      title: response.statusText || "Request failed",
      status: response.status,
      detail: "The server returned an unexpected response. Please try again.",
      code: "http_error",
      correlation_id: null,
    };
  }
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined | null>;
  idempotencyKey?: string;
}

export function apiUrl(path: string, query?: RequestOptions["query"]): string {
  const url = new URL(`/api${path}`, window.location.origin);
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null && value !== "") {
      url.searchParams.set(key, String(value));
    }
  }
  return url.pathname + url.search;
}

export async function api<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method !== "GET") {
    headers["X-CSRFToken"] = csrfToken();
  }
  const form = options.body instanceof FormData;
  if (options.body !== undefined && !form) {
    headers["Content-Type"] = "application/json";
  }
  if (options.idempotencyKey) {
    headers["Idempotency-Key"] = options.idempotencyKey;
  }
  const init: RequestInit = { method, headers, credentials: "same-origin" };
  if (options.body !== undefined) {
    // A FormData body (file upload) is sent as multipart; the browser sets the boundary.
    init.body = form
      ? (options.body as FormData)
      : JSON.stringify(options.body);
  }
  const response = await fetch(apiUrl(path, options.query), init);
  if (!response.ok) {
    throw new ApiError(await toProblem(response));
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

/** POST that answers with a file (e.g. the workspace export); the browser saves it. */
export async function apiDownload(path: string): Promise<string> {
  const response = await fetch(apiUrl(path), {
    method: "POST",
    headers: {
      Accept: "application/zip, application/problem+json",
      "Content-Type": "application/json",
      "X-CSRFToken": csrfToken(),
    },
    credentials: "same-origin",
    body: "{}",
  });
  if (!response.ok) {
    throw new ApiError(await toProblem(response));
  }
  const header = response.headers.get("Content-Disposition") ?? "";
  const filename = /filename="([^"]+)"/.exec(header)?.[1] ?? "export.zip";
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
  return filename;
}

export function loginUrl(next: string = window.location.pathname): string {
  return `/auth/login?next=${encodeURIComponent(next)}`;
}

export function newIdempotencyKey(): string {
  return `ui-${crypto.randomUUID()}`;
}
