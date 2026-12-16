"""TSPL labels (TSC printers and TSPL clones), written from the label dict described in `label_layout`.

Print formats call `tspl_label(label)` through the Jinja hook, so an app that ships a label never writes
printer commands itself. Commands from the TSC TSPL/TSPL2 Programming Manual.
"""

from typing import ClassVar

from printer_integration.label_layout import Font, LabelWriter, code128_modules, fit_qr, qr_modules

# Character width and height in dots of the bitmap fonts (TSC TSPL/TSPL2 manual, TEXT command).
FONT_SIZES = {"1": (8, 12), "2": (12, 20), "3": (16, 24), "4": (24, 32)}
# The manual notes that font pitch differs between TSPL and TSPL2 printers: lines are fitted with this
# many extra dots per character, so text never reaches the next lane.
PITCH_ALLOWANCE = 2

__all__ = ["code128_modules", "fit_qr", "qr_modules", "tspl_label"]


class TsplWriter(LabelWriter):
	FONTS: ClassVar = {
		(name, scale): Font(name, width + PITCH_ALLOWANCE, height * scale, scale)
		for name, (width, height) in FONT_SIZES.items()
		for scale in (1, 2)
	}

	def header(self, label: dict) -> list[str]:
		return [
			f"SIZE {label['width_mm']} mm,{label['height_mm']} mm",
			f"GAP {label.get('gap_mm', 3)} mm,0 mm",
			"DIRECTION 0",
			f"DENSITY {label.get('density', 8)}",
			"CLS",
		]

	def footer(self, label: dict) -> list[str]:
		return ["PRINT 1"]

	def text_command(self, x: int, y: int, font: Font, text: str) -> str:
		return f'TEXT {x},{y},"{font.spec}",0,1,{font.y_scale},"{text}"'

	def bar_command(self, x: int, y: int, width: int, height: int) -> list[str]:
		return [f"BAR {x},{y},{width},{height}"]

	def code128_command(self, x: int, y: int, height: int, narrow: int, code: str) -> list[str]:
		return [f'BARCODE {x},{y},"128",{height},0,0,{narrow},{narrow * 2},"{code}"']

	def qr_command(self, x: int, y: int, ecc: str, cell: int, data: str) -> list[str]:
		return [f'QRCODE {x},{y},{ecc},{cell},A,0,M2,"{data}"']

	def clean_text(self, text: str) -> str:
		"""Without the quote and backslash that end a TSPL string."""
		return text.replace('"', "'").replace("\\", " ")

	def barcode_value(self, value) -> str:
		return super().barcode_value(str(value or "").replace('"', ""))

	def qr_data(self, value) -> str:
		"""QRCODE content keeps CR LF (allowed by the TSPL manual); quotes become \\["]."""
		return super().qr_data(value).replace('"', '\\["]')


WRITER = TsplWriter()


def tspl_label(label: dict) -> str:
	"""TSPL commands for label, each line ending in CR LF."""
	return WRITER.write(label)


def printable_text(value, max_len: int = 120) -> str:
	return WRITER.printable_text(value, max_len)


def chars_per_line(font: str, width: int) -> int:
	return WRITER.chars_per_line(font, width)


def _fit(block: dict, width: int) -> tuple[str, list[str]]:
	return WRITER._fit(block, width)
