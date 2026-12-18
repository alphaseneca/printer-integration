"""Printer command formats of other apps, installed only while Printer Integration is installed.

A printer command format renders with this app's Jinja methods (`tspl_label`, `escpos_receipt`), so it cannot work
without this app. An app lists the folders of such formats in its hooks, in the layout Frappe uses
for print formats (`<folder>/<format>/<format>.json`), as paths inside its package:

	printer_integration_command_print_formats = ["overhaul/command_print_format"]

The formats keep their app's module, so uninstalling that app removes them as usual.
"""

import os

import frappe
from frappe.modules.import_file import import_file_by_path

from printer_integration.printer_language import make_printer_language_field

HOOK = "printer_integration_command_print_formats"
APP_NAME = "printer_integration"


def after_install() -> None:
	make_printer_language_field()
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
		import_file_by_path(path)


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
