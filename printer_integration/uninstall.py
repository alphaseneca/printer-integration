import frappe

from printer_integration.printer_integration.doctype.print_trigger_rule.print_trigger_rule import (
	RULES_CACHE_KEY,
)


def before_uninstall():
	frappe.cache.delete_value(RULES_CACHE_KEY)
	for doctype in ("Print Trigger Rule", "Network Printer"):
		if frappe.db.exists("DocType", doctype):
			for name in frappe.get_all(doctype, pluck="name"):
				frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)
