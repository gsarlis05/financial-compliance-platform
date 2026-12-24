"""Invoicing & Payroll: a separate app built from the platform's engines (ADR-0092).

It has its own address, database, session cookies, HTTP API and web front end
(``frontend/invoicepay``). The rules for invoices, payroll, tax rates and the ledger are the
platform's modules, reached only through their public ``api.py``, so there is one copy of them.
"""
