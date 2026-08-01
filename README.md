# Zentryx Customer Portal

`zentryx_customer_portal` is a Frappe v16 / ERPNext v16 customer-facing managed-services portal for Zentryx Global Systems Private Limited.

The architectural rule is **one native support ticket, two interfaces**: customers use `/portal`; employees continue to use the native Frappe Helpdesk and Desk workspaces. The app never redirects `/helpdesk` and does not override framework, ERPNext, or Helpdesk core files.

## Version 0.6 capabilities

- Website-user portal at `/portal`, with customer, department, own-ticket, read-only, and permission-group scopes enforced by every server endpoint.
- Native `HD Ticket` creation when Helpdesk is installed, with `Issue` fallback only when it is not.
- Mandatory active **Customer Service Entitlement** validation for portal ticket creation, including customer ownership, coverage dates, status, service department, SLA targets, support team, and covered assets.
- App-owned ticket metadata and additive native-ticket custom fields; Helpdesk assignment, teams, status, SLA, communications, escalation, and resolution remain authoritative.
- Customer-safe ticket lists and details, replies, attachments, previous-ticket lookup, and duplicate discovery.
- Customer-scoped quotations, sales orders, invoices, Payment Requests, payments, projects, contracts, assets, SLA reports, and protected downloads.
- Quotation accept, decline, and revision-request responses recorded in the portal audit trail without incorrectly forcing native ERPNext workflow status.
- Customer Administrator APIs for departments, invitations, permission groups, enable/disable, and password reset.
- Responsive navigation, dark mode, dashboard, global search, notifications, and profile settings.

The portal never trusts browser-submitted invoice totals or payment details. Payment Requests are built from the submitted ERPNext Sales Invoice and its server-calculated outstanding amount; open requests are reused.

## Install

From a Frappe v16 bench using Python 3.12:

```bash
bench get-app https://github.com/corusinfo-tech/customer-portal.git
bench --site your-site.local install-app zentryx_customer_portal
bench build --app zentryx_customer_portal
bench --site your-site.local migrate
bench --site your-site.local clear-cache
bench restart
```

For an update, pull the app, then run `bench build --app zentryx_customer_portal`, `bench --site your-site.local migrate`, clear the cache, and restart the bench.

## Configuration

Configure these records in Desk as **System Manager** or **Customer Portal Manager**:

- Portal Customer
- Portal User
- Portal Department
- Portal Permission Group
- Customer Service Entitlement
- Customer Document
- Customer Portal Settings

Customers must be Website Users with exactly one enabled Portal User profile linked to one active Portal Customer. Ordinary System Users are not redirected to `/portal`; internal access requires an enabled Internal Portal User profile unless the account is privileged.

Default customer groups include Customer Administrator, Customer Technical User, Customer Accounts User, Customer Project/Administration User, and Customer Read Only. Existing customized permission groups are not overwritten during migration.

## Upgrade notes and rollback

Version 0.6 is additive. Migration creates the entitlement DocType, app-owned metadata fields, native-ticket custom fields, default permission groups, and missing defaults. It does not delete, recreate, or migrate native Helpdesk tickets. Rollback consists of uninstalling or disabling the app; retain the app-owned DocTypes if their audit history is required.

## Test

```bash
bench --site your-site.local run-tests --app zentryx_customer_portal
```
