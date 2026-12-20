import pathlib
import socket
import socketserver
import threading
import time
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from printer_integration import api
from printer_integration.api import (
	get_doctype_trigger_metadata,
	get_print_format_mode,
	get_printer_for_print,
	has_app_permission,
	print_raw,
	save_printer,
	send_test_print,
)
from printer_integration.printer_integration.doctype.print_trigger_rule.print_trigger_rule import (
	RULES_CACHE_KEY,
)
from printer_integration.transport import build_test_payload, send_raw_to_printer


class _RecordingTCPHandler(socketserver.BaseRequestHandler):
	def handle(self):
		chunks = []
		while True:
			data = self.request.recv(4096)
			if not data:
				break
			chunks.append(data)
		self.server.received.append(b"".join(chunks))


class _RecordingTCPServer(socketserver.TCPServer):
	allow_reuse_address = True

	def __init__(self, server_address):
		self.received: list[bytes] = []
		super().__init__(server_address, _RecordingTCPHandler)


def _erpnext_installed() -> bool:
	"""Printer Integration needs only Frappe; the Sales Invoice checks run when ERPNext is present."""
	return "erpnext" in frappe.get_installed_apps()


def _make_printer(**kwargs):
	doc = frappe.get_doc(
		{
			"doctype": "Network Printer",
			"printer_name": kwargs.pop("printer_name", f"_Test Printer {frappe.generate_hash(length=5)}"),
			"host": kwargs.pop("host", "192.168.1.203"),
			"port": kwargs.pop("port", 9100),
			"enabled": kwargs.pop("enabled", 1),
			"is_default": kwargs.pop("is_default", 0),
			**kwargs,
		}
	)
	doc.insert(ignore_permissions=True)
	return doc


def _make_raw_pf(name: str, doc_type: str = "ToDo", raw_commands: str = "RAW:{{ doc.name }}"):
	return frappe.get_doc(
		{
			"doctype": "Print Format",
			"name": name,
			"doc_type": doc_type,
			"module": "Printer Integration",
			"custom_format": 1,
			"raw_printing": 1,
			"raw_commands": raw_commands,
		}
	).insert(ignore_permissions=True)


def _make_user(roles: list[str], user_type: str = "System User"):
	return frappe.get_doc(
		{
			"doctype": "User",
			"email": f"printer_test_{frappe.generate_hash(length=6)}@example.com",
			"first_name": "Printer",
			"last_name": "Tester",
			"user_type": user_type,
			"send_welcome_email": 0,
			"roles": [{"role": role} for role in roles],
		}
	).insert(ignore_permissions=True)


class TestPrinterIntegration(IntegrationTestCase):
	def test_ssrf_and_hardware_validation_blocks_unsafe_ips_and_bounds(self):
		unsafe_hosts = (
			"127.0.0.1",
			"169.254.169.254",
			"100.64.0.1",
			"8.8.8.8",
			"0.0.0.0",
			"224.0.0.1",
			"255.255.255.255",
			"192.168.1.255",
			"::ffff:127.0.0.1",
			"printer.evil.com",
			"127.0.0.1\n192.168.1.1",
		)
		for bad_ip in unsafe_hosts:
			with self.assertRaises(frappe.ValidationError, msg=bad_ip):
				_make_printer(host=bad_ip)

		for bad_port in (0, -1, 70000):
			with self.assertRaises(frappe.ValidationError, msg=bad_port):
				_make_printer(port=bad_port)

		for bad in (
			{"timeout_seconds": 0},
			{"timeout_seconds": 99},
			{"paper_width_mm": 10},
			{"paper_height_mm": 600},
			{"gap_mm": -1},
			{"density": 16},
		):
			with self.assertRaises(frappe.ValidationError, msg=str(bad)):
				_make_printer(**bad)

		ok_lan = _make_printer(host="192.168.1.203", port=9100)
		self.assertEqual(ok_lan.host, "192.168.1.203")
		self.assertEqual(ok_lan.timeout_seconds, 5)

	def test_all_whitelisted_apis_are_post_only_and_reject_type_confusion(self):
		endpoints = [
			api.get_doctype_trigger_metadata,
			api.get_print_format_mode,
			api.get_printer_for_print,
			api.list_printers,
			api.save_printer,
			api.send_test_print,
			api.print_raw,
		]
		for fn in endpoints:
			methods = list(frappe.allowed_http_methods_for_whitelisted_func.get(fn, []))
			self.assertEqual(methods, ["POST"], fn.__name__)

		for bad_arg in ({"doctype": "ToDo"}, ["ToDo"], 123):
			with self.assertRaises((frappe.ValidationError, frappe.FrappeTypeError)):
				get_doctype_trigger_metadata(bad_arg)
			with self.assertRaises((frappe.ValidationError, frappe.FrappeTypeError)):
				get_printer_for_print(doctype=bad_arg)
			with self.assertRaises((frappe.ValidationError, frappe.FrappeTypeError)):
				print_raw(bad_arg, "x", "y")
			with self.assertRaises((frappe.ValidationError, frappe.FrappeTypeError)):
				send_test_print(bad_arg)

	def test_rbac_blocks_guest_website_user_and_unprivileged_enumeration(self):
		printer = _make_printer(printer_name="_Test Priv Printer", is_default=1)
		private_pf = _make_raw_pf(
			"_Test Restricted Format Guard", doc_type="Network Printer", raw_commands="PRN:{{ doc.name }}"
		)
		todo = frappe.get_doc({"doctype": "ToDo", "description": "Admin only todo"}).insert(
			ignore_permissions=True
		)
		todo_pf = _make_raw_pf("_Test Admin ToDo PF", doc_type="ToDo")
		website_user = _make_user([], user_type="Website User")
		self.addCleanup(lambda: frappe.set_user("Administrator"))

		for unpriv in ("Guest", website_user.name):
			frappe.set_user(unpriv)
			self.assertFalse(has_app_permission())
			with self.assertRaises(frappe.PermissionError):
				get_printer_for_print()
			with self.assertRaises(frappe.PermissionError):
				get_doctype_trigger_metadata("ToDo")
			with self.assertRaises(frappe.PermissionError):
				save_printer("_Unauthorized", "192.168.1.203")
			with self.assertRaises(frappe.PermissionError):
				send_test_print(printer.name)
			with self.assertRaises(frappe.PermissionError):
				print_raw("ToDo", todo.name, todo_pf.name)

		if not _erpnext_installed():
			return
		sales_pf = _make_raw_pf("_Test Sales Format", doc_type="Sales Invoice")
		# Accounts User reads Sales Invoices in standard ERPNext; Sales User does not.
		accounts_user = _make_user(["Accounts User"])
		frappe.set_user(accounts_user.name)
		self.assertFalse(has_app_permission())
		# An Accounts User cannot enumerate Print Format metadata for Network Printer.
		self.assertEqual(get_print_format_mode(private_pf.name)["raw_printing"], 0)
		# An Accounts User can inspect Sales Invoice raw print formats and resolve the printer.
		self.assertEqual(get_print_format_mode(sales_pf.name)["raw_printing"], 1)
		self.assertTrue(get_printer_for_print(doctype="Sales Invoice")["configured"])
		with self.assertRaises(frappe.PermissionError):
			save_printer("_NoWrite", "192.168.1.203")
		with self.assertRaises(frappe.PermissionError):
			send_test_print(printer.name)
		with self.assertRaises(frappe.PermissionError):
			get_doctype_trigger_metadata("ToDo")
		# Without access to Administrator's ToDo, printing it is blocked.
		todo.reload()
		if not todo.has_permission("print"):
			with self.assertRaises(frappe.PermissionError):
				print_raw("ToDo", todo.name, todo_pf.name)

	def test_one_default_per_language_and_a_listed_format_prints_on_its_printer(self):
		p1 = _make_printer(printer_name="_Test Default A", is_default=1)
		p2 = _make_printer(printer_name="_Test Default B", is_default=1)
		p1.reload()
		self.assertEqual(p1.is_default, 0)
		self.assertEqual(p2.is_default, 1)

		label_default = _make_printer(printer_name="_Test Default Label", printer_type="TSPL", is_default=1)
		p2.reload()
		self.assertEqual((p2.is_default, label_default.is_default), (1, 1))

		scoped_pf = _make_raw_pf("_Test Scoped Format")
		scoped = _make_printer(
			printer_name="_Test Scoped Format",
			host="10.0.0.45",
			print_formats=[{"print_format": scoped_pf.name}],
			is_default=0,
		)
		res = get_printer_for_print(doctype="ToDo", print_format=scoped_pf.name)
		self.assertTrue(res["configured"])
		self.assertEqual(res["printer"]["name"], scoped.name)

	def test_print_raw_validates_format_doctype_copies_and_payload_limits(self):
		printer = _make_printer(printer_name="_Test Guard Printer", is_default=1)
		todo = frappe.get_doc({"doctype": "ToDo", "description": "Guard test"}).insert(
			ignore_permissions=True
		)
		html_pf = frappe.get_doc(
			{
				"doctype": "Print Format",
				"name": "_Test Guard HTML PF",
				"doc_type": "ToDo",
				"module": "Printer Integration",
				"custom_format": 1,
				"raw_printing": 0,
				"html": "<div>{{ doc.name }}</div>",
			}
		).insert(ignore_permissions=True)
		note_pf = _make_raw_pf("_Test Guard Note", doc_type="Note")
		todo_pf = _make_raw_pf("_Test Guard ToDo", doc_type="ToDo")

		for bad_copies in (0, -1, 6, 100):
			with self.assertRaises(frappe.ValidationError):
				print_raw("ToDo", todo.name, todo_pf.name, printer_name=printer.name, copies=bad_copies)

		with self.assertRaises(frappe.ValidationError):
			print_raw("ToDo", todo.name, html_pf.name, printer_name=printer.name)

		with self.assertRaises(frappe.ValidationError):
			print_raw("ToDo", todo.name, note_pf.name, printer_name=printer.name)

		with self.assertRaises(frappe.ValidationError):
			send_raw_to_printer(printer, "X" * (513 * 1024), copies=1)

	def test_control_bytes_stripped_in_test_payloads_and_tcp_relays_exact_bytes(self):
		printer = _make_printer(
			printer_name='Counter"\x1b@\x1dV^XA',
			host="192.168.1.203",
			port=9100,
			printer_type="TSPL",
			paper_width_mm=60,
			paper_height_mm=40,
			gap_mm=3,
			direction="1",
			density=9,
		)
		tspl_payload = build_test_payload(printer)
		self.assertNotIn("\x1b", tspl_payload)
		self.assertNotIn("^XA", tspl_payload)
		self.assertIn("SIZE 60 mm,40 mm\r\n", tspl_payload)
		self.assertIn("DIRECTION 1\r\n", tspl_payload)
		self.assertTrue(tspl_payload.endswith("PRINT 1\r\n"))

		from printer_integration.transport import apply_printer_options

		self.assertEqual(apply_printer_options(printer, "CLS\nPRINT 1\n"), b"CLS\r\nPRINT 1\r\n")
		# A rendered template loses its last line break; the printer still gets the last command.
		self.assertEqual(apply_printer_options(printer, "CLS\nPRINT 1"), b"CLS\r\nPRINT 1\r\n")

		esc_printer = _make_printer(
			printer_name="_Test Server TCP Printer",
			host="192.168.1.203",
			port=9100,
			printer_type="ESC/POS",
			open_cash_drawer=1,
			cut_paper=0,
			is_default=1,
		)
		raw_pf = _make_raw_pf(
			"_Test ToDo TCP",
			doc_type="ToDo",
			raw_commands="\x1b@TODO:{{ doc.name }}\n\n\x1dV\x42\x00",
		)
		todo = frappe.get_doc({"doctype": "ToDo", "description": "Direct TCP test"}).insert(
			ignore_permissions=True
		)

		srv = _RecordingTCPServer(("127.0.0.1", 0))
		listen_port = srv.server_address[1]
		thread = threading.Thread(target=srv.serve_forever, daemon=True)
		thread.start()
		real_connect = socket.create_connection
		seen_targets = []

		def guarded_connect(address, timeout=None, *args, **kwargs):
			seen_targets.append((address, timeout))
			return real_connect(("127.0.0.1", listen_port), timeout=timeout)

		try:
			with patch("printer_integration.transport.socket.create_connection", side_effect=guarded_connect):
				res_test = send_test_print(esc_printer.name)
				res_raw = print_raw("ToDo", todo.name, raw_pf.name, printer_name=esc_printer.name)
			deadline = time.monotonic() + 2.0
			while len(srv.received) < 2 and time.monotonic() < deadline:
				time.sleep(0.02)
		finally:
			srv.shutdown()
			srv.server_close()

		self.assertTrue(res_test["ok"])
		self.assertTrue(res_raw["printed"])
		self.assertEqual(seen_targets, [(("192.168.1.203", 9100), 5), (("192.168.1.203", 9100), 5)])
		self.assertEqual(len(srv.received), 2)
		self.assertIn(b"Server LAN Test OK (80mm)", srv.received[0])
		# cut_paper=0 strips trailing cut, open_cash_drawer=1 appends ESC p kick pulse.
		self.assertEqual(srv.received[1], f"\x1b@TODO:{todo.name}\n\n\x1bp\x00\x19\xfa".encode("latin1"))

	def test_doctype_trigger_metadata_returns_dropdown_fields_and_values(self):
		todo_meta = get_doctype_trigger_metadata("ToDo")
		field_names = [f["value"] for f in todo_meta["fields"]]
		self.assertIn("status", field_names)
		self.assertEqual(todo_meta["default_watch_field"], "status")
		self.assertIn("Closed", todo_meta["values_by_field"]["status"])

		if _erpnext_installed():
			sinv_meta = get_doctype_trigger_metadata("Sales Invoice")
			self.assertIn("docstatus", [f["value"] for f in sinv_meta["fields"]])
			self.assertEqual(len(sinv_meta["values_by_field"]["docstatus"]), 3)

		with self.assertRaises(frappe.ValidationError):
			get_doctype_trigger_metadata("Print Trigger Target")

	def test_trigger_rule_validation_and_multi_printer_server_dispatch(self):
		self.addCleanup(lambda: frappe.cache.delete_value(RULES_CACHE_KEY))
		self.addCleanup(lambda: setattr(frappe.flags, "printer_integration_fired", None))

		esc_printer = _make_printer(
			printer_name="_Test Counter ESC", host="192.168.1.203", printer_type="ESC/POS"
		)
		tspl_printer = _make_printer(
			printer_name="_Test Sticker TSPL",
			host="192.168.1.204",
			printer_type="TSPL",
			paper_width_mm=60,
			paper_height_mm=40,
		)
		disabled_printer = _make_printer(printer_name="_Test Disabled Trigger", enabled=0)
		esc_pf = _make_raw_pf(
			"_Test ToDo ESC", doc_type="ToDo", raw_commands="ESC:{{ doc.name }}:{{ doc.status }}"
		)
		tspl_pf = _make_raw_pf(
			"_Test ToDo TSPL", doc_type="ToDo", raw_commands="TSPL:{{ doc.name }}:{{ doc.status }}"
		)
		other_pf = _make_raw_pf("_Test Note Wrong DocType", doc_type="Note")

		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "Print Trigger Rule",
					"rule_name": "_Bad Disabled Printer",
					"target_doctype": "ToDo",
					"trigger_on": "On Create",
					"targets": [{"printer": disabled_printer.name, "print_format": esc_pf.name, "copies": 1}],
				}
			).insert(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "Print Trigger Rule",
					"rule_name": "_Bad Wrong DocType PF",
					"target_doctype": "ToDo",
					"trigger_on": "On Create",
					"targets": [{"printer": esc_printer.name, "print_format": other_pf.name, "copies": 1}],
				}
			).insert(ignore_permissions=True)

		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "Print Trigger Rule",
					"rule_name": "_Bad Too Many Targets",
					"target_doctype": "ToDo",
					"trigger_on": "On Create",
					"targets": [
						{"printer": esc_printer.name, "print_format": esc_pf.name, "copies": 1}
						for _ in range(6)
					],
				}
			).insert(ignore_permissions=True)

		frappe.get_doc(
			{
				"doctype": "Print Trigger Rule",
				"rule_name": "_Test ToDo Closed Dual Server Print",
				"enabled": 1,
				"target_doctype": "ToDo",
				"trigger_on": "Field Value Changes",
				"watch_field": "status",
				"from_value": "Open",
				"target_value": "Closed",
				"targets": [
					{"printer": esc_printer.name, "print_format": esc_pf.name, "copies": 1},
					{"printer": tspl_printer.name, "print_format": tspl_pf.name, "copies": 2},
				],
			}
		).insert(ignore_permissions=True)
		frappe.cache.delete_value(RULES_CACHE_KEY)

		dispatched = []

		def _fake_send(printer, raw_commands, copies=1):
			dispatched.append((printer.name, printer.host, printer.printer_type, raw_commands, copies))
			return len(raw_commands) * copies

		with patch("printer_integration.triggers.send_raw_to_printer", side_effect=_fake_send):
			todo = frappe.get_doc({"doctype": "ToDo", "description": "Server trigger test", "status": "Open"})
			todo.insert(ignore_permissions=True)
			self.assertEqual(dispatched, [])

			frappe.flags.printer_integration_fired = None
			todo.status = "Closed"
			todo.save(ignore_permissions=True)

			self.assertEqual(len(dispatched), 2)
			self.assertEqual(
				dispatched[0],
				(esc_printer.name, "192.168.1.203", "ESC/POS", f"ESC:{todo.name}:Closed", 1),
			)
			self.assertEqual(
				dispatched[1],
				(tspl_printer.name, "192.168.1.204", "TSPL", f"TSPL:{todo.name}:Closed", 2),
			)

			frappe.flags.printer_integration_fired = None
			todo.description = "Already closed edit"
			todo.save(ignore_permissions=True)
			self.assertEqual(len(dispatched), 2)

			# Only Open -> Closed prints; Cancelled -> Closed does not.
			other = frappe.get_doc({"doctype": "ToDo", "description": "Other path", "status": "Cancelled"})
			other.insert(ignore_permissions=True)
			frappe.flags.printer_integration_fired = None
			other.status = "Closed"
			other.save(ignore_permissions=True)
			self.assertEqual(len(dispatched), 2)

			# A save by someone who cannot read the document (a courier's webhook) still prints.
			unread = frappe.get_doc({"doctype": "ToDo", "description": "Guest path", "status": "Open"})
			unread.insert(ignore_permissions=True)
			frappe.flags.printer_integration_fired = None
			frappe.set_user("Guest")
			self.addCleanup(lambda: frappe.set_user("Administrator"))
			unread.status = "Closed"
			unread.save(ignore_permissions=True)
			frappe.set_user("Administrator")
			self.assertEqual(len(dispatched), 4)
			self.assertEqual(dispatched[2][3], f"ESC:{unread.name}:Closed")

		incomplete = frappe.get_doc(
			{
				"doctype": "Print Trigger Rule",
				"rule_name": "_Bad No From Value",
				"target_doctype": "ToDo",
				"trigger_on": "Field Value Changes",
				"watch_field": "status",
				"target_value": "Closed",
				"targets": [{"printer": esc_printer.name, "print_format": esc_pf.name, "copies": 1}],
			}
		)
		self.assertRaises(frappe.ValidationError, incomplete.insert, ignore_permissions=True)

	def test_print_override_js_blocks_qz_dialog_and_routes_raw_to_server(self):
		js_path = pathlib.Path(__file__).resolve().parents[1] / "public" / "js" / "print_override.js"
		js_text = js_path.read_text()
		self.assertIn("printer_setting_dialog", js_text)
		self.assertIn("open_setup_dialog", js_text)
		self.assertIn("window.printer_integration.print_raw", js_text)
		self.assertNotIn("qz", js_text.lower())


class TestPrintedBytes(IntegrationTestCase):
	"""What the printer receives through the real Print button path (render, then send), not a
	hand-written string: Frappe's template rendering drops the template's last line break."""

	def test_a_tspl_format_reaches_the_printer_with_every_command_line_ended(self):
		frappe.db.delete("Network Printer")
		_make_printer(printer_type="TSPL", is_default=1, host="192.168.1.230")
		pf = _make_raw_pf(
			f"_Test Sticker {frappe.generate_hash(length=5)}",
			raw_commands='SIZE 60 mm,40 mm\nCLS\nTEXT 16,16,"2",0,1,1,"{{ doc.name }}"\nPRINT 1\n',
		)
		todo = frappe.get_doc({"doctype": "ToDo", "description": "sticker"}).insert(ignore_permissions=True)

		sent = []

		class Printer:
			def __enter__(self):
				return self

			def __exit__(self, *args):
				return False

			def settimeout(self, timeout):
				pass

			def sendall(self, data):
				sent.append(data)

		with patch("printer_integration.transport.socket.create_connection", return_value=Printer()):
			api.print_raw("ToDo", todo.name, pf.name)

		payload = b"".join(sent)
		self.assertTrue(payload.endswith(b"PRINT 1\r\n"), payload[-20:])
		self.assertNotIn(b"\n", payload.replace(b"\r\n", b""))
