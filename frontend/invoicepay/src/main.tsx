import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { setCsrfCookies } from "../../src/api/client";
import "../../src/styles.css";
import { App } from "./App";
import "./app.css";

setCsrfCookies(["__Host-invoicepay_csrftoken", "invoicepay_csrftoken"]);

const root = document.getElementById("root");
if (!root) {
  throw new Error("Root element #root not found");
}
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
