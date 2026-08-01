import frappe
from frappe.model.document import Document


class SLAReport(Document):
    def validate(self):
        if self.report_file:
            name = frappe.db.get_value("File", {"file_url": self.report_file}, "name")
            if name:
                file_doc = frappe.get_doc("File", name)
                if not file_doc.is_private:
                    file_doc.is_private = 1
                    file_doc.save(ignore_permissions=True)
                    self.report_file = file_doc.file_url
