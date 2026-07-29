import frappe


def execute():
    disable_legacy_internal_portal_users()
    create_custom_fields()
    create_indexes()
    from zentryx_customer_portal.install import ensure_permission_groups, ensure_default_entitlements

    ensure_permission_groups()
    ensure_default_entitlements()


def create_custom_fields():
    for doctype in ("HD Ticket", "Issue"):
        if not frappe.db.exists("DocType", doctype):
            continue
        fields = {
            "zcp_source": {"label": "Portal Source", "fieldtype": "Data", "insert_after": "priority"},
            "zcp_portal_customer": {
                "label": "Portal Customer",
                "fieldtype": "Link",
                "options": "Portal Customer",
                "insert_after": "zcp_source",
            },
            "zcp_portal_user": {
                "label": "Requesting Portal User",
                "fieldtype": "Link",
                "options": "Portal User",
                "insert_after": "zcp_portal_customer",
            },
            "zcp_service_entitlement": {
                "label": "Service Entitlement",
                "fieldtype": "Link",
                "options": "Customer Service Entitlement",
                "insert_after": "zcp_portal_user",
            },
            "zcp_service_category": {
                "label": "Service Category",
                "fieldtype": "Data",
                "insert_after": "zcp_service_entitlement",
            },
            "zcp_service_department": {
                "label": "Portal Service Department",
                "fieldtype": "Link",
                "options": "Portal Service Department",
                "insert_after": "zcp_service_category",
            },
            "zcp_customer_department": {
                "label": "Customer Department",
                "fieldtype": "Link",
                "options": "Portal Department",
                "insert_after": "zcp_service_department",
            },
            "zcp_affected_asset": {
                "label": "Affected Asset",
                "fieldtype": "Data",
                "insert_after": "zcp_customer_department",
            },
        }
        for fieldname, definition in fields.items():
            if frappe.db.exists("Custom Field", f"{doctype}-{fieldname}"):
                continue
            doc = frappe.new_doc("Custom Field")
            doc.dt = doctype
            doc.fieldname = fieldname
            for key, value in definition.items():
                doc.set(key, value)
            doc.read_only = 1
            doc.insert(ignore_permissions=True)


def create_indexes():
    index_specs = {
        "Portal Ticket Metadata": [
            ("zcp_ptm_ticket", ["ticket_doctype", "ticket"]),
            ("zcp_ptm_customer_modified", ["portal_customer", "modified"]),
            ("zcp_ptm_entitlement", ["service_entitlement"]),
            ("zcp_ptm_service_department", ["service_department"]),
            ("zcp_ptm_department", ["customer_department"]),
        ],
        "Customer Service Entitlement": [
            ("zcp_cse_customer_status", ["portal_customer", "status"]),
            ("zcp_cse_service_department", ["service_department", "status"]),
            ("zcp_cse_customer_category", ["erpnext_customer", "service_category"]),
        ],
    }
    for doctype, indexes in index_specs.items():
        if not frappe.db.exists("DocType", doctype):
            continue
        for index_name, fields in indexes:
            try:
                frappe.db.add_index(doctype, fields, index_name)
            except Exception:
                if "Duplicate" not in frappe.get_traceback() and "already exists" not in frappe.get_traceback():
                    raise


def disable_legacy_internal_portal_users():
    if not frappe.db.exists("DocType", "Portal User"):
        return
    for name in frappe.get_all("Portal User", filters={"user_type": "Internal"}, pluck="name"):
        frappe.db.set_value(
            "Portal User",
            name,
            {
                "enabled": 0,
                "user_type": "Customer Staff",
            },
            update_modified=True,
        )
