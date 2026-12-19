import frappe
from frappe.tests import IntegrationTestCase

from printer_integration.command_print_formats import _format_files
from printer_integration.company_contact import vcard
from printer_integration.escpos import COLUMNS, escpos, escpos_barcode, escpos_lines, escpos_pair, escpos_text
from printer_integration.tspl import (
	code128_modules,
	tspl_barcode,
	tspl_center,
	tspl_font,
	tspl_lines,
	tspl_qr,
	tspl_text,
)

TEMPLATE = """{{ escpos("init", "center", "bold") }}{{ escpos_text(name) }}{{ escpos("bold_off") }}
{% for line in escpos_lines(note) -%}
{{ escpos("left") }}{{ line }}
{% endfor -%}
{{ escpos("left") }}{{ escpos_pair(_("Total"), printable_money(200, "NPR")) }}
{{ escpos("center") }}{{ escpos_barcode(code) }}
{{ escpos("cut") }}"""


class TestEscPos(IntegrationTestCase):
	def test_text_is_printable_ascii_without_html_or_control_bytes(self):
		self.assertEqual(
			escpos_text("Walk-In <b>Customer</b>\x1b@ \u20a8 5\u2014ok"), "Walk-In Customer @ Rs. 5-ok"
		)
		self.assertEqual(escpos_text("A" * 60, 10), "A" * 10)

	def test_lines_and_pairs_fit_the_columns(self):
		self.assertTrue(all(len(line) <= COLUMNS for line in escpos_lines("word " * 40)))
		self.assertEqual(escpos_lines(""), [])
		pair = escpos_pair("Customer: " + "x" * 60, "Sita Sharma")
		self.assertEqual(len(pair), COLUMNS)
		self.assertTrue(pair.endswith(" Sita Sharma"))

	def test_named_commands_and_barcode(self):
		self.assertEqual(escpos("init", "center", "bold"), "\x1b@\x1ba\x01\x1bE\x01")
		self.assertEqual(escpos("cut"), "\n\n\x1dV\x42\x00")
		self.assertRaises(KeyError, escpos, "image")
		self.assertIn("\x1dkI\x14{BACC-SINV-TEST-0001", escpos_barcode("ACC-SINV-TEST-0001"))
		self.assertEqual(escpos_barcode("\u0915"), "")

	def test_a_template_renders_with_the_helpers(self):
		raw = frappe.render_template(
			TEMPLATE, {"name": "Lab \x1b@448", "note": "Thank you " * 8, "code": "R-1"}
		)
		self.assertTrue(raw.startswith("\x1b@\x1ba\x01\x1bE\x01Lab @448\x1bE\x00\n"))
		self.assertEqual(raw.count("\x1b@"), 1)
		self.assertIn("Total", raw)
		self.assertIn("200.00", raw)
		self.assertIn("\x1dkI\x05{BR-1", raw)
		self.assertTrue(raw.endswith("\n\n\n\x1dV\x42\x00"))


class TestTspl(IntegrationTestCase):
	def test_text_cannot_end_a_tspl_string(self):
		self.assertEqual(tspl_text('Item "A" \\ B'), "Item 'A' B")

	def test_font_and_lines_fit_the_lane(self):
		self.assertEqual(tspl_font("Short", ["3", "2"], 290), "3")
		self.assertEqual(tspl_font("Himalaya Service Centre", ["3", "2"], 290), "2")
		self.assertEqual(tspl_font("x" * 40, ["3", "2"], 290, lines=2), "2")
		lines = tspl_lines("word " * 30, "2", 290, 2)
		self.assertEqual(len(lines), 2)
		self.assertTrue(lines[-1].endswith("..."))
		self.assertTrue(all(len(line) <= 290 // 14 for line in lines))

	def test_text_barcode_and_qr_are_centred_in_the_lane(self):
		self.assertEqual(tspl_center("ABCD", "2", 16, 290), 16 + (290 - 4 * 14) // 2)
		code = tspl_barcode('10014234"', 312)
		self.assertEqual(code.value, "10014234")
		self.assertEqual(code.narrow, 3)
		self.assertEqual(code.offset, (312 - code128_modules("10014234") * 3) // 2)
		qr = tspl_qr('BEGIN:VCARD\r\nFN:"Lab"\r\nEND:VCARD', 136)
		self.assertLessEqual(qr.size, 136)
		self.assertIn('\\["]Lab\\["]', qr.data)

	def test_code128_width_packs_digit_runs(self):
		self.assertEqual(code128_modules("ABC"), 11 * 5 + 13)
		self.assertEqual(code128_modules("100142"), 11 * (4 + 2) + 13)


class TestCompanyContact(IntegrationTestCase):
	def test_vcard_escapes_values(self):
		self.assertEqual(
			vcard({"name": 'Lab; "448", Ltd', "phones": ["9801234567", "01-5551234"]}),
			"BEGIN:VCARD\r\nVERSION:3.0\r\n"
			'N:Lab\\; "448"\\, Ltd;;;;\r\nFN:Lab\\; "448"\\, Ltd\r\n'
			"TEL:9801234567\r\nTEL:01-5551234\r\nEND:VCARD",
		)


class TestCommandPrintFormats(IntegrationTestCase):
	def test_formats_listed_by_installed_apps_are_editable_and_kept_on_migrate(self):
		from printer_integration.command_print_formats import after_migrate

		paths = [path for app in frappe.get_installed_apps() for path in _format_files(app)]
		for path in paths:
			name = frappe.get_file_json(path)["name"]
			self.assertEqual(frappe.db.get_value("Print Format", name, "standard"), "No", name)
		if not paths:
			return
		name = frappe.get_file_json(paths[0])["name"]
		frappe.db.set_value("Print Format", name, "raw_commands", "edited")
		after_migrate()
		self.assertEqual(frappe.db.get_value("Print Format", name, "raw_commands"), "edited")
		frappe.db.rollback()


class TestPrinterLanguage(IntegrationTestCase):
	def test_a_label_format_goes_to_a_label_printer_not_the_default_receipt_printer(self):
		from printer_integration.api import _select_printer_doc
		from printer_integration.tests.test_printer_integration import _make_printer, _make_raw_pf

		frappe.db.delete("Network Printer")
		receipt_printer = _make_printer(printer_type="ESC/POS", is_default=1, host="192.168.1.210")
		label_printer = _make_printer(printer_type="TSPL", host="192.168.1.211")
		label_format = _make_raw_pf(f"_Test Label {frappe.generate_hash(length=5)}")
		label_format.db_set("printer_language", "TSPL")
		receipt_format = _make_raw_pf(f"_Test Receipt {frappe.generate_hash(length=5)}")
		receipt_format.db_set("printer_language", "ESC/POS")
		any_format = _make_raw_pf(f"_Test Any {frappe.generate_hash(length=5)}")

		self.assertEqual(_select_printer_doc(label_format.name).name, label_printer.name)
		self.assertEqual(_select_printer_doc(receipt_format.name).name, receipt_printer.name)
		self.assertEqual(_select_printer_doc(any_format.name).name, receipt_printer.name)
		self.assertRaises(
			frappe.ValidationError, _select_printer_doc, label_format.name, receipt_printer.name
		)

		shelf_printer = _make_printer(printer_type="TSPL", host="192.168.1.213")
		shelf_printer.append("print_formats", {"print_format": label_format.name})
		shelf_printer.save(ignore_permissions=True)
		self.assertEqual(_select_printer_doc(label_format.name).name, shelf_printer.name)
		self.assertEqual(_select_printer_doc(any_format.name).name, receipt_printer.name)

		receipt_printer.append("print_formats", {"print_format": label_format.name})
		self.assertRaises(frappe.ValidationError, receipt_printer.save, ignore_permissions=True)

		label_printer.db_set("enabled", 0)
		shelf_printer.db_set("enabled", 0)
		self.assertIsNone(_select_printer_doc(label_format.name))

	def test_a_trigger_rule_refuses_a_printer_of_another_language(self):
		from printer_integration.tests.test_printer_integration import _make_printer, _make_raw_pf

		receipt_printer = _make_printer(printer_type="ESC/POS", host="192.168.1.212")
		label_format = _make_raw_pf(f"_Test Label {frappe.generate_hash(length=5)}")
		label_format.db_set("printer_language", "TSPL")
		rule = frappe.get_doc(
			{
				"doctype": "Print Trigger Rule",
				"rule_name": f"_Test Rule {frappe.generate_hash(length=5)}",
				"target_doctype": "ToDo",
				"trigger_on": "On Create",
				"targets": [
					{"printer": receipt_printer.name, "print_format": label_format.name, "copies": 1}
				],
			}
		)
		self.assertRaises(frappe.ValidationError, rule.insert, ignore_permissions=True)

	def test_each_sticker_keeps_the_printer_it_was_set_up_with(self):
		from printer_integration.api import _select_printer_doc, save_printer
		from printer_integration.tests.test_printer_integration import _make_raw_pf

		frappe.db.delete("Network Printer")
		item_sticker = _make_raw_pf(f"_Test Item Sticker {frappe.generate_hash(length=5)}")
		device_sticker = _make_raw_pf(f"_Test Device Sticker {frappe.generate_hash(length=5)}")
		for pf in (item_sticker, device_sticker):
			pf.db_set("printer_language", "TSPL")

		save_printer("_Item Labels", "192.168.1.220", printer_type="TSPL", print_format=item_sticker.name)
		save_printer("_Device Labels", "192.168.1.222", printer_type="TSPL", print_format=device_sticker.name)

		# The last one saved is the TSPL default, yet each format keeps its own printer.
		self.assertEqual(_select_printer_doc(item_sticker.name).host, "192.168.1.220")
		self.assertEqual(_select_printer_doc(device_sticker.name).host, "192.168.1.222")

		# Setting the item sticker up on the other printer moves it there.
		save_printer("_Device Labels", "192.168.1.222", printer_type="TSPL", print_format=item_sticker.name)
		self.assertEqual(_select_printer_doc(item_sticker.name).host, "192.168.1.222")

	def test_a_raw_format_needs_no_html(self):
		from printer_integration.command_print_formats import after_install

		after_install()
		html = frappe.get_meta("Print Format").get_field("html")
		self.assertEqual(html.mandatory_depends_on, "eval:doc.custom_format && !doc.raw_printing")
