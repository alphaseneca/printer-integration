import frappe
from frappe.utils import cint
from frappe.www.printview import get_print_format_doc, get_rendered_template

from printer_integration.printer_integration.doctype.print_trigger_rule.print_trigger_rule import (
	FIELD_CHANGE,
	RULES_CACHE_KEY,
)
from printer_integration.transport import MAX_COPIES, send_raw_to_printer


def _get_rules_by_doctype() -> dict[str, list[dict]]:
	cached = frappe.cache.get_value(RULES_CACHE_KEY)
	if isinstance(cached, dict):
		return cached

	if not frappe.db.table_exists("Print Trigger Rule"):
		return {}

	rules = frappe.get_all(
		"Print Trigger Rule",
		filters={"enabled": 1},
		fields=["name", "target_doctype", "trigger_on", "watch_field", "from_value", "target_value"],
	)
	grouped: dict[str, list[dict]] = {}
	for rule in rules:
		rule["targets"] = frappe.get_all(
			"Print Trigger Target",
			filters={"parent": rule["name"], "parenttype": "Print Trigger Rule"},
			fields=["printer", "print_format", "copies"],
			order_by="idx asc",
		)
		if rule["targets"]:
			grouped.setdefault(rule["target_doctype"], []).append(rule)
	frappe.cache.set_value(RULES_CACHE_KEY, grouped)
	return grouped


def _rule_matches(doc, rule: dict, event_name: str) -> bool:
	trigger_on = rule.get("trigger_on")
	if event_name == "after_insert":
		return trigger_on == "On Create"
	if trigger_on == "On Submit" and event_name == "on_submit":
		return True
	if trigger_on == FIELD_CHANGE and event_name in ("on_update", "on_submit", "on_update_after_submit"):
		return _field_changed(doc, rule)
	return False


def _field_changed(doc, rule: dict) -> bool:
	"""True when the watched field went from exactly From Value to exactly To Value in this save."""
	before = doc.get_doc_before_save()
	field = rule.get("watch_field")
	if before is None or not field:
		return False
	previous = str(before.get(field) if before.get(field) is not None else "").strip()
	current = str(doc.get(field) if doc.get(field) is not None else "").strip()
	return previous == rule.get("from_value") and current == rule.get("target_value")


def execute_print_jobs(
	jobs: list[dict],
	doctype: str = "",
	docname: str = "",
	rule_name: str = "",
) -> None:
	"""Send rendered trigger print jobs from the server directly to configured LAN printers."""
	for job in jobs or []:
		printer_name = job.get("printer_name")
		if not printer_name or not frappe.db.exists("Network Printer", printer_name):
			continue
		try:
			printer = frappe.get_doc("Network Printer", printer_name)
			if not cint(printer.enabled):
				continue
			send_raw_to_printer(printer, job.get("raw_commands") or "", copies=job.get("copies") or 1)
		except Exception:
			frappe.log_error(
				title=f"Printer Integration trigger dispatch failed: {rule_name} -> {printer_name}",
				message=f"Doc: {doctype} {docname}\n\n{frappe.get_traceback()}",
			)


def _dispatch_rule(doc, rule: dict) -> None:
	jobs = []
	rendered_cache: dict[str, str] = {}

	for target in rule["targets"]:
		printer_name = target.get("printer")
		fmt = target.get("print_format")
		if not printer_name or not fmt or not frappe.db.exists("Network Printer", printer_name):
			continue
		if not cint(frappe.db.get_value("Network Printer", printer_name, "enabled")):
			continue
		if fmt not in rendered_cache:
			rendered_cache[fmt] = _render(doc, fmt)
		jobs.append(
			{
				"printer_name": printer_name,
				"print_format": fmt,
				"copies": max(1, min(MAX_COPIES, cint(target.get("copies")) or 1)),
				"raw_commands": rendered_cache[fmt],
			}
		)

	if not jobs:
		return

	frappe.enqueue(
		"printer_integration.triggers.execute_print_jobs",
		queue="short",
		at_front=True,
		now=bool(frappe.flags.in_test),
		enqueue_after_commit=not frappe.flags.in_test,
		jobs=jobs,
		doctype=doc.doctype,
		docname=doc.name,
		rule_name=rule["name"],
	)


def _render(doc, print_format: str) -> str:
	"""Printer commands for the saved document.

	A manager set up the rule, and the save may come from someone who cannot read the
	document (a courier's webhook, a website customer), so the reader is not checked.
	"""
	print_format_doc = get_print_format_doc(print_format, meta=doc.meta)
	if not print_format_doc or not print_format_doc.raw_printing:
		frappe.throw(frappe._("{0} is not a raw printing format.").format(print_format))
	return get_rendered_template(doc=doc, print_format=print_format_doc, meta=doc.meta)


def _handle_event(doc, event_name: str) -> None:
	if frappe.flags.in_patch or frappe.flags.in_migrate or frappe.flags.in_install:
		return
	if doc.doctype in ("Print Trigger Rule", "Print Trigger Target", "Network Printer", "Error Log"):
		return
	rules = _get_rules_by_doctype().get(doc.doctype)
	if not rules:
		return

	fired = getattr(frappe.flags, "printer_integration_fired", None)
	if fired is None:
		fired = set()
		frappe.flags.printer_integration_fired = fired

	for rule in rules:
		key = (doc.doctype, doc.name, rule["name"])
		if key in fired or not _rule_matches(doc, rule, event_name):
			continue
		fired.add(key)
		try:
			_dispatch_rule(doc, rule)
		except Exception:
			frappe.log_error(
				title=f"Printer Integration trigger failed: {rule['name']}",
				message=frappe.get_traceback(),
			)


def on_after_insert(doc, method=None):
	_handle_event(doc, "after_insert")


def on_update(doc, method=None):
	_handle_event(doc, "on_update")


def on_submit(doc, method=None):
	_handle_event(doc, "on_submit")


def on_update_after_submit(doc, method=None):
	_handle_event(doc, "on_update_after_submit")
