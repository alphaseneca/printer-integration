"""ZPL labels (Zebra printers), written from the label dict described in `label_layout`.

Commands from Zebra's ZPL II, ZBI 2, Set-Get-Do, Mirror, WML Programming Guide (P1134473-11EN Rev A):
^XA/^XZ, ^PW, ^LL, ^FO (upper-left corner of the field), ^A with the bitmap fonts of Table 31 (8 dot/mm)
and the intercharacter gaps of Table 29, ^GB, ^BY, ^BC, ^BQ, ^FH, ^FD/^FS and ^PQ. Print darkness is left
to the printer.
"""

from typing import ClassVar

from printer_integration.label_layout import Font, LabelWriter

DOTS_PER_MM = 8

# Label fonts mapped to ZPL's fixed-pitch bitmap fonts (Table 31: H x W at 203 dpi; Table 29: gap).
# A bitmap font scales in whole multiples of its matrix; the pitch is the character width plus the gap,
# both multiplied, so a scaled line is never wider than fitted.
FONTS = {
	("1", 1): Font("AN,9,5", 5 + 1, 9),
	("1", 2): Font("AN,18,5", 5 + 1, 18),
	("2", 1): Font("DN,18,10", 10 + 2, 18),
	("2", 2): Font("DN,36,10", 10 + 2, 36),
	("3", 1): Font("FN,26,13", 13 + 3, 26),
	("3", 2): Font("FN,52,13", 13 + 3, 52),
	("4", 1): Font("DN,36,20", (10 + 2) * 2, 36),
}

# With ^FH the field data takes _ plus two hex digits for any byte, so the command prefixes ^ and ~,
# the indicator itself and line breaks are written as hex.
HEX_ESCAPES = {"_": "_5F", "^": "_5E", "~": "_7E", "\r": "_0D", "\n": "_0A"}


class ZplWriter(LabelWriter):
	FONTS: ClassVar = FONTS

	def header(self, label: dict) -> list[str]:
		return [
			"^XA",
			f"^PW{label['width_mm'] * DOTS_PER_MM}",
			f"^LL{label['height_mm'] * DOTS_PER_MM}",
		]

	def footer(self, label: dict) -> list[str]:
		return ["^PQ1", "^XZ"]

	def text_command(self, x: int, y: int, font: Font, text: str) -> str:
		return f"^FO{x},{y}^A{font.spec}^FH^FD{hex_escaped(text)}^FS"

	def bar_command(self, x: int, y: int, width: int, height: int) -> list[str]:
		# A border as thick as the shorter side fills the box.
		return [f"^FO{x},{y}^GB{width},{height},{min(width, height)}^FS"]

	def code128_command(self, x: int, y: int, height: int, narrow: int, code: str) -> list[str]:
		# Mode A (automatic) takes the full ASCII set and shifts to subset C on runs of four digits.
		return [f"^FO{x},{y}^BY{narrow}^BCN,{height},N,N,N,A^FH^FD{hex_escaped(code)}^FS"]

	def qr_command(self, x: int, y: int, ecc: str, cell: int, data: str) -> list[str]:
		# Model 2, magnification = cell; field data: error correction letter, A (automatic input), comma.
		return [f"^FO{x},{y}^BQN,2,{cell},{ecc}^FH^FD{ecc}A,{hex_escaped(data)}^FS"]

	def clean_text(self, text: str) -> str:
		"""Without the backslash, which character set 0 does not print as one."""
		return text.replace("\\", " ")


def hex_escaped(text: str) -> str:
	return "".join(HEX_ESCAPES.get(char, char) for char in text)


WRITER = ZplWriter()


def zpl_label(label: dict) -> str:
	"""ZPL commands for label, one field per line."""
	return WRITER.write(label)
