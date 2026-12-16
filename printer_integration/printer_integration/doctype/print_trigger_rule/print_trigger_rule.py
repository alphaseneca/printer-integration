import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from printer_integration.printer_language import check_printer_language

RULES_CACHE_KEY = "printer_integration:trigger_rules"
FIELD_CHANGE = "Field Value Changes"
MAX_COPIES = 5
MAX_TARGETS = 5
INTERNAL_DOCTYPES = {"Print Trigger Rule", "Print Trigger Target", "Network Printer"}


class PrintTriggerRule(Document):
	def validate(self):
		if self.target_doctype in INTERNAL_DOCTYPES:
			frappe.throw(_("Printer Integration configuration DocTypes cannot trigger prints."))

		meta = frappe.get_meta(self.target_doctype)
		if meta.istable or meta.issingle:
			frappe.throw(
				_("Target DocType must be a standard document, not a child table or single DocType.")
			)

		if not self.targets:
			frappe.throw(_("Add at least one Printer and Print Format target."))
		if len(self.targets) > MAX_TARGETS:
			frappe.throw(_("A Print Trigger Rule may dispatch to at most {0} targets.").format(MAX_TARGETS))

		if self.trigger_on == FIELD_CHANGE:
			self._validate_field_change(meta)

		allowed_doc_types = (
			{"Sales Invoice", "POS Invoice"}
			if self.target_doctype == "Sales Invoice"
			else {self.target_doctype}
		)
		for row in self.targets:
			if not frappe.db.exists("Network Printer", row.printer):
				frappe.throw(_("Network Printer {0} does not exist.").format(row.printer))
			if not cint(frappe.db.get_value("Network Printer", row.printer, "enabled")):
				frappe.throw(_("Network Printer {0} is disabled.").format(row.printer))

			copies = cint(row.copies) or 1
			if not (1 <= copies <= MAX_COPIES):
				frappe.throw(_("Copies must be between 1 and {0}.").format(MAX_COPIES))
			row.copies = copies

			pf = frappe.db.get_value(
				"Print Format",
				row.print_format,
				["doc_type", "raw_printing", "disabled"],
				as_dict=True,
			)
			if not pf or cint(pf.disabled):
				frappe.throw(_("Print Format {0} does not exist or is disabled.").format(row.print_format))
			if pf.doc_type not in allowed_doc_types:
				frappe.throw(
					_("Print Format {0} belongs to {1}, not {2}.").format(
						row.print_format, pf.doc_type, self.target_doctype
					)
				)
			if cint(pf.raw_printing) != 1:
				frappe.throw(
					_("Print Format {0} must have Raw Printing enabled for network printer dispatch.").format(
						row.print_format
					)
				)
			check_printer_language(frappe.get_doc("Network Printer", row.printer), row.print_format)

	def _validate_field_change(self, meta):
		"""A rule prints on one exact change; a To Value alone would fire from any earlier value."""
		self.watch_field = (self.watch_field or "").strip()
		self.from_value = (self.from_value or "").strip()
		self.target_value = (self.target_value or "").strip()
		if not (self.watch_field and self.from_value and self.target_value):
			frappe.throw(_("Watch Field, From Value and To Value are required."))
		if self.from_value == self.target_value:
			frappe.throw(_("From Value and To Value must differ."))
		if self.watch_field != "docstatus" and not meta.has_field(self.watch_field):
			frappe.throw(
				_("Field {0} does not exist on DocType {1}.").format(self.watch_field, self.target_doctype)
			)

	def on_update(self):
		frappe.cache.delete_value(RULES_CACHE_KEY)

	def on_trash(self):
		frappe.cache.delete_value(RULES_CACHE_KEY)
