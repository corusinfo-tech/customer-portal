# Zentryx Customer Portal

`zentryx_customer_portal` is a Frappe v16 / ERPNext v16 customer-facing portal for Zentryx Global Systems Private Limited.

The architectural rule is: one native Helpdesk ticket record, two interfaces. Customers use `/portal`; Zentryx employees continue to use the native Frappe Helpdesk and Desk workspaces.

## What This App Does

- Provides a separate website-user portal at `/portal`.
- Creates native `HD Ticket` records when Frappe Helpdesk is installed.
- Falls back to ERPNext `Issue` only when Helpdesk is not installed.
- Stores portal-only ticket metadata in app-owned DocTypes and custom fields.
- Leaves native Helpdesk assignment, teams, statuses, SLA, communication, escalation, and resolution flows authoritative.
- Enforces customer, department, own-ticket, read-only, and permission-group scopes on the server.
- Requires an active Customer Service Entitlement for customer-created tickets.
- Provides customer-scoped billing, payment request, project, service, document, dashboard, search, staff, and department APIs.

## What This App Does Not Do

- It does not redirect `/helpdesk` to `/portal`.
- It does not override Frappe, ERPNext, or Helpdesk core files.
- It does not replace the native Helpdesk workspace for Zentryx employees.
- It does not grant ordinary System Users unrestricted portal access.
- It does not expose internal Helpdesk notes through portal APIs.
- It does not trust browser-submitted invoice amounts or payment details.

## Install / Update

```bash
cd /home/erpuser/frappe-bench/apps/zentryx_customer_portal
git pull --ff-only origin main

cd /home/erpuser/frappe-bench
bench build --app zentryx_customer_portal
bench --site your-site.local migrate
bench --site your-site.local clear-cache
bench restart
```

For a fresh install:

```bash
bench get-app https://github.com/corusinfo-tech/customer-portal.git
bench --site your-site.local install-app zentryx_customer_portal
bench build --app zentryx_customer_portal
bench --site your-site.local migrate
bench --site your-site.local clear-cache
bench restart
```

## Configuration

Configure these records from Desk as `System Manager` or `Customer Portal Manager`:

- Portal Customer
- Portal User
- Portal Department
- Portal Permission Group
- Customer Service Entitlement
- Customer Document
- Customer Portal Settings

Customer Service Entitlement controls the selectable service/category, support coverage, active/suspended/expired state, SLA, response/resolution targets, support team, covered assets, and customer-visible coverage text. Ticket creation rejects manipulated, expired, suspended, or cross-customer entitlements.

## Permissions

Customers must be Website Users with exactly one enabled Portal User profile and one Portal Customer. Ordinary Desk System Users are not sent to `/portal` and receive no customer portal scope merely because they are System Users.

Default customer permission groups include:

- Customer Administrator
- Customer Technical User
- Customer Accounts User
- Customer Project/Administration User
- Customer Read-Only User

Department-aware internal access is handled through **Internal Portal User**, not regular `Portal User`. Normal Frappe `System User` accounts do not receive unrestricted portal access automatically; internal employees require an enabled Internal Portal User profile unless they are privileged administrators.

Portal-created tickets require an active Customer Service Entitlement and write **Portal Ticket Metadata** for customer, department, requester, routing, entitlement, SLA/status, and merge/audit context. Internal ticket creation requires a selected Portal Customer, and the server validates allowed-customer and service-department restrictions.

Frontend navigation is built from server context, but every whitelisted method also validates the same permission context.

## Payments

Invoice payment uses ERPNext `Payment Request`. The portal validates the invoice belongs to the authenticated customer, uses the server-side outstanding amount, reuses existing open Payment Requests, and never stores card, UPI, bank, or gateway secrets.

## Rollback

The migration is additive. It creates app-owned DocTypes, app-owned custom fields, indexes, and missing defaults. It does not delete or recreate native Helpdesk tickets.

To roll back code, checkout the previous app commit and run:

```bash
bench build --app zentryx_customer_portal
bench --site your-site.local migrate
bench --site your-site.local clear-cache
bench restart
```

The migration creates default permission groups and synchronizes ERPNext Customers and Contacts into Portal Customer and Portal User records. Administrator and privileged portal managers can access all portal data; ordinary System Users must have an enabled Internal Portal User profile.
Do not manually delete `HD Ticket`, `Issue`, `Portal Customer`, `Portal User`, or `Customer Service Entitlement` records during rollback.
The migrations create default service departments, entitlements, and internal/customer permission groups when missing. They do not overwrite customized permission groups.

## Development Checks

```bash
python3 -m compileall -q zentryx_customer_portal
bench --site test-site.local run-tests --app zentryx_customer_portal
bench --site test-site.local migrate
bench build --app zentryx_customer_portal
```
