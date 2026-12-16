"""CPCL labels (Zebra mobile printers), written from the label dict described in `label_layout`.

Commands from Zebra's CPCL Programming Guide for Link-OS-Enabled Printers (P1073699-001 Rev. A):
label session header (6.1), PAGE-WIDTH (6.20), TEXT (6.34) with the built-in fonts (8.2), LINE (6.17),
BARCODE 128 (6.2.1), BARCODE QR (6.2), FORM and PRINT (6.25). Print darkness is left to the printer: the
guide's TONE command changes it permanently.
"""

from typing import ClassVar

from printer_integration.label_layout import Font, LabelWriter

DOTS_PER_MM = 8

# Label fonts mapped to the built-in fixed-pitch CPCL fonts nearest in size (guide 8.2: font size,
# character width, character height in dots). Fonts 1, 4 and 5 are variable pitch and are not used.
FONTS = {
	("1", 1): Font("0 0", 8, 9),
	("1", 2): Font("0 2", 8, 18),
	("2", 1): Font("7 0", 12, 24),
	("2", 2): Font("7 1", 12, 48),
	("3", 1): Font("0 3", 16, 18),
	("3", 2): Font("0 5", 16, 36),
	("4", 1): Font("6 0", 28, 27),
}


class CpclWriter(LabelWriter):
	FONTS: ClassVar = FONTS

	def header(self, label: dict) -> list[str]:
		height = label["height_mm"] * DOTS_PER_MM
		return [f"! 0 200 200 {height} 1", f"PAGE-WIDTH {label['width_mm'] * DOTS_PER_MM}"]

	def footer(self, label: dict) -> list[str]:
		# FORM feeds to the next label's gap or mark when the label has printed.
		return ["FORM", "PRINT"]

	def text_command(self, x: int, y: int, font: Font, text: str) -> str:
		return f"TEXT {font.spec} {x} {y} {text}"

	def bar_command(self, x: int, y: int, width: int, height: int) -> list[str]:
		# A straight line grows right from x; thickness 0 is one dot.
		return [f"LINE {x} {y} {x} {y + height} {max(0, width - 1)}"]

	def code128_command(self, x: int, y: int, height: int, narrow: int, code: str) -> list[str]:
		# Type 128 chooses subsets A, B and C from the data; Code 128 takes no wide-to-narrow ratio.
		return [f"BARCODE 128 {narrow} 1 {height} {x} {y} {code}"]

	def qr_command(self, x: int, y: int, ecc: str, cell: int, data: str) -> list[str]:
		# Config: error correction letter, then A for automatic data mode.
		return [f"BARCODE QR {x} {y} M 2 U {cell}", f"{ecc}A,{data}", "ENDQR"]

	def clean_text(self, text: str) -> str:
		"""Without "!<", which starts a parameter insert (guide 11.2)."""
		return text.replace("!<", "! <")

	def barcode_value(self, value) -> str:
		return self.clean_text(super().barcode_value(value))

	def qr_data(self, value) -> str:
		"""Line breaks as CR LF; a line reading ENDQR would end the data, so it gets a leading space."""
		lines = super().qr_data(value).replace("\r\n", "\n").replace("\r", "\n").split("\n")
		return self.LINE_END.join(
			f" {line}" if line.startswith("ENDQR") else self.clean_text(line) for line in lines
		)


WRITER = CpclWriter()


def cpcl_label(label: dict) -> str:
	"""CPCL commands for label, each line ending in CR LF."""
	return WRITER.write(label)
