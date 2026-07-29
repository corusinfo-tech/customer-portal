from __future__ import annotations

import frappe
from frappe import _
from frappe.query_builder.functions import Sum
from frappe.utils import cint, flt, getdate, now_datetime

from zentryx_customer_portal import helpdesk_adapter
from zentryx_customer_portal.permissions import (
    can_access_entitlement,
    can_access_ticket,
    can_manage_customer_staff,
    get_portal_scope,
    has_portal_permission,
    require_portal_permission,
)
from zentryx_customer_portal.sync import sync_all


def _limit_page_length(limit_page_length=20):
    return max(1, min(cint(limit_page_length) or 20, 100))


def _ticket_doctype():
    return helpdesk_adapter.get_ticket_doctype()


@frappe.whitelist()
def portal_context():
    scope = get_portal_scope()
    return {
        "customer": scope.get("customer"),
        "portal_customer": scope.get("portal_customer"),
        "portal_user": scope.get("portal_user"),
        "department": scope.get("department"),
        "user_type": scope.get("user_type"),
        "privileged": bool(scope.get("privileged")),
        "permissions": scope.get("permissions") or {},
        "ticket_backend": _ticket_doctype(),
        "native_helpdesk": helpdesk_adapter.helpdesk_is_available(),
    }


@frappe.whitelist()
def dashboard_summary():
    scope = get_portal_scope()
    customer = scope["customer"]
    ticket_dt = _ticket_doctype()
    open_ticket_filters = _scoped_filters(scope, {"status": ["not in", ["Closed", "Resolved"]]})
    closed_ticket_filters = _scoped_filters(scope, {"status": ["in", ["Closed", "Resolved"]]})

    summary = {
        "customer": customer,
        "customer_name": _scope_title(scope),
        "outstanding_amount": _sum("Sales Invoice", "outstanding_amount", _scoped_filters(scope, {"docstatus": 1})),
        "open_tickets": frappe.db.count(ticket_dt, open_ticket_filters),
        "closed_tickets": frappe.db.count(ticket_dt, closed_ticket_filters),
        "pending_quotations": frappe.db.count(
            "Quotation",
            _scoped_filters(scope, {"quotation_to": "Customer", "status": ["not in", ["Ordered", "Lost"]]}, "party_name"),
        ),
        "active_projects": frappe.db.count(
            "Project", _scoped_filters(scope, {"status": ["not in", ["Completed", "Cancelled"]]})
        ),
        "amc_expiry": frappe.db.get_value(
            "AMC Contract",
            _scoped_filters(scope, {"status": "Active"}),
            "end_date",
            order_by="end_date asc",
        ),
        "recent_activities": recent_activities(scope),
        "announcements": announcements(),
    }
    return summary


@frappe.whitelist()
def tickets(limit_page_length=20):
    scope = get_portal_scope()
    doctype = _ticket_doctype()
    fields = ["name", "subject", "status", "priority", "creation", "modified"]
    if doctype == "HD Ticket":
        fields.extend(["agent_group", "raised_by"])
    return frappe.get_all(
        doctype,
        filters=_ticket_filters(scope),
        fields=fields,
        order_by="modified desc",
        limit_page_length=_limit_page_length(limit_page_length),
    )


@frappe.whitelist()
def create_ticket(subject, description, priority="Medium", service_entitlement=None, customer_department=None, affected_asset=None):
    scope = get_portal_scope()
    require_portal_permission("create_ticket", scope)
    entitlement = _get_valid_entitlement(service_entitlement, scope)
    if customer_department and not _department_allowed(customer_department, scope):
        frappe.throw(_("Not permitted for this department."), frappe.PermissionError)
    doc, metadata = helpdesk_adapter.create_ticket(
        scope=scope,
        subject=subject,
        description=description,
        priority=priority,
        entitlement=entitlement,
        customer_department=customer_department,
        asset=affected_asset,
    )
    frappe.db.commit()
    return {"name": doc.name, "doctype": doc.doctype, "metadata": metadata.name if metadata else None}


@frappe.whitelist()
def reply_ticket(ticket, message):
    scope = get_portal_scope()
    require_portal_permission("reply_ticket", scope)
    doctype = _ticket_doctype()
    doc = frappe.get_doc(doctype, ticket)
    if not can_access_ticket(doc, scope):
        frappe.throw(_("Not permitted."), frappe.PermissionError)
    helpdesk_adapter.add_customer_reply(doctype, ticket, message)
    frappe.publish_realtime("zentryx_portal_notification", {"doctype": doctype, "name": ticket}, user=frappe.session.user)
    return {"ok": True}


@frappe.whitelist()
def ticket_detail(ticket):
    scope = get_portal_scope()
    doctype = _ticket_doctype()
    doc = frappe.get_doc(doctype, ticket)
    if not can_access_ticket(doc, scope):
        frappe.throw(_("Not permitted."), frappe.PermissionError)
    metadata = frappe.db.get_value(
        "Portal Ticket Metadata",
        {"ticket_doctype": doctype, "ticket": ticket},
        [
            "service_entitlement",
            "service_category",
            "support_department",
            "helpdesk_team",
            "affected_asset",
            "customer_visible_status",
            "native_status",
            "sla_policy",
            "response_target_hours",
            "resolution_target_hours",
        ],
        as_dict=True,
    )
    return {
        "name": doc.name,
        "doctype": doctype,
        "subject": doc.subject,
        "description": doc.description,
        "status": getattr(doc, "status", None),
        "priority": getattr(doc, "priority", None),
        "customer": getattr(doc, "customer", None),
        "raised_by": getattr(doc, "raised_by", None),
        "agent_group": getattr(doc, "agent_group", None),
        "metadata": metadata or {},
        "timeline": helpdesk_adapter.get_customer_timeline(doctype, ticket),
    }


@frappe.whitelist()
def service_entitlements(limit_page_length=100):
    scope = get_portal_scope()
    filters = {"status": "Active"}
    if not scope.get("privileged"):
        filters["portal_customer"] = scope["portal_customer"]
    rows = frappe.get_all(
        "Customer Service Entitlement",
        filters=filters,
        fields=[
            "name",
            "service_name",
            "service_category",
            "status",
            "start_date",
            "end_date",
            "renewal_date",
            "support_hours",
            "sla_policy",
            "response_target_hours",
            "resolution_target_hours",
            "helpdesk_team",
            "coverage_description",
            "included_assets",
        ],
        order_by="service_name asc",
        limit_page_length=_limit_page_length(limit_page_length),
    )
    return [row for row in rows if can_access_entitlement(frappe.get_doc("Customer Service Entitlement", row.name), scope)]


@frappe.whitelist()
def invoices(status=None, limit_page_length=20):
    scope = get_portal_scope()
    require_portal_permission("view_invoices", scope)
    filters = _scoped_filters(scope, {"docstatus": 1})
    if status == "outstanding":
        filters["outstanding_amount"] = [">", 0]
    elif status == "paid":
        filters["outstanding_amount"] = ["=", 0]
    elif status == "overdue":
        filters.update({"outstanding_amount": [">", 0], "due_date": ["<", getdate()]})
    return frappe.get_all(
        "Sales Invoice",
        filters=filters,
        fields=["name", "posting_date", "due_date", "grand_total", "outstanding_amount", "status"],
        order_by="posting_date desc",
        limit_page_length=_limit_page_length(limit_page_length),
    )


@frappe.whitelist()
def download_invoice_pdf(invoice):
    scope = get_portal_scope()
    require_portal_permission("download_invoice_pdf", scope)
    invoice_doc = frappe.get_doc("Sales Invoice", invoice)
    if not scope.get("privileged") and invoice_doc.customer != scope["customer"]:
        frappe.throw(_("Not permitted."), frappe.PermissionError)
    from frappe.utils.print_format import download_pdf

    return download_pdf("Sales Invoice", invoice_doc.name)


@frappe.whitelist()
def sales_orders(limit_page_length=20):
    scope = get_portal_scope()
    require_portal_permission("view_orders", scope)
    return frappe.get_all(
        "Sales Order",
        filters=_scoped_filters(scope, {"docstatus": 1}),
        fields=["name", "transaction_date", "delivery_date", "grand_total", "status", "per_billed"],
        order_by="transaction_date desc",
        limit_page_length=_limit_page_length(limit_page_length),
    )


@frappe.whitelist()
def payments(limit_page_length=20):
    scope = get_portal_scope()
    require_portal_permission("view_payments", scope)
    if scope.get("privileged"):
        return frappe.get_all(
            "Payment Entry",
            filters={"docstatus": 1},
            fields=["name", "posting_date", "paid_amount", "status"],
            order_by="posting_date desc",
            limit_page_length=_limit_page_length(limit_page_length),
        )
    customer = scope["customer"]
    return frappe.db.sql(
        """
        select distinct pe.name, pe.posting_date, pe.paid_amount, pe.status, per.reference_doctype, per.reference_name
        from `tabPayment Entry` pe
        inner join `tabPayment Entry Reference` per on per.parent = pe.name
        left join `tabSales Invoice` si on si.name = per.reference_name and per.reference_doctype = 'Sales Invoice'
        left join `tabSales Order` so on so.name = per.reference_name and per.reference_doctype = 'Sales Order'
        where pe.docstatus = 1 and coalesce(si.customer, so.customer) = %(customer)s
        order by pe.posting_date desc
        limit %(limit)s
        """,
        {"customer": customer, "limit": _limit_page_length(limit_page_length)},
        as_dict=True,
    )


@frappe.whitelist()
def documents(limit_page_length=20):
    scope = get_portal_scope()
    require_portal_permission("view_customer_documents", scope)
    return frappe.get_all(
        "Customer Document",
        filters=_scoped_filters(scope),
        fields=["name", "title", "document_type", "reference_doctype", "reference_name", "file", "expires_on"],
        order_by="modified desc",
        limit_page_length=_limit_page_length(limit_page_length),
    )


@frappe.whitelist()
def customer_team_notes(ticket, limit_page_length=50):
    scope = get_portal_scope()
    require_portal_permission("view_customer_team_notes", scope)
    doctype = _ticket_doctype()
    ticket_doc = frappe.get_doc(doctype, ticket)
    if not can_access_ticket(ticket_doc, scope):
        frappe.throw(_("Not permitted."), frappe.PermissionError)
    return frappe.get_all(
        "Customer Team Note",
        filters={"portal_customer": scope["portal_customer"], "ticket_doctype": doctype, "ticket": ticket},
        fields=["name", "author", "portal_user", "creation", "message"],
        order_by="creation asc",
        limit_page_length=_limit_page_length(limit_page_length),
    )


@frappe.whitelist()
def add_customer_team_note(ticket, message):
    scope = get_portal_scope()
    require_portal_permission("post_customer_team_notes", scope)
    doctype = _ticket_doctype()
    ticket_doc = frappe.get_doc(doctype, ticket)
    if not can_access_ticket(ticket_doc, scope):
        frappe.throw(_("Not permitted."), frappe.PermissionError)
    doc = frappe.new_doc("Customer Team Note")
    doc.portal_customer = scope["portal_customer"]
    doc.ticket_doctype = doctype
    doc.ticket = ticket
    doc.author = frappe.session.user
    doc.portal_user = scope["portal_user"]
    doc.customer_department = scope.get("department")
    doc.message = message
    doc.insert(ignore_permissions=True)
    frappe.db.commit()
    return {"name": doc.name}


@frappe.whitelist()
def create_payment_request(invoice):
    scope = get_portal_scope()
    require_portal_permission("initiate_invoice_payment", scope)
    invoice_doc = frappe.get_doc("Sales Invoice", invoice)
    if not scope.get("privileged") and invoice_doc.customer != scope["customer"]:
        frappe.throw(_("Not permitted."), frappe.PermissionError)
    if flt(invoice_doc.outstanding_amount) <= 0:
        frappe.throw(_("This invoice has no outstanding amount."), frappe.ValidationError)
    existing = frappe.get_all(
        "Payment Request",
        filters={
            "reference_doctype": "Sales Invoice",
            "reference_name": invoice_doc.name,
            "status": ["in", ["Initiated", "Requested"]],
            "docstatus": ["<", 2],
        },
        fields=["name", "payment_url", "status", "grand_total"],
        limit_page_length=1,
    )
    if existing:
        return existing[0]
    payment_request = frappe.get_doc(
        {
            "doctype": "Payment Request",
            "payment_request_type": "Inward",
            "party_type": "Customer",
            "party": invoice_doc.customer,
            "reference_doctype": "Sales Invoice",
            "reference_name": invoice_doc.name,
            "grand_total": invoice_doc.outstanding_amount,
            "currency": invoice_doc.currency,
            "email_to": frappe.session.user,
            "subject": _("Payment request for {0}").format(invoice_doc.name),
        }
    )
    payment_request.insert(ignore_permissions=True)
    frappe.db.commit()
    return {"name": payment_request.name, "payment_url": getattr(payment_request, "payment_url", None), "status": payment_request.status}


@frappe.whitelist()
def update_profile(phone=None, mobile_no=None, notification_preferences=None):
    scope = get_portal_scope()
    if scope.get("privileged"):
        frappe.throw(_("Internal users should update their profile from Desk."), frappe.PermissionError)

    portal_user = frappe.get_doc("Portal User", scope["portal_user"])
    if notification_preferences is not None:
        portal_user.notification_preferences = notification_preferences
    portal_user.save(ignore_permissions=True)

    if portal_user.contact:
        contact = frappe.get_doc("Contact", portal_user.contact)
        if phone is not None:
            contact.phone = phone
        if mobile_no is not None:
            contact.mobile_no = mobile_no
        contact.save(ignore_permissions=True)
    return {"ok": True}


@frappe.whitelist()
def quotations(limit_page_length=20):
    scope = get_portal_scope()
    require_portal_permission("view_quotations", scope)
    return frappe.get_all(
        "Quotation",
        filters=_scoped_filters(scope, {"quotation_to": "Customer"}, "party_name"),
        fields=["name", "transaction_date", "valid_till", "grand_total", "status"],
        order_by="transaction_date desc",
        limit_page_length=_limit_page_length(limit_page_length),
    )


@frappe.whitelist()
def quotation_action(quotation, action, comment=None):
    scope = get_portal_scope()
    doc = frappe.get_doc("Quotation", quotation)
    if not scope.get("privileged") and (doc.quotation_to != "Customer" or doc.party_name != scope["customer"]):
        frappe.throw(_("Not permitted."), frappe.PermissionError)
    if action == "accept":
        doc.status = "Ordered"
    elif action == "reject":
        doc.status = "Lost"
    elif action == "request_revision":
        doc.add_comment("Comment", text=comment or _("Revision requested by customer."))
        return {"status": "Revision Requested"}
    else:
        frappe.throw(_("Unsupported quotation action."))
    doc.add_comment("Comment", text=comment or _("Portal action: {0}").format(action))
    doc.save(ignore_permissions=False)
    return {"status": doc.status}


@frappe.whitelist()
def projects(limit_page_length=20):
    scope = get_portal_scope()
    require_portal_permission("view_projects", scope)
    return frappe.get_all(
        "Project",
        filters=_scoped_filters(scope),
        fields=["name", "project_name", "status", "percent_complete", "expected_end_date"],
        order_by="modified desc",
        limit_page_length=_limit_page_length(limit_page_length),
    )


@frappe.whitelist()
def amc(limit_page_length=20):
    scope = get_portal_scope()
    return frappe.get_all(
        "AMC Contract",
        filters=_scoped_filters(scope),
        fields=["name", "contract_number", "start_date", "end_date", "coverage", "sla", "status", "engineer", "renewal_date"],
        order_by="end_date asc",
        limit_page_length=_limit_page_length(limit_page_length),
    )


@frappe.whitelist()
def network_status():
    scope = get_portal_scope()
    devices = frappe.get_all(
        "Network Device",
        filters=_scoped_filters(scope),
        fields=["name", "hostname", "vendor", "model", "serial_number", "warranty", "location", "status"],
        order_by="hostname asc",
        limit_page_length=100,
    )
    return {
        "updated_at": now_datetime(),
        "router_status": None,
        "firewall_status": None,
        "bandwidth": None,
        "latency": None,
        "packet_loss": None,
        "device_health": devices,
    }


@frappe.whitelist()
def notifications(limit_page_length=20):
    scope = get_portal_scope()
    rows = announcements()
    schedules = frappe.get_all(
        "Maintenance Schedule",
        filters=_scoped_filters(scope, {"status": ["in", ["Planned", "In Progress"]]}),
        fields=["name", "title", "scheduled_start", "scheduled_end", "status"],
        order_by="scheduled_start asc",
        limit_page_length=_limit_page_length(limit_page_length),
    )
    return {"unread_count": len(rows) + len(schedules), "announcements": rows, "maintenance": schedules}


@frappe.whitelist()
def global_search(q, limit_page_length=10):
    scope = get_portal_scope()
    term = f"%{q}%"
    limit = _limit_page_length(limit_page_length)
    results = []
    search_specs = [
        ("Sales Invoice", _scoped_filters(scope), ["name", "status"]),
        ("Quotation", _scoped_filters(scope, {"quotation_to": "Customer"}, "party_name"), ["name", "status"]),
        ("Project", _scoped_filters(scope), ["name", "project_name", "status"]),
        (_ticket_doctype(), _scoped_filters(scope), ["name", "subject", "status"]),
    ]
    for doctype, filters, fields in search_specs:
        filters["name"] = ["like", term]
        for row in frappe.get_all(doctype, filters=filters, fields=fields, limit_page_length=limit):
            row["doctype"] = doctype
            results.append(row)
    return results[:limit]


@frappe.whitelist()
def portal_customers(limit_page_length=50):
    scope = get_portal_scope()
    if scope.get("privileged"):
        filters = {}
    else:
        filters = {"name": scope["portal_customer"]}
    return frappe.get_all(
        "Portal Customer",
        filters=filters,
        fields=["name", "customer_name", "erpnext_customer", "status", "primary_email", "primary_mobile"],
        order_by="customer_name asc",
        limit_page_length=_limit_page_length(limit_page_length),
    )


@frappe.whitelist()
def portal_staff(portal_customer=None, limit_page_length=50):
    scope = get_portal_scope()
    if scope.get("privileged"):
        filters = {"portal_customer": portal_customer} if portal_customer else {}
    else:
        require_portal_permission("manage_staff", scope)
        filters = {"portal_customer": scope["portal_customer"]}
    return frappe.get_all(
        "Portal User",
        filters=filters,
        fields=["name", "user", "email", "full_name", "user_type", "enabled", "portal_customer", "department", "permission_group"],
        order_by="full_name asc",
        limit_page_length=_limit_page_length(limit_page_length),
    )


@frappe.whitelist()
def portal_departments(portal_customer=None, limit_page_length=50):
    scope = get_portal_scope()
    if scope.get("privileged"):
        filters = {"portal_customer": portal_customer} if portal_customer else {}
    else:
        filters = {"portal_customer": scope["portal_customer"]}
    return frappe.get_all(
        "Portal Department",
        filters=filters,
        fields=["name", "portal_customer", "department_name", "manager", "enabled"],
        order_by="department_name asc",
        limit_page_length=_limit_page_length(limit_page_length),
    )


@frappe.whitelist()
def save_department(department_name, portal_customer=None, department=None, manager=None, enabled=1):
    scope = get_portal_scope()
    portal_customer = portal_customer if scope.get("privileged") else scope["portal_customer"]
    if not scope.get("privileged"):
        require_portal_permission("manage_departments", scope)
    if not frappe.db.exists("Portal Customer", portal_customer):
        frappe.throw(_("Portal Customer is required."), frappe.ValidationError)

    doc = frappe.get_doc("Portal Department", department) if department else frappe.new_doc("Portal Department")
    if not scope.get("privileged") and doc.name and doc.portal_customer != scope["portal_customer"]:
        frappe.throw(_("Not permitted for this portal account."), frappe.PermissionError)
    doc.portal_customer = portal_customer
    doc.department_name = department_name
    doc.manager = manager
    doc.enabled = cint(enabled)
    doc.save(ignore_permissions=True)
    frappe.db.commit()
    return {"name": doc.name}


@frappe.whitelist()
def permission_groups(limit_page_length=100):
    scope = get_portal_scope()
    if not scope.get("privileged") and not has_portal_permission("manage_permissions", scope):
        frappe.throw(_("Not permitted for this portal account."), frappe.PermissionError)
    return frappe.get_all(
        "Portal Permission Group",
        filters={"enabled": 1},
        fields=["name", "group_name", "read_only", "create_ticket", "reply_ticket", "view_company_tickets", "view_invoices", "internal_only"],
        order_by="group_name asc",
        limit_page_length=_limit_page_length(limit_page_length),
    )


@frappe.whitelist()
def invite_staff(email, full_name=None, portal_customer=None, department=None, permission_group=None, user_type="Customer Staff"):
    scope = get_portal_scope()
    portal_customer = portal_customer if scope.get("privileged") else scope["portal_customer"]
    if not can_manage_customer_staff(scope, portal_customer):
        frappe.throw(_("Not permitted for this portal account."), frappe.PermissionError)

    if not frappe.db.exists("Portal Customer", portal_customer):
        frappe.throw(_("Portal Customer is required."), frappe.ValidationError)
    if department and not _department_belongs_to_customer(department, portal_customer):
        frappe.throw(_("Selected department does not belong to this customer."), frappe.PermissionError)
    if permission_group and not _customer_assignable_permission_group(permission_group):
        frappe.throw(_("This permission group cannot be assigned to customer staff."), frappe.PermissionError)
    if user_type == "Internal":
        frappe.throw(_("Customer administrators cannot create internal portal users."), frappe.PermissionError)

    user_name = frappe.db.get_value("User", {"email": email}, "name")
    if not user_name:
        user = frappe.new_doc("User")
        user.email = email
        user.first_name = full_name or email
        user.user_type = "Website User"
        user.send_welcome_email = 1
        user.insert(ignore_permissions=True)
        user_name = user.name

    portal_user_name = frappe.db.get_value("Portal User", {"email": email}, "name")
    doc = frappe.get_doc("Portal User", portal_user_name) if portal_user_name else frappe.new_doc("Portal User")
    if doc.name and doc.portal_customer and doc.portal_customer != portal_customer and not scope.get("privileged"):
        frappe.throw(_("This employee belongs to another customer."), frappe.PermissionError)
    doc.user = user_name
    doc.email = email
    doc.full_name = full_name or frappe.db.get_value("User", user_name, "full_name")
    doc.user_type = user_type
    doc.enabled = 1
    doc.portal_customer = portal_customer
    doc.department = department
    doc.permission_group = permission_group or doc.permission_group or frappe.db.get_value(
        "Portal Permission Group", {"group_name": "Ticket User"}, "name"
    )
    doc.save(ignore_permissions=True)
    frappe.db.commit()
    return {"name": doc.name, "user": user_name}


@frappe.whitelist()
def set_staff_enabled(portal_user, enabled):
    scope = get_portal_scope()
    doc = frappe.get_doc("Portal User", portal_user)
    if not can_manage_customer_staff(scope, doc.portal_customer):
        frappe.throw(_("Not permitted for this portal account."), frappe.PermissionError)
    doc.enabled = cint(enabled)
    doc.save(ignore_permissions=True)
    return {"ok": True}


@frappe.whitelist()
def reset_staff_password(portal_user):
    scope = get_portal_scope()
    doc = frappe.get_doc("Portal User", portal_user)
    if not can_manage_customer_staff(scope, doc.portal_customer):
        frappe.throw(_("Not permitted for this portal account."), frappe.PermissionError)
    if not doc.user:
        frappe.throw(_("No Frappe User is linked to this Portal User."), frappe.ValidationError)
    from frappe.core.doctype.user.user import reset_password

    reset_password(doc.user)
    return {"ok": True}


@frappe.whitelist()
def sync_customers():
    scope = get_portal_scope()
    if not scope.get("privileged"):
        frappe.throw(_("Only portal managers can run customer synchronization."), frappe.PermissionError)
    return sync_all("Manual")


def announcements():
    return frappe.get_all(
        "Portal Announcement",
        filters={"enabled": 1},
        fields=["name", "title", "message", "valid_from", "valid_to"],
        order_by="valid_from desc",
        limit_page_length=5,
    )


def recent_activities(scope):
    rows = []
    for doctype, filters, title_field in [
        ("Sales Invoice", _scoped_filters(scope, {"docstatus": 1}), "name"),
        ("Quotation", _scoped_filters(scope, {"quotation_to": "Customer"}, "party_name"), "name"),
        (_ticket_doctype(), _scoped_filters(scope), "subject"),
        ("Project", _scoped_filters(scope), "project_name"),
    ]:
        for row in frappe.get_all(
            doctype,
            filters=filters,
            fields=["name", f"{title_field} as title", "modified"],
            order_by="modified desc",
            limit_page_length=3,
        ):
            row["doctype"] = doctype
            rows.append(row)
    return sorted(rows, key=lambda item: item.modified, reverse=True)[:8]


def _sum(doctype, fieldname, filters):
    table = frappe.qb.DocType(doctype)
    query = frappe.qb.from_(table).select(Sum(table[fieldname]).as_("total"))
    for key, value in (filters or {}).items():
        query = _apply_qb_filter(query, table, key, value)
    result = query.run(as_dict=True)
    return flt(result[0].total if result else 0)


def _apply_qb_filter(query, table, key, value):
    field = table[key]
    if isinstance(value, (list, tuple)) and len(value) == 2:
        operator, operand = value
        if operator == "=":
            return query.where(field == operand)
        if operator == "!=":
            return query.where(field != operand)
        if operator == ">":
            return query.where(field > operand)
        if operator == ">=":
            return query.where(field >= operand)
        if operator == "<":
            return query.where(field < operand)
        if operator == "<=":
            return query.where(field <= operand)
        if operator == "in":
            return query.where(field.isin(operand))
        if operator == "not in":
            return query.where(field.notin(operand))
    return query.where(field == value)


def _scoped_filters(scope, filters=None, customer_field="customer"):
    filters = dict(filters or {})
    if not scope.get("privileged"):
        filters[customer_field] = scope["customer"]
    return filters


def _ticket_filters(scope):
    filters = _scoped_filters(scope)
    if scope.get("privileged") or has_portal_permission("view_company_tickets", scope):
        return filters
    if has_portal_permission("view_department_tickets", scope):
        if scope.get("department"):
            filters["name"] = ["in", _department_ticket_names(scope)]
        return filters
    filters["raised_by"] = frappe.session.user
    return filters


def _scope_title(scope):
    if scope.get("privileged"):
        return _("All Organisations")
    customer = scope["customer"]
    return frappe.db.get_value("Customer", customer, "customer_name") or customer


def _get_valid_entitlement(entitlement_name, scope):
    if not entitlement_name:
        frappe.throw(_("Select an active support service entitlement."), frappe.ValidationError)
    entitlement = frappe.get_doc("Customer Service Entitlement", entitlement_name)
    if entitlement.status != "Active":
        frappe.throw(_("The selected service entitlement is not active."), frappe.PermissionError)
    if not can_access_entitlement(entitlement, scope):
        frappe.throw(_("Selected service entitlement is not permitted for this account."), frappe.PermissionError)
    return entitlement


def _department_allowed(department, scope):
    if scope.get("privileged"):
        return True
    return department == scope.get("department") or has_portal_permission("view_company_tickets", scope)


def _department_ticket_names(scope):
    if not scope.get("department"):
        return []
    rows = frappe.get_all(
        "Portal Ticket Metadata",
        filters={"ticket_doctype": _ticket_doctype(), "portal_customer": scope["portal_customer"], "customer_department": scope["department"]},
        pluck="ticket",
        limit_page_length=500,
    )
    return rows or ["__none__"]


def _customer_assignable_permission_group(permission_group):
    return bool(
        frappe.db.exists(
            "Portal Permission Group",
            {"name": permission_group, "enabled": 1, "internal_only": ["!=", 1]},
        )
    )


def _department_belongs_to_customer(department, portal_customer):
    return bool(frappe.db.exists("Portal Department", {"name": department, "portal_customer": portal_customer}))
