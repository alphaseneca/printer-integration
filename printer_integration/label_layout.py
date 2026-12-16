"""Label layout shared by every label printer language.

Other apps describe a label once, as a dict, and each language module (`tspl`, `cpcl`, ...) writes it in
its own commands. Positions and sizes are in dots (8 dots per mm at 203 dpi). A label is a dict:

- width_mm, height_mm, gap_mm (default 3), density (default 8, used where the language sets it per label)
- elements: a list of dicts with a "type":
  - bar: a filled rectangle at x, y of width and height
  - text: "text" in the first of "options" ({font, y, y_scale}) that fits on one line within x and
    width, else the last option shortened; "align" left or center
  - stack: "blocks" of text flowing down from x, y within width; see `_stack`
  - code128: "value" as a Code 128 barcode centred within x and width, at y with height
  - qr: "data" as a QR code with an optional "caption", centred as one block within x, width and
    y to bottom

Fonts are named "1" (smallest) to "4" (largest), with the character sizes of TSPL's bitmap fonts. Each
language maps them to its own nearest fixed-pitch font, so a label fits the same way in every language.
"""

import re
import textwrap
from typing import ClassVar, NamedTuple

from pyqrcode import create

from printer_integration import escpos

MAX_TEXT_LENGTH = 120
MAX_BARCODE_LENGTH = 32


class Font(NamedTuple):
	"""A language's font: how its text command names it, and the dots each character takes."""

	spec: str
	width: int
	height: int
	y_scale: int = 1


class LabelWriter:
	"""One label language. Subclasses set FONTS and write the commands; the layout is shared."""

	LINE_END = "\r\n"
	# Keyed by (label font, y_scale); a scale the language lacks falls back to scale 1.
	FONTS: ClassVar[dict[tuple[str, int], Font]] = {}

	def write(self, label: dict) -> str:
		lines = self.header(label)
		for element in label.get("elements") or []:
			lines.extend(self._element(element))
		lines.extend(self.footer(label))
		return self.LINE_END.join(lines) + self.LINE_END

	# Commands, written by each language.

	def header(self, label: dict) -> list[str]:
		raise NotImplementedError

	def footer(self, label: dict) -> list[str]:
		raise NotImplementedError

	def text_command(self, x: int, y: int, font: Font, text: str) -> str:
		raise NotImplementedError

	def bar_command(self, x: int, y: int, width: int, height: int) -> list[str]:
		raise NotImplementedError

	def code128_command(self, x: int, y: int, height: int, narrow: int, code: str) -> list[str]:
		raise NotImplementedError

	def qr_command(self, x: int, y: int, ecc: str, cell: int, data: str) -> list[str]:
		raise NotImplementedError

	def printable_text(self, value, max_len: int = MAX_TEXT_LENGTH) -> str:
		"""Value as one line of printable ASCII, safe inside the language's text command."""
		text = self.clean_text(escpos.printable_text(value))
		return re.sub(r"\s+", " ", text).strip()[:max_len]

	def clean_text(self, text: str) -> str:
		"""Printable ASCII made safe for the language's text command."""
		return text

	def barcode_value(self, value) -> str:
		"""Code 128 data: printable ASCII only."""
		return re.sub(r"[^\x20-\x7e]", "", str(value or "")).strip()

	def qr_data(self, value) -> str:
		"""QR content: printable ASCII and line breaks."""
		return re.sub(r"[^\x20-\x7e\r\n]+", " ", str(value or ""))

	# Layout, the same in every language.

	def font(self, name: str, y_scale: int = 1) -> Font:
		return self.FONTS.get((name, y_scale)) or self.FONTS[(name, 1)]

	def chars_per_line(self, font: str, width: int) -> int:
		return width // self.font(font).width

	def _element(self, element: dict) -> list[str]:
		kind = element.get("type")
		if kind == "bar":
			return self.bar_command(element["x"], element["y"], element["width"], element["height"])
		if kind == "text":
			return self._text(element)
		if kind == "stack":
			return self._stack(element)
		if kind == "code128":
			return self._code128(element)
		if kind == "qr":
			return self._qr(element)
		raise ValueError(f"Unknown label element type: {kind}")

	def _text(self, element: dict) -> list[str]:
		text = self.printable_text(element.get("text"))
		if not text:
			return []
		options = element["options"]
		chosen = next(
			(o for o in options if len(text) <= self.chars_per_line(o["font"], element["width"])), None
		)
		if not chosen:
			chosen = options[-1]
			text = text[: self.chars_per_line(chosen["font"], element["width"])]
		font = self.font(chosen["font"], chosen.get("y_scale", 1))
		y = chosen.get("y", element.get("y"))
		return [self._placed_text(element["x"], element["width"], y, font, text, element.get("align"))]

	def _stack(self, element: dict) -> list[str]:
		"""Blocks of text flowing down from y. Each block has "text", "fonts" (largest first),
		"max_lines", "fit_lines" (lines a larger font may take, default 1), "gap" above it when it prints,
		and "group": blocks of one group print in the same font, the smallest any of them needs."""
		width, blocks = element["width"], element["blocks"]
		fitted = [self._fit(block, width) for block in blocks]
		group_fonts = {}
		for block, (font, _wrapped) in zip(blocks, fitted, strict=True):
			if group := block.get("group"):
				group_fonts[group] = max(group_fonts.get(group, font), font, key=block["fonts"].index)

		lines, y = [], element["y"]
		for block, (font, wrapped) in zip(blocks, fitted, strict=True):
			group_font = group_fonts.get(block.get("group"))
			if group_font and group_font != font:
				font, wrapped = self._fit({**block, "fonts": [group_font]}, width)
			y += block.get("gap", 0) if wrapped else 0
			for line in wrapped:
				lines.append(
					self._placed_text(element["x"], width, y, self.font(font), line, element.get("align"))
				)
				y += self.font(font).height + element.get("line_gap", 2)
		return lines

	def _fit(self, block: dict, width: int) -> tuple[str, list[str]]:
		"""The first font whose lines fit in fit_lines, else the last font on max_lines, the last line
		ending in "..." when text is left over."""
		text = self.printable_text(block.get("text"))
		fit_lines = block.get("fit_lines", 1)
		for font in block["fonts"]:
			wrapped = textwrap.wrap(text, self.chars_per_line(font, width), break_long_words=True)
			if len(wrapped) <= fit_lines:
				return font, wrapped
		per_line = self.chars_per_line(font, width)
		max_lines = block.get("max_lines", 1)
		if len(wrapped) > max_lines:
			rest = " ".join(wrapped[max_lines - 1 :])
			wrapped = [*wrapped[: max_lines - 1], rest[: per_line - 3].rstrip() + "..."]
		return font, wrapped

	def _placed_text(self, x: int, width: int, y: int, font: Font, text: str, align=None) -> str:
		"""Text centred by the font's character width, so every printer places it the same way."""
		if align == "center":
			x += max(0, width - len(text) * font.width) // 2
		return self.text_command(x, y, font, text)

	def _code128(self, element: dict) -> list[str]:
		"""Code 128 in the widest module (1 to 3 dots) that fits; no human-readable line, the label prints
		the code as text where it wants it."""
		code = self.barcode_value(element.get("value"))[:MAX_BARCODE_LENGTH]
		if not code:
			return []
		modules = code128_modules(code)
		width = element["width"]
		narrow = next((n for n in (3, 2) if modules * n <= width), 1)
		x = element["x"] + max(0, width - modules * narrow) // 2
		return self.code128_command(x, element["y"], element["height"], narrow, code)

	def _qr(self, element: dict) -> list[str]:
		"""QR code and caption centred as one block. Caption options: caption_font (default "2"),
		caption_y_scale, caption_gap above the caption, caption_line_height."""
		data = self.qr_data(element.get("data"))
		if not data.strip():
			return []
		x, width, top, bottom = element["x"], element["width"], element["y"], element["bottom"]
		font_name = element.get("caption_font", "2")
		font = self.font(font_name, element.get("caption_y_scale", 1))
		line_height = element.get("caption_line_height") or font.height + 2
		caption = textwrap.wrap(
			self.printable_text(element.get("caption"), 34), self.chars_per_line(font_name, width)
		)[:2]
		caption_gap = element.get("caption_gap", 6)
		caption_height = caption_gap + len(caption) * line_height if caption else 0
		ecc, cell, size = fit_qr(data, min(width, bottom - top - caption_height))
		y = top + (bottom - top - size - caption_height) // 2

		lines = self.qr_command(x + (width - size) // 2, y, ecc, cell, data)
		caption_y = y + size + caption_gap
		for i, line in enumerate(caption):
			lines.append(self._placed_text(x, width, caption_y + i * line_height, font, line, "center"))
		return lines


def code128_modules(code: str) -> int:
	"""Upper bound of Code 128 modules: digit runs of 4+ pack two per symbol (subset C) plus a switch."""
	symbols = 0
	for run in re.findall(r"\d+|\D+", code):
		symbols += (len(run) + 1) // 2 + 1 if run.isdigit() and len(run) >= 4 else len(run)
	return 11 * (symbols + 2) + 13


def qr_modules(data: str, ecc: str = "M") -> int:
	"""Number of modules per side of the QR code for data."""
	return 17 + 4 * create(data, error=ecc, encoding="utf-8").version


def fit_qr(data: str, max_size: int) -> tuple[str, int, int]:
	"""ECC level, cell width (1 to 4 dots) and side in dots of the largest QR code for data within
	max_size. Larger cells scan better than more error correction, so L is used when it allows a larger
	cell than M. The size is that of byte mode, the least compact mode, so a printer that encodes the
	data itself makes a code of this size or smaller."""
	options = [(ecc, qr_modules(data, ecc)) for ecc in ("M", "L")]
	ecc, modules = max(options, key=lambda option: max_size // option[1])
	cell = max(1, min(4, max_size // modules))
	return ecc, cell, modules * cell
