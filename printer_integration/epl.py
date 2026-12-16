"""EPL labels (Zebra/Eltron EPL2 printers), written from the label dict described in `label_layout`.

Commands from Zebra's EPL Programming Guide (14245L-003 Rev. A): N (after a line feed), q, Q, A with the
fixed-pitch fonts 1-4 at 203 dpi, LO, B (Code 128 auto) and P. Each line ends in LF; the printer ignores
the CR before it. Print darkness is left to the printer.

QR codes are left out: the guide offers its QR command (b ... Q) only on Japanese printer models, and
documents no other way to print one.
"""

from typing import ClassVar

from printer_integration.label_layout import Font, LabelWriter

DOTS_PER_MM = 8

# Label fonts mapped to EPL's fixed-pitch fonts at 203 dpi (A command: font 1 8x12 dots at 20.3 cpi,
# 3 12x20 at 14.5 cpi, 4 14x24 at 12.7 cpi; the pitch is 203 dpi over cpi). The spec is font,
# horizontal multiplier, vertical multiplier. Font 5 prints upper case only and is not used.
FONTS = {
	("1", 1): Font("1,1,1", 10, 12),
	("1", 2): Font("1,1,2", 10, 24),
	("2", 1): Font("3,1,1", 14, 20),
	("2", 2): Font("3,1,2", 14, 40),
	("3", 1): Font("4,1,1", 16, 24),
	("3", 2): Font("4,1,2", 16, 48),
	("4", 1): Font("3,2,2", 28, 40),
}


class EplWriter(LabelWriter):
	FONTS: ClassVar = FONTS

	def header(self, label: dict) -> list[str]:
		# The empty first line is the line feed the guide sends before N.
		return [
			"",
			"N",
			f"q{label['width_mm'] * DOTS_PER_MM}",
			f"Q{label['height_mm'] * DOTS_PER_MM},{label.get('gap_mm', 3) * DOTS_PER_MM}",
		]

	def footer(self, label: dict) -> list[str]:
		return ["P1"]

	def text_command(self, x: int, y: int, font: Font, text: str) -> str:
		return f'A{x},{y},0,{font.spec},N,"{escaped(text)}"'

	def bar_command(self, x: int, y: int, width: int, height: int) -> list[str]:
		return [f"LO{x},{y},{width},{height}"]

	def code128_command(self, x: int, y: int, height: int, narrow: int, code: str) -> list[str]:
		# Type 1 is Code 128 with automatic A, B and C modes; its wide bar width is not used (min 2).
		return [f'B{x},{y},0,1,{narrow},{max(2, narrow * 2)},{height},N,"{escaped(code)}"']

	def _qr(self, element: dict) -> list[str]:
		return []


def escaped(text: str) -> str:
	"""Backslash makes the next character literal, so a quote or backslash in data is preceded by one."""
	return text.replace("\\", "\\\\").replace('"', '\\"')


WRITER = EplWriter()


def epl_label(label: dict) -> str:
	"""EPL commands for label, each line ending in CR LF."""
	return WRITER.write(label)
