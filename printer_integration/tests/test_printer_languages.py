import re

import frappe
from frappe.tests import IntegrationTestCase

from printer_integration.cpcl import cpcl_label
from printer_integration.epl import epl_label
from printer_integration.escpos import COLUMNS, escpos_receipt
from printer_integration.raw_print_formats import _format_files
from printer_integration.tspl import _fit, chars_per_line, code128_modules, tspl_label
from printer_integration.zpl import zpl_label

LANE = 290


class TestEscPosReceipt(IntegrationTestCase):
	def test_receipt_fits_the_columns_and_strips_control_bytes(self):
		raw = escpos_receipt(
			[
				{"type": "heading", "text": "Lab 448"},
				{"type": "barcode", "value": "ACC-SINV-TEST-0001"},
				{"type": "pair", "left": "Customer: Walk-In <b>Customer</b>\x1b@", "right": "Sita Sharma"},
				{"type": "pair", "left": "Grand Total", "right": "NPR 200.00", "bold": True},
				{"type": "text", "text": "A" * 120},
				{"type": "rule"},
				{"type": "text", "text": "Thank you", "align": "center"},
			]
		)
		self.assertTrue(raw.startswith("\x1b@"))
		self.assertEqual(raw.count("\x1b@"), 1)
		self.assertIn("\x1dkI\x14{BACC-SINV-TEST-0001", raw)
		self.assertIn("\x1bE\x01Grand Total", raw)
		self.assertNotIn("<b>", raw)
		self.assertTrue(raw.endswith("\x1dV\x42\x00"))
		for line in raw.splitlines():
			if "\x1dkI" in line:
				continue
			text = re.sub(r"\x1b(?:@|a.|E.)|\x1d(?:V..|[hwH!].)", "", line)
			self.assertLessEqual(len(text), COLUMNS, text)

	def test_unknown_block_type_is_refused(self):
		self.assertRaises(ValueError, escpos_receipt, [{"type": "image"}])


class TestTsplLabel(IntegrationTestCase):
	def test_label_header_elements_and_line_endings(self):
		label = tspl_label(
			{
				"width_mm": 60,
				"height_mm": 40,
				"elements": [
					{"type": "bar", "x": 316, "y": 16, "width": 2, "height": 200},
					{
						"type": "text",
						"x": 16,
						"y": 184,
						"width": LANE,
						"align": "center",
						"text": 'Item "A"',
						"options": [{"font": "2"}],
					},
					{"type": "code128", "x": 16, "y": 80, "width": 312, "height": 96, "value": "10014234"},
					{
						"type": "qr",
						"x": 328,
						"y": 16,
						"width": 136,
						"bottom": 304,
						"data": 'BEGIN:VCARD\r\nFN:Lab "448"\r\nEND:VCARD',
						"caption": "Technical Support",
					},
				],
			}
		)
		self.assertTrue(
			label.startswith("SIZE 60 mm,40 mm\r\nGAP 3 mm,0 mm\r\nDIRECTION 0\r\nDENSITY 8\r\nCLS\r\n")
		)
		self.assertTrue(label.endswith("PRINT 1\r\n"))
		self.assertNotIn("\n", label.replace("\r\n", "").replace('\\["]', ""))
		self.assertIn("BAR 316,16,2,200", label)
		self.assertIn("\"Item 'A'\"", label)
		# 90 modules at 3 dots = 270 dots, centred in a 312-dot lane starting at x 16.
		self.assertIn('BARCODE 37,80,"128",96,0,0,3,6,"10014234"', label)
		self.assertIn('M2,"BEGIN:VCARD\r\nFN:Lab \\["]448\\["]\r\nEND:VCARD"', label)
		self.assertIn('"Technical"', label)

	def test_text_wraps_or_ends_in_ellipsis_within_the_lane(self):
		font, lines = _fit(
			{"text": "Shree Krishna Hardware & Electricals", "fonts": ["3", "2"], "max_lines": 2}, LANE
		)
		self.assertEqual((font, len(lines)), ("2", 2))
		self.assertTrue(lines[-1].endswith("..."))
		self.assertTrue(all(len(line) <= chars_per_line("2", LANE) for line in lines))
		self.assertEqual(_fit({"text": "Sita Sharma", "fonts": ["3", "2"]}, LANE), ("3", ["Sita Sharma"]))
		self.assertEqual(_fit({"text": "", "fonts": ["2"]}, LANE), ("2", []))

	def test_blocks_of_one_group_share_the_smaller_font(self):
		label = tspl_label(
			{
				"width_mm": 60,
				"height_mm": 40,
				"elements": [
					{
						"type": "stack",
						"x": 16,
						"y": 16,
						"width": LANE,
						"blocks": [
							{"text": "Fridge", "fonts": ["2", "1"], "group": "device"},
							{
								"text": "Air Conditioner (Split Inverter)",
								"fonts": ["2", "1"],
								"group": "device",
							},
						],
					}
				],
			}
		)
		self.assertIn('"1",0,1,1,"Fridge"', label)

	def test_code128_width_packs_digit_runs(self):
		self.assertEqual(code128_modules("ABC"), 11 * 5 + 13)
		self.assertEqual(code128_modules("100142"), 11 * (4 + 2) + 13)


class TestCpclLabel(IntegrationTestCase):
	def test_label_session_elements_and_line_endings(self):
		label = cpcl_label(
			{
				"width_mm": 60,
				"height_mm": 40,
				"elements": [
					{"type": "bar", "x": 316, "y": 16, "width": 2, "height": 200},
					{
						"type": "text",
						"x": 16,
						"y": 184,
						"width": LANE,
						"text": "Price !<DATE",
						"options": [{"font": "2"}],
					},
					{"type": "code128", "x": 16, "y": 80, "width": 312, "height": 96, "value": "10014234"},
					{
						"type": "qr",
						"x": 328,
						"y": 16,
						"width": 136,
						"bottom": 304,
						"data": "BEGIN:VCARD\nENDQR\r\nEND:VCARD",
						"caption": "Technical Support",
					},
				],
			}
		)
		self.assertTrue(label.startswith("! 0 200 200 320 1\r\nPAGE-WIDTH 480\r\n"))
		self.assertTrue(label.endswith("FORM\r\nPRINT\r\n"))
		self.assertNotIn("\n", label.replace("\r\n", ""))
		# A two-dot bar is a straight line one dot thicker than its base line.
		self.assertIn("LINE 316 16 316 216 1\r\n", label)
		self.assertIn("TEXT 7 0 16 184 Price ! <DATE\r\n", label)
		self.assertIn("BARCODE 128 3 1 96 37 80 10014234\r\n", label)
		# Only the closing line reads ENDQR; the one in the data is moved off the line start.
		self.assertIn("A,BEGIN:VCARD\r\n ENDQR\r\nEND:VCARD\r\nENDQR\r\n", label)
		self.assertEqual(label.count("\r\nENDQR\r\n"), 1)

	def test_text_fits_the_lane_in_cpcl_fonts(self):
		from printer_integration.cpcl import WRITER

		font, lines = WRITER._fit({"text": "Shree Krishna Hardware & Electricals", "fonts": ["3", "2"]}, LANE)
		self.assertTrue(all(len(line) * WRITER.font(font).width <= LANE for line in lines))


def _sample_label(text: str, value: str, data: str) -> dict:
	return {
		"width_mm": 60,
		"height_mm": 40,
		"elements": [
			{"type": "bar", "x": 316, "y": 16, "width": 2, "height": 200},
			{"type": "text", "x": 16, "y": 184, "width": LANE, "text": text, "options": [{"font": "2"}]},
			{"type": "code128", "x": 16, "y": 80, "width": 312, "height": 96, "value": value},
			{
				"type": "qr",
				"x": 328,
				"y": 16,
				"width": 136,
				"bottom": 304,
				"data": data,
				"caption": "Support",
			},
		],
	}


class TestZplLabel(IntegrationTestCase):
	def test_label_format_fields_and_escapes(self):
		label = zpl_label(_sample_label("A^B~C_D\\E", "10014234", "BEGIN:VCARD\r\nFN:A^B\r\nEND:VCARD"))
		self.assertTrue(label.startswith("^XA\r\n^PW480\r\n^LL320\r\n"))
		self.assertTrue(label.endswith("^PQ1\r\n^XZ\r\n"))
		self.assertIn("^FO316,16^GB2,200,2^FS", label)
		self.assertIn("^FO16,184^ADN,18,10^FH^FDA_5EB_7EC_5FD E^FS", label)
		self.assertIn("^FO37,80^BY3^BCN,96,N,N,N,A^FH^FD10014234^FS", label)
		self.assertRegex(label, r"\^BQN,2,\d,[LM]\^FH\^FD[LM]A,BEGIN:VCARD_0D_0AFN:A_5EB_0D_0AEND:VCARD\^FS")
		# Field data never holds a raw command prefix or line break.
		for line in label.split("\r\n"):
			for field in line.split("^FD")[1:]:
				self.assertNotRegex(field.split("^FS")[0], r"[\^~\r\n]")


class TestEplLabel(IntegrationTestCase):
	def test_label_commands_escapes_and_no_qr(self):
		label = epl_label(_sample_label('Item "A" \\ B', '100"14', "BEGIN:VCARD"))
		self.assertTrue(label.startswith("\r\nN\r\nq480\r\nQ320,24\r\n"))
		self.assertTrue(label.endswith("P1\r\n"))
		self.assertIn("LO316,16,2,200\r\n", label)
		self.assertIn('A16,184,0,3,1,1,N,"Item \\"A\\" \\\\ B"\r\n', label)
		self.assertIn('0,1,3,6,96,N,"100\\"14"\r\n', label)
		# The guide offers QR only on Japanese models, so neither the code nor its caption prints.
		self.assertNotIn("VCARD", label)
		self.assertNotIn("Support", label)


class TestRawPrintFormats(IntegrationTestCase):
	def test_formats_listed_by_installed_apps_are_installed(self):
		for app in frappe.get_installed_apps():
			for path in _format_files(app):
				name = frappe.get_file_json(path)["name"]
				self.assertTrue(frappe.db.exists("Print Format", name), name)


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
