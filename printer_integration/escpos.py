"""Jinja helpers for ESC/POS receipt formats.

A receipt format's Raw Commands are its ESC/POS commands. These helpers write the control bytes by
name and keep user text to what a receipt printer prints:

	{{ escpos("init", "center", "bold", "double") }}{{ escpos_text(company) }}{{ escpos("normal", "bold_off") }}
	{{ escpos("left") }}{{ escpos_pair(_("Total"), printable_money(doc.grand_total, doc.currency)) }}
	{{ escpos("cut") }}
"""

import re
import textwrap

from frappe.utils import fmt_money, strip_html_tags

ESC = "\x1b"
GS = "\x1d"
COMMANDS = {
	"init": f"{ESC}@",
	"left": f"{ESC}a\x00",
	"center": f"{ESC}a\x01",
	"right": f"{ESC}a\x02",
	"bold": f"{ESC}E\x01",
	"bold_off": f"{ESC}E\x00",
	"double": f"{GS}!\x11",
	"normal": f"{GS}!\x00",
	# Two blank lines, so the last printed line clears the cutter, then a full cut.
	"cut": f"\n\n{GS}V\x42\x00",
}
# Barcode height 56 dots, module width 2, human-readable text below.
BARCODE_SETUP = f"{GS}h\x38{GS}w\x02{GS}H\x02"
# 80 mm paper with font A prints 48 characters per line.
COLUMNS = 48
MAX_BARCODE_LENGTH = 32
# Rupee signs, dashes and the middle dot, which receipt and label printers cannot print.
ASCII_REPLACEMENTS = (
	("\u20a8", "Rs."),
	("\u20b9", "Rs."),
	("\u2014", "-"),
	("\u2013", "-"),
	("\u00b7", " - "),
)


def escpos(*names: str) -> str:
	"""The ESC/POS commands named, in order: init, left, center, right, bold, bold_off, double, normal, cut."""
	return "".join(COMMANDS[name] for name in names)


def escpos_text(value, max_len: int | None = None) -> str:
	"""Value as one line of printable ASCII: receipt printers print only their code page, and control
	bytes in user text would be read as commands."""
	text = strip_html_tags(str(value or ""))
	for symbol, plain in ASCII_REPLACEMENTS:
		text = text.replace(symbol, plain)
	text = re.sub(r"[^\x20-\x7e]+", " ", text)
	text = re.sub(r"\s+", " ", text).strip()
	return text[:max_len] if max_len else text


def escpos_lines(value, columns: int = COLUMNS) -> list[str]:
	"""Value wrapped into lines of at most columns characters."""
	text = escpos_text(value)
	return textwrap.wrap(text, width=columns, break_long_words=True, break_on_hyphens=False) if text else []


def escpos_pair(left, right, columns: int = COLUMNS) -> str:
	"""Left and right text on one line; the left text is shortened when both do not fit."""
	left, right = escpos_text(left), escpos_text(right)
	if len(left) + len(right) + 1 > columns:
		left = left[: max(1, columns - len(right) - 1)]
	return left + " " * max(1, columns - len(left) - len(right)) + right


def escpos_barcode(value) -> str:
	"""GS k command for value as Code 128 (code set B), or an empty string when nothing is printable."""
	code = re.sub(r"[^\x20-\x7e]", "", str(value or "").strip())[:MAX_BARCODE_LENGTH]
	if not code:
		return ""
	payload = f"{{B{code}"
	return f"{BARCODE_SETUP}{GS}kI{chr(len(payload))}{payload}"


def printable_money(amount, currency: str | None = None) -> str:
	"""Amount with the Currency's symbol, or its code when the symbol is not ASCII (a receipt or label
	printer cannot print it). Set an ASCII symbol such as Rs. on the Currency to print the symbol."""
	text = fmt_money(amount, currency=currency)
	return text if text.isascii() else f"{currency or ''} {fmt_money(amount)}".strip()
