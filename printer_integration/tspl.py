"""Jinja helpers for TSPL label formats (TSC printers and TSPL clones).

A label format's Raw Commands are its TSPL commands (TSC TSPL/TSPL2 Programming Manual), placed in dots
at 203 dpi (8 dots per mm). These helpers keep text to what the printer prints, and place text, Code 128
barcodes and QR codes by their printed width, which a template cannot know:

	TEXT {{ tspl_center(name, "3", 16, 290) }},16,"3",0,1,1,"{{ name }}"
	{%- set code = tspl_barcode(doc.name, 290) %}
	BARCODE {{ 16 + code.offset }},80,"128",96,0,0,{{ code.narrow }},{{ code.narrow * 2 }},"{{ code.value }}"
"""

import re
import textwrap

import frappe
from pyqrcode import create

from printer_integration.escpos import escpos_text

# Character width and height in dots of the bitmap fonts (TSC TSPL/TSPL2 manual, TEXT command). The
# manual notes that font pitch differs between TSPL and TSPL2 printers: widths carry 2 extra dots, so
# fitted text never reaches the next lane.
FONT_WIDTHS = {"1": 10, "2": 14, "3": 18, "4": 26}
MAX_TEXT_LENGTH = 120
MAX_BARCODE_LENGTH = 32


def tspl_text(value, max_len: int = MAX_TEXT_LENGTH) -> str:
	"""Value as printable ASCII without the quote and backslash that end a TSPL string."""
	text = escpos_text(value).replace('"', "'").replace("\\", " ")
	return re.sub(r"\s+", " ", text).strip()[:max_len]


def tspl_chars(font: str, width: int) -> int:
	"""Characters of font that fit in width dots."""
	return width // FONT_WIDTHS[str(font)]


def tspl_font(value, fonts: list[str], width: int, lines: int = 1) -> str:
	"""The first of fonts (largest first) in which value fits on lines lines of width dots, else the last."""
	text = tspl_text(value)
	for font in fonts:
		if len(textwrap.wrap(text, tspl_chars(font, width), break_long_words=True)) <= lines:
			return font
	return fonts[-1]


def tspl_lines(value, font: str, width: int, max_lines: int = 1) -> list[str]:
	"""Value wrapped to width dots in font, at most max_lines lines, the last ending in "..." when text
	is left over."""
	per_line = tspl_chars(font, width)
	wrapped = textwrap.wrap(tspl_text(value), per_line, break_long_words=True)
	if len(wrapped) > max_lines:
		rest = " ".join(wrapped[max_lines - 1 :])
		wrapped = [*wrapped[: max_lines - 1], rest[: per_line - 3].rstrip() + "..."]
	return wrapped


def tspl_center(text, font: str, x: int, width: int) -> int:
	"""X at which text in font is centred within x and width dots."""
	return x + max(0, width - len(str(text or "")) * FONT_WIDTHS[str(font)]) // 2


def tspl_barcode(value, width: int) -> frappe._dict:
	"""Code 128 of value in the widest module (1 to 3 dots) that fits width: value, narrow (module
	width) and offset (dots from the left of width that centre it)."""
	code = re.sub(r"[^\x20-\x7e]", "", str(value or "")).replace('"', "").strip()[:MAX_BARCODE_LENGTH]
	modules = code128_modules(code)
	narrow = next((n for n in (3, 2) if modules * n <= width), 1)
	return frappe._dict(value=code, narrow=narrow, offset=max(0, width - modules * narrow) // 2)


def tspl_qr(value, max_size: int) -> frappe._dict:
	"""QR code of value within max_size dots: data (quotes escaped for QRCODE), ecc, cell (1 to 4 dots)
	and size in dots. Larger cells scan better than more error correction, so L is used when it allows
	a larger cell than M."""
	data = re.sub(r"[^\x20-\x7e\r\n]+", " ", str(value or ""))
	options = [(ecc, 17 + 4 * create(data, error=ecc, encoding="utf-8").version) for ecc in ("M", "L")]
	ecc, modules = max(options, key=lambda option: max_size // option[1])
	cell = max(1, min(4, max_size // modules))
	return frappe._dict(data=data.replace('"', '\\["]'), ecc=ecc, cell=cell, size=modules * cell)


def code128_modules(code: str) -> int:
	"""Upper bound of Code 128 modules: digit runs of 4+ pack two per symbol (subset C) plus a switch."""
	symbols = 0
	for run in re.findall(r"\d+|\D+", code):
		symbols += (len(run) + 1) // 2 + 1 if run.isdigit() and len(run) >= 4 else len(run)
	return 11 * (symbols + 2) + 13
