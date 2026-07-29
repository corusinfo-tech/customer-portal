import frappe
from frappe.model.document import Document


class CustomerServiceEntitlement(Document):
    def validate(self):
        if self.portal_customer and not self.erpnext_customer:
            self.erpnext_customer = frappe.db.get_value("Portal Customer", self.portal_customer, "erpnext_customer")
