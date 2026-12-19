"""Printer command formats of other apps, installed only while Printer Integration is installed.

A printer command format's Raw Commands use this app's Jinja helpers (`escpos`, `tspl_text` and the
others in `escpos.py` and `tspl.py`), so it cannot work without this app. An app lists the folders of
such formats in its hooks, in the layout Frappe uses for print formats (`<folder>/<format>/<format>.json`),
as paths inside its package:

	printer_integration_command_print_formats = ["overhaul/command_print_format"]

The commands are in `<format>/<format>.jinja` beside the JSON. A format is created once, as an ordinary
(not standard) Print Format, so the business edits its commands in the desk and an update never
overwrites them. It keeps its app's module, so uninstalling that app removes it as usual.
"""

import os

import frappe

from printer_integration.printer_language import allow_raw_formats_without_html, make_printer_language_field

HOOK = "printer_integration_command_print_formats"
APP_NAME = "printer_integration"


def after_install() -> None:
	make_printer_language_field()
	allow_raw_formats_without_html()
	for app in frappe.get_installed_apps():
		install_formats(app)


def after_migrate() -> None:
	after_install()


def after_app_install(app_name: str) -> None:
	"""Another app was installed after this one."""
	if app_name != APP_NAME and APP_NAME in frappe.get_installed_apps():
		install_formats(app_name)


def before_uninstall() -> None:
	for app in frappe.get_installed_apps():
		for path in _format_files(app):
			name = frappe.get_file_json(path).get("name")
			if name and frappe.db.exists("Print Format", name):
				frappe.delete_doc("Print Format", name, force=True, ignore_permissions=True)


def install_formats(app: str) -> None:
	for path in _format_files(app):
		data = frappe.get_file_json(path)
		if frappe.db.exists("Print Format", data["name"]):
			continue
		data["raw_commands"] = frappe.read_file(path.removesuffix(".json") + ".jinja", raise_not_found=True)
		frappe.get_doc({**data, "standard": "No"}).insert(ignore_permissions=True)


def _format_files(app: str) -> list[str]:
	files = []
	for folder in frappe.get_hooks(HOOK, app_name=app):
		root = frappe.get_app_path(app, *folder.split("/"))
		if not os.path.isdir(root):
			continue
		for name in sorted(os.listdir(root)):
			path = os.path.join(root, name, f"{name}.json")
			if os.path.isfile(path):
				files.append(path)
	return files
