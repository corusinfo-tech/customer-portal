import frappe
from frappe.model.document import Document


class CustomerDocument(Document):
    def validate(self):
        if self.file:
            name = frappe.db.get_value("File", {"file_url": self.file}, "name")
            if name:
                file_doc = frappe.get_doc("File", name)
                if not file_doc.is_private:
                    file_doc.is_private = 1
                    file_doc.save(ignore_permissions=True)
                    self.file = file_doc.file_url
