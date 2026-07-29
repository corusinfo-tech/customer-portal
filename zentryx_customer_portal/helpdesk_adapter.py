from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import now_datetime


PORTAL_SOURCE = "Customer Portal"
HELPDESK_TICKET = "HD Ticket"
ISSUE_TICKET = "Issue"


def get_ticket_doctype() -> str:
    return HELPDESK_TICKET if frappe.db.exists("DocType", HELPDESK_TICKET) else ISSUE_TICKET


def helpdesk_is_available() -> bool:
    return get_ticket_doctype() == HELPDESK_TICKET


def create_ticket(*, scope, subject, description, priority, entitlement, customer_department=None, asset=None):
    ticket_dt = get_ticket_doctype()
    portal_customer = frappe.get_doc("Portal Customer", entitlement.portal_customer)
    doc = frappe.new_doc(ticket_dt)
    _map_common_fields(doc, ticket_dt, portal_customer, scope, subject, description, priority, entitlement)
    _set_if_field(doc, "zcp_source", PORTAL_SOURCE)
    _set_if_field(doc, "zcp_portal_customer", entitlement.portal_customer)
    _set_if_field(doc, "zcp_portal_user", scope.get("portal_user"))
    _set_if_field(doc, "zcp_service_entitlement", entitlement.name)
    _set_if_field(doc, "zcp_service_category", entitlement.service_category)
    _set_if_field(doc, "zcp_service_department", getattr(entitlement, "service_department", None))
    _set_if_field(doc, "zcp_customer_department", customer_department or scope.get("department"))
    _set_if_field(doc, "zcp_affected_asset", asset)
    doc.insert(ignore_permissions=True)
    metadata = upsert_metadata(
        doc,
        scope=scope,
        entitlement=entitlement,
        customer_department=customer_department,
        affected_asset=asset,
    )
    return doc, metadata


def upsert_metadata(ticket, *, scope, entitlement, customer_department=None, affected_asset=None):
    if not frappe.db.exists("DocType", "Portal Ticket Metadata"):
        return None

    name = frappe.db.get_value(
        "Portal Ticket Metadata",
        {"ticket_doctype": ticket.doctype, "ticket": ticket.name},
        "name",
    )
    doc = frappe.get_doc("Portal Ticket Metadata", name) if name else frappe.new_doc("Portal Ticket Metadata")
    doc.ticket_doctype = ticket.doctype
    doc.ticket = ticket.name
    doc.portal_customer = entitlement.portal_customer
    doc.erpnext_customer = entitlement.erpnext_customer
    doc.requesting_portal_user = scope.get("portal_user")
    doc.requesting_user = frappe.session.user
    doc.requesting_contact = scope.get("contact")
    doc.customer_department = customer_department or scope.get("department")
    doc.service_entitlement = entitlement.name
    doc.service_category = entitlement.service_category
    doc.service_department = getattr(entitlement, "service_department", None)
    doc.support_department = entitlement.support_department
    doc.helpdesk_team = entitlement.helpdesk_team
    doc.affected_asset = affected_asset
    doc.source = PORTAL_SOURCE
    doc.customer_visible_status = customer_status(ticket)
    doc.native_status = getattr(ticket, "status", None)
    doc.sla_policy = entitlement.sla_policy
    doc.response_target_hours = entitlement.response_target_hours
    doc.resolution_target_hours = entitlement.resolution_target_hours
    doc.last_customer_update = now_datetime()
    doc.save(ignore_permissions=True)
    return doc


def add_customer_reply(ticket_doctype, ticket_name, message):
    ticket = frappe.get_doc(ticket_doctype, ticket_name)
    ticket.add_comment("Comment", text=message)
    if frappe.db.exists("DocType", "Portal Ticket Metadata"):
        meta = frappe.db.get_value(
            "Portal Ticket Metadata",
            {"ticket_doctype": ticket_doctype, "ticket": ticket_name},
            "name",
        )
        if meta:
            frappe.db.set_value(
                "Portal Ticket Metadata",
                meta,
                {"last_customer_update": now_datetime(), "customer_visible_status": customer_status(ticket)},
                update_modified=True,
            )
    return ticket


def get_customer_timeline(ticket_doctype, ticket_name):
    comments = frappe.get_all(
        "Comment",
        filters={
            "reference_doctype": ticket_doctype,
            "reference_name": ticket_name,
            "comment_type": ["in", ["Comment", "Info"]],
        },
        fields=["name", "owner", "creation", "content", "comment_type"],
        order_by="creation asc",
        limit_page_length=200,
    )
    return [row for row in comments if _is_customer_visible_comment(row)]


def customer_status(ticket) -> str:
    status = getattr(ticket, "status", None) or "Open"
    if status in {"Closed", "Resolved"}:
        return status
    if status in {"Replied", "Waiting for Customer"}:
        return "Awaiting Customer"
    return "In Progress" if status not in {"Open"} else "Open"


def _map_common_fields(doc, ticket_dt, portal_customer, scope, subject, description, priority, entitlement):
    doc.subject = subject
    doc.description = description
    doc.priority = priority
    _set_if_field(doc, "customer", entitlement.erpnext_customer)
    _set_if_field(doc, "raised_by", frappe.session.user)
    _set_if_field(doc, "contact", scope.get("contact"))
    _set_if_field(doc, "agent_group", entitlement.helpdesk_team)
    _set_if_field(doc, "team", entitlement.helpdesk_team)
    _set_if_field(doc, "sla", entitlement.sla_policy)
    _set_if_field(doc, "service_level_agreement", entitlement.sla_policy)
    if ticket_dt == ISSUE_TICKET:
        _set_if_field(doc, "issue_type", entitlement.service_category or "Support")
        _set_if_field(doc, "raised_by", frappe.session.user)
    if not getattr(doc, "customer", None):
        frappe.throw(_("Portal Customer {0} is not linked to an ERPNext Customer.").format(portal_customer.name))


def _set_if_field(doc, fieldname, value):
    if value is not None and doc.meta.has_field(fieldname):
        doc.set(fieldname, value)


def _is_customer_visible_comment(row) -> bool:
    content = (row.content or "").lower()
    internal_markers = ("zentryx internal", "internal note", "private note")
    return not any(marker in content for marker in internal_markers)
