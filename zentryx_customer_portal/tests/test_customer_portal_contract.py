import unittest
from unittest.mock import patch

import frappe

from zentryx_customer_portal import api, helpdesk_adapter, hooks
from zentryx_customer_portal.permissions import has_portal_permission


class TestCustomerPortalContract(unittest.TestCase):
    def test_helpdesk_route_is_not_redirected_to_portal(self):
        self.assertNotIn({"from_route": "/helpdesk", "to_route": "portal"}, hooks.website_route_rules)

    def test_system_user_home_page_is_desk(self):
        with patch("zentryx_customer_portal.boot.is_internal_user", return_value=True):
            from zentryx_customer_portal.boot import get_website_user_home_page

            self.assertEqual(get_website_user_home_page("agent@example.com"), "/app")

    def test_read_only_permission_blocks_write_actions(self):
        scope = {"internal": False, "privileged": False, "user_type": "Customer Read Only", "permissions": {"read_only": True}}
        self.assertFalse(has_portal_permission("create_ticket", scope))

    def test_create_ticket_requires_entitlement(self):
        scope = {"portal_customer": "PC-1", "permissions": {"create_ticket": True}, "privileged": False}
        with patch("zentryx_customer_portal.api.get_portal_scope", return_value=scope):
            with self.assertRaises(Exception):
                api.create_ticket("Subject", "Body")

    def test_create_ticket_uses_native_adapter(self):
        scope = {
            "portal_customer": "PC-1",
            "portal_user": "PU-1",
            "department": None,
            "permissions": {"create_ticket": True},
            "privileged": False,
        }
        entitlement = frappe._dict(
            {
                "name": "ENT-1",
                "portal_customer": "PC-1",
                "erpnext_customer": "CUST-1",
                "status": "Active",
                "service_category": "Network AMC",
            }
        )
        ticket = frappe._dict({"name": "HD-TICKET-1", "doctype": "HD Ticket"})
        metadata = frappe._dict({"name": "PTM-1"})
        with patch("zentryx_customer_portal.api.get_portal_scope", return_value=scope):
            with patch("zentryx_customer_portal.api._get_valid_entitlement", return_value=entitlement):
                with patch("zentryx_customer_portal.helpdesk_adapter.create_ticket", return_value=(ticket, metadata)) as create_ticket:
                    result = api.create_ticket("Subject", "Body", service_entitlement="ENT-1")
        create_ticket.assert_called_once()
        self.assertEqual(result["name"], "HD-TICKET-1")
        self.assertEqual(result["doctype"], "HD Ticket")

    def test_customer_reply_rejects_cross_customer_ticket(self):
        scope = {"customer": "CUST-A", "permissions": {"reply_ticket": True}, "privileged": False}
        ticket = frappe._dict({"doctype": "HD Ticket", "name": "HD-1", "customer": "CUST-B", "raised_by": "a@example.com"})
        with patch("zentryx_customer_portal.api.get_portal_scope", return_value=scope):
            with patch("zentryx_customer_portal.api._ticket_doctype", return_value="HD Ticket"):
                with patch("frappe.get_doc", return_value=ticket):
                    with self.assertRaises(Exception):
                        api.reply_ticket("HD-1", "hello")

    def test_payment_request_uses_server_invoice_amount(self):
        scope = {"customer": "CUST-1", "permissions": {"initiate_invoice_payment": True}, "privileged": False}
        invoice = frappe._dict(
            {
                "doctype": "Sales Invoice",
                "name": "SINV-1",
                "customer": "CUST-1",
                "outstanding_amount": 123.45,
                "currency": "INR",
            }
        )
        created = {}

        def fake_get_doc(arg, name=None):
            if arg == "Sales Invoice":
                return invoice
            created.update(arg)
            return frappe._dict(arg | {"insert": lambda ignore_permissions=True: None, "status": "Initiated"})

        with patch("zentryx_customer_portal.api.get_portal_scope", return_value=scope):
            with patch("frappe.get_doc", side_effect=fake_get_doc):
                with patch("frappe.get_all", return_value=[]):
                    api.create_payment_request("SINV-1")
        self.assertEqual(created["grand_total"], 123.45)

    def test_adapter_prefers_helpdesk_ticket_when_available(self):
        with patch("frappe.db.exists", return_value=True):
            self.assertEqual(helpdesk_adapter.get_ticket_doctype(), "HD Ticket")
