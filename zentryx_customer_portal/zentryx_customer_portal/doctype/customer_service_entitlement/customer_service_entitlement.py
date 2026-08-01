import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, today


class CustomerServiceEntitlement(Document):
    def validate(self):
        portal_customer = frappe.db.get_value("Portal Customer", self.portal_customer, "erpnext_customer")
        if portal_customer != self.customer:
            frappe.throw(_("ERPNext Customer must match the selected Portal Customer."))
        if not frappe.db.exists("Portal Service Department", {"name": self.service_department, "enabled": 1}):
            frappe.throw(_("Select an enabled service department."))
        if self.valid_from and self.valid_until and getdate(self.valid_from) > getdate(self.valid_until):
            frappe.throw(_("Valid From cannot be after Valid Until."))
        if self.status == "Active" and self.valid_until and getdate(self.valid_until) < getdate(today()):
            self.status = "Expired"
