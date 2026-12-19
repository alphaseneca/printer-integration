import frappe
from frappe import _
from frappe.utils import cint
from frappe.www.printview import get_rendered_raw_commands

from printer_integration.printer_language import check_printer_language, printer_language_of
from printer_integration.transport import (
	LABEL_PRINTER_TYPES,
	MAX_COPIES,
	build_test_payload,
	send_raw_to_printer,
)

TRIGGERABLE_FIELDTYPES = {"Select", "Data", "Link", "Check", "Int", "Read Only"}
PRIORITY_FIELDS = ("workflow_state", "status", "delivery_status", "billing_status", "docstatus")
SKIP_LINK_PREFETCH = {
	"Address",
	"Communication",
	"Contact",
	"Customer",
	"Employee",
	"File",
	"Lead",
	"POS Invoice",
	"Payment Entry",
	"Purchase Invoice",
	"Salary Slip",
	"Sales Invoice",
	"Supplier",
	"User",
}


def has_app_permission() -> bool:
	return bool(
		frappe.has_permission("Network Printer", "read")
		or frappe.has_permission("Print Trigger Rule", "read")
	)


def _ensure_system_user():
	if frappe.session.user == "Guest":
		frappe.throw(_("Authentication required."), frappe.PermissionError)
	user_type = frappe.db.get_value("User", frappe.session.user, "user_type")
	if user_type != "System User":
		frappe.throw(_("Not permitted to access network printer settings."), frappe.PermissionError)


def _require_str(value, field_label: str) -> str:
	if not isinstance(value, str) or not value.strip():
		frappe.throw(_("{0} must be a non-empty string.").format(field_label), frappe.ValidationError)
	return value.strip()


def _optional_str(value, field_label: str) -> str | None:
	if value is None:
		return None
	if not isinstance(value, str):
		frappe.throw(_("{0} must be a string.").format(field_label), frappe.ValidationError)
	cleaned = value.strip()
	return cleaned or None


def _printer_payload(doc) -> dict:
	ptype = doc.printer_type or "ESC/POS"
	is_label = ptype in LABEL_PRINTER_TYPES
	default_width = 60 if is_label else 80
	default_height = 40 if is_label else 0
	cut_val = doc.get("cut_paper")
	return {
		"name": doc.name,
		"printer_name": doc.printer_name,
		"printer_type": ptype,
		"host": doc.host,
		"port": cint(doc.port) or 9100,
		"timeout_seconds": cint(doc.get("timeout_seconds")) or 5,
		"is_default": cint(doc.is_default),
		"print_formats": [row.print_format for row in doc.print_formats],
		"paper_width_mm": cint(doc.get("paper_width_mm")) or default_width,
		"paper_height_mm": cint(doc.get("paper_height_mm"))
		if doc.get("paper_height_mm") is not None
		else default_height,
		"gap_mm": cint(doc.get("gap_mm")) if doc.get("gap_mm") is not None else 3,
		"direction": str(doc.get("direction") or "0"),
		"density": cint(doc.get("density")) if doc.get("density") is not None else 8,
		"cut_paper": 1 if cut_val is None else cint(cut_val),
		"open_cash_drawer": cint(doc.get("open_cash_drawer")),
	}


def _select_printer_doc(print_format: str | None = None, printer_name: str | None = None):
	if printer_name:
		if not frappe.db.exists("Network Printer", printer_name):
			frappe.throw(_("Network Printer {0} not found.").format(printer_name), frappe.DoesNotExistError)
		doc = frappe.get_doc("Network Printer", printer_name)
		if not cint(doc.enabled):
			frappe.throw(_("Network Printer {0} is disabled.").format(printer_name), frappe.ValidationError)
		if print_format:
			check_printer_language(doc, print_format)
		return doc

	return _printer_listing_format(print_format) or _default_printer(print_format)


def _printer_listing_format(print_format: str | None):
	"""The enabled printer whose Print Formats table lists print_format."""
	if not print_format:
		return None
	name = frappe.db.get_value(
		"Network Printer Format",
		{"print_format": print_format, "parenttype": "Network Printer"},
		"parent",
	)
	if name and cint(frappe.db.get_value("Network Printer", name, "enabled")):
		return frappe.get_doc("Network Printer", name)
	return None


def _default_printer(print_format: str | None):
	"""An enabled printer in the format's language, the default first."""
	filters = {"enabled": 1}
	if language := printer_language_of(print_format):
		filters["printer_type"] = language
	name = frappe.db.get_value("Network Printer", filters, "name", order_by="is_default desc, modified desc")
	return frappe.get_doc("Network Printer", name) if name else None


@frappe.whitelist(methods=["POST"])
def get_doctype_trigger_metadata(doctype: str) -> dict:
	"""Return selectable trigger fields and their allowed values for Target DocType."""
	_ensure_system_user()
	frappe.has_permission("Print Trigger Rule", "read", throw=True)
	doctype = _require_str(doctype, _("Target DocType"))
	if not frappe.db.exists("DocType", doctype):
		frappe.throw(_("Invalid DocType."), frappe.ValidationError)
	frappe.has_permission(doctype, "read", throw=True)

	meta = frappe.get_meta(doctype)
	if meta.istable or meta.issingle:
		frappe.throw(_("Child table and single DocTypes are not supported for Print Trigger Rules."))

	workflow = frappe.db.get_value(
		"Workflow",
		{"document_type": doctype, "is_active": 1},
		["name", "workflow_state_field"],
		as_dict=True,
	)
	wf_field = (workflow.workflow_state_field or "workflow_state") if workflow else None
	wf_states: list[str] = []
	if workflow:
		raw_states = frappe.get_all(
			"Workflow Document State",
			filters={"parent": workflow.name},
			pluck="state",
			order_by="idx asc",
		)
		seen_wf = set()
		for st in raw_states:
			if st and st not in seen_wf:
				seen_wf.add(st)
				wf_states.append(st)

	fields: list[dict] = []
	values_by_field: dict[str, list] = {}
	seen_fields: set[str] = set()

	def _add_field(fieldname: str, label: str):
		if not fieldname or fieldname in seen_fields:
			return
		seen_fields.add(fieldname)
		fields.append({"label": f"{_(label)} ({fieldname})", "value": fieldname})

	if wf_field:
		_add_field(wf_field, "Workflow State")
		values_by_field[wf_field] = wf_states

	for df in meta.fields:
		if df.fieldtype not in TRIGGERABLE_FIELDTYPES or not df.fieldname:
			continue
		if cint(df.hidden) and df.fieldname not in PRIORITY_FIELDS:
			continue
		_add_field(df.fieldname, df.label or df.fieldname)
		if df.fieldtype == "Select":
			opts = [opt.strip() for opt in (df.options or "").splitlines() if opt.strip()]
			if opts and df.fieldname not in values_by_field:
				values_by_field[df.fieldname] = list(dict.fromkeys(opts))
		elif df.fieldtype == "Check":
			values_by_field[df.fieldname] = [
				{"label": _("Yes (1)"), "value": "1"},
				{"label": _("No (0)"), "value": "0"},
			]
		elif df.fieldtype == "Link" and df.options and df.options not in SKIP_LINK_PREFETCH:
			try:
				if frappe.has_permission(df.options, "read"):
					names = frappe.get_list(df.options, limit_page_length=50, pluck="name")
					if names:
						values_by_field[df.fieldname] = names
			except Exception:
				pass

	if cint(meta.is_submittable):
		_add_field("docstatus", "Document Status")
		values_by_field["docstatus"] = [
			{"label": _("Draft (0)"), "value": "0"},
			{"label": _("Submitted (1)"), "value": "1"},
			{"label": _("Cancelled (2)"), "value": "2"},
		]

	priority_rank = {name: i for i, name in enumerate(PRIORITY_FIELDS)}
	fields.sort(key=lambda item: (priority_rank.get(item["value"], 99), item["label"]))

	default_watch = wf_field or (
		"status"
		if "status" in seen_fields
		else ("docstatus" if "docstatus" in seen_fields else (fields[0]["value"] if fields else ""))
	)
	return {
		"fields": fields,
		"values_by_field": values_by_field,
		"default_watch_field": default_watch,
	}


@frappe.whitelist(methods=["POST"])
def get_print_format_mode(print_format: str) -> dict:
	"""Return Print Format raw mode for an authenticated System User permitted to read that DocType."""
	_ensure_system_user()
	fmt = _optional_str(print_format, _("Print Format"))
	if not fmt:
		return {"name": "", "raw_printing": 0, "doc_type": "", "paper_size": ""}

	row = frappe.db.get_value(
		"Print Format",
		fmt,
		["name", "doc_type", "raw_printing", "paper_size", "disabled"],
		as_dict=True,
	)
	if not row or cint(row.disabled):
		return {"name": fmt, "raw_printing": 0, "doc_type": "", "paper_size": ""}

	if not (row.doc_type and _can_read(row.doc_type)):
		return {"name": fmt, "raw_printing": 0, "doc_type": "", "paper_size": ""}

	return {
		"name": row.name,
		"doc_type": row.doc_type or "",
		"raw_printing": cint(row.raw_printing),
		"paper_size": row.paper_size or "",
	}


@frappe.whitelist(methods=["POST"])
def get_printer_for_print(
	doctype: str | None = None,
	print_format: str | None = None,
	printer_name: str | None = None,
) -> dict:
	"""Return the matching enabled Network Printer configuration."""
	_ensure_system_user()
	doctype = _optional_str(doctype, _("DocType"))
	print_format = _optional_str(print_format, _("Print Format"))
	printer_name = _optional_str(printer_name, _("Printer Name"))

	if doctype:
		if not frappe.db.exists("DocType", doctype):
			frappe.throw(_("Invalid DocType."), frappe.ValidationError)
		if not frappe.has_permission(doctype, "read"):
			frappe.throw(_("Not permitted to print {0}.").format(doctype), frappe.PermissionError)

	doc = _select_printer_doc(print_format=print_format, printer_name=printer_name)
	if not doc:
		return {"configured": False}
	return {"configured": True, "printer": _printer_payload(doc)}


@frappe.whitelist(methods=["POST"])
def list_printers() -> list[dict]:
	"""List enabled Network Printers."""
	_ensure_system_user()
	return frappe.get_all(
		"Network Printer",
		filters={"enabled": 1},
		fields=[
			"name",
			"printer_name",
			"printer_type",
			"host",
			"port",
			"is_default",
			"paper_width_mm",
			"paper_height_mm",
		],
		order_by="is_default desc, printer_name asc",
	)


@frappe.whitelist(methods=["POST"])
def save_printer(
	printer_name: str,
	host: str,
	port: int = 9100,
	timeout_seconds: int = 5,
	printer_type: str = "ESC/POS",
	paper_width_mm: int | None = None,
	paper_height_mm: int | None = None,
	gap_mm: int | None = None,
	direction: str | None = None,
	density: int | None = None,
	cut_paper: int | None = None,
	open_cash_drawer: int | None = None,
	is_default: int = 1,
	print_format: str | None = None,
) -> dict:
	"""Create or update a Network Printer (requires write/create permission on Network Printer).
	With print_format, that format prints on this printer from now on."""
	_ensure_system_user()
	printer_name = _require_str(printer_name, _("Printer Name"))
	host = _require_str(host, _("Printer IP"))
	ptype = _optional_str(printer_type, _("Printer Type")) or "ESC/POS"
	is_label = ptype in LABEL_PRINTER_TYPES

	if frappe.db.exists("Network Printer", printer_name):
		doc = frappe.get_doc("Network Printer", printer_name)
		doc.check_permission("write")
		doc.printer_type = ptype
		doc.host = host
		doc.port = cint(port) or 9100
		doc.timeout_seconds = cint(timeout_seconds) or 5
		doc.is_default = cint(is_default)
		doc.enabled = 1
		if paper_width_mm is not None:
			doc.paper_width_mm = cint(paper_width_mm)
		if paper_height_mm is not None:
			doc.paper_height_mm = cint(paper_height_mm)
		if gap_mm is not None:
			doc.gap_mm = cint(gap_mm)
		if direction is not None:
			doc.direction = str(direction)
		if density is not None:
			doc.density = cint(density)
		if cut_paper is not None:
			doc.cut_paper = cint(cut_paper)
		if open_cash_drawer is not None:
			doc.open_cash_drawer = cint(open_cash_drawer)
		doc.save()
	else:
		frappe.has_permission("Network Printer", "create", throw=True)
		doc = frappe.get_doc(
			{
				"doctype": "Network Printer",
				"printer_name": printer_name,
				"printer_type": ptype,
				"host": host,
				"port": cint(port) or 9100,
				"timeout_seconds": cint(timeout_seconds) or 5,
				"paper_width_mm": cint(paper_width_mm)
				if paper_width_mm is not None
				else (60 if is_label else 80),
				"paper_height_mm": cint(paper_height_mm)
				if paper_height_mm is not None
				else (40 if is_label else 0),
				"gap_mm": cint(gap_mm) if gap_mm is not None else 3,
				"direction": str(direction or "0"),
				"density": cint(density) if density is not None else 8,
				"cut_paper": 1 if cut_paper is None else cint(cut_paper),
				"open_cash_drawer": cint(open_cash_drawer) if open_cash_drawer is not None else 0,
				"is_default": cint(is_default),
				"enabled": 1,
			}
		)
		doc.insert()
	if print_format := _optional_str(print_format, _("Print Format")):
		_assign_print_format(doc, print_format)
	return {"configured": True, "printer": _printer_payload(doc)}


def _assign_print_format(printer, print_format: str):
	"""Move print_format to printer's Print Formats table; a format prints on one printer only."""
	if not frappe.db.exists("Print Format", print_format):
		frappe.throw(_("Print Format {0} does not exist or is disabled.").format(print_format))
	check_printer_language(printer, print_format)
	for other in frappe.get_all(
		"Network Printer Format",
		filters={
			"print_format": print_format,
			"parenttype": "Network Printer",
			"parent": ("!=", printer.name),
		},
		pluck="parent",
	):
		other_doc = frappe.get_doc("Network Printer", other)
		other_doc.check_permission("write")
		other_doc.print_formats = [r for r in other_doc.print_formats if r.print_format != print_format]
		other_doc.save()
	if not any(r.print_format == print_format for r in printer.print_formats):
		printer.append("print_formats", {"print_format": print_format})
		printer.save()


@frappe.whitelist(methods=["POST"])
def send_test_print(printer_name: str) -> dict:
	"""Send a direct server-side test print to the configured LAN printer."""
	_ensure_system_user()
	printer_name = _require_str(printer_name, _("Printer Name"))
	doc = _select_printer_doc(printer_name=printer_name)
	doc.check_permission("write")
	bytes_sent = send_raw_to_printer(doc, build_test_payload(doc), copies=1)
	return {
		"ok": True,
		"printer": doc.printer_name,
		"host": doc.host,
		"port": cint(doc.port) or 9100,
		"bytes_sent": bytes_sent,
	}


@frappe.whitelist(methods=["POST"])
def print_raw(
	doctype: str,
	docname: str,
	print_format: str,
	printer_name: str | None = None,
	copies: int = 1,
) -> dict:
	"""Render a raw Print Format and transmit directly from the server to the matching LAN printer."""
	_ensure_system_user()
	doctype = _require_str(doctype, _("DocType"))
	docname = _require_str(docname, _("Document Name"))
	print_format = _require_str(print_format, _("Print Format"))
	printer_name = _optional_str(printer_name, _("Printer Name"))

	repeat = cint(copies)
	if not (1 <= repeat <= MAX_COPIES):
		frappe.throw(_("Copies must be between 1 and {0}.").format(MAX_COPIES), frappe.ValidationError)

	if not frappe.db.exists("DocType", doctype):
		frappe.throw(_("Invalid DocType."), frappe.ValidationError)

	doc = frappe.get_lazy_doc(doctype, docname, check_permission=True)
	if not doc.has_permission("print"):
		frappe.throw(_("Not permitted to print {0}.").format(doctype), frappe.PermissionError)

	pf = frappe.db.get_value(
		"Print Format",
		print_format,
		["doc_type", "raw_printing", "disabled"],
		as_dict=True,
	)
	if not pf or cint(pf.disabled):
		frappe.throw(_("Print Format {0} does not exist or is disabled.").format(print_format))
	if cint(pf.raw_printing) != 1:
		frappe.throw(_("Print Format {0} does not have Raw Printing enabled.").format(print_format))

	allowed_doc_types = {"Sales Invoice", "POS Invoice"} if doctype == "Sales Invoice" else {doctype}
	if pf.doc_type not in allowed_doc_types:
		frappe.throw(
			_("Print Format {0} belongs to {1}, not {2}.").format(print_format, pf.doc_type, doctype)
		)

	printer = _select_printer_doc(print_format=print_format, printer_name=printer_name)
	if not printer:
		return {"configured": False, "printed": False}

	rendered = get_rendered_raw_commands(doc=doctype, name=docname, print_format=print_format)
	bytes_sent = send_raw_to_printer(printer, rendered["raw_commands"], copies=repeat)
	return {
		"configured": True,
		"printed": True,
		"printer": printer.printer_name,
		"host": printer.host,
		"port": cint(printer.port) or 9100,
		"bytes_sent": bytes_sent,
	}


def _can_read(doctype: str) -> bool:
	if frappe.has_permission(doctype, "read"):
		return True
	# POS Invoices are read through Sales Invoice permissions.
	if doctype == "POS Invoice" and frappe.has_permission("Sales Invoice", "read"):
		return True
	return False
