"""The printer language of a Raw Print Format, so its commands go only to a printer that understands them.

A TSPL label sent to an ESC/POS receipt printer prints as garbage, so a Raw Print Format names its
language in **Printer Language**, and a print goes only to a Network Printer of that type. A format
without a language may go to any printer, as before.
"""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

PRINTER_LANGUAGES = ("ESC/POS", "TSPL", "ZPL", "EPL", "DPL", "CPCL")

CUSTOM_FIELDS = {
	"Print Format": [
		{
			"fieldname": "printer_language",
			"label": "Printer Language",
			"fieldtype": "Select",
			"options": "\n" + "\n".join(PRINTER_LANGUAGES),
			"insert_after": "raw_printing",
			"depends_on": "raw_printing",
			"module": "Printer Integration",
		}
	]
}


def make_printer_language_field() -> None:
	create_custom_fields(CUSTOM_FIELDS, update=True)


def printer_language_of(print_format: str | None) -> str | None:
	if not print_format or not frappe.get_meta("Print Format").has_field("printer_language"):
		return None
	return frappe.db.get_value("Print Format", print_format, "printer_language") or None


def check_printer_language(printer, print_format: str) -> None:
	"""Refuse to send print_format to a printer of another language."""
	language = printer_language_of(print_format)
	if language and printer.printer_type != language:
		frappe.throw(
			_("Print Format {0} is for {1} printers, but Network Printer {2} is {3}.").format(
				print_format, language, printer.name, printer.printer_type
			),
			title=_("Wrong Printer Language"),
		)
