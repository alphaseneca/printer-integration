"""ESC/POS receipts: other apps describe a receipt as a list of blocks, this module writes the commands.

Print formats call `escpos_receipt(blocks)` through the Jinja hook, so an app that ships a receipt never
writes printer commands itself. Each block is a dict with a "type":

- heading: text in bold, double size, centred, wrapped to half the columns
- text: one wrapped paragraph; "align" left or center, "bold" optional
- pair: "left" and "right" on one line, right-aligned; "bold" optional
- rule: a full-width dashed line
- barcode: "value" as a centred Code 128 barcode
"""

import re
import textwrap

from frappe.utils import strip_html_tags

ESC = "\x1b"
GS = "\x1d"
INIT = f"{ESC}@"
ALIGN = {"left": f"{ESC}a\x00", "center": f"{ESC}a\x01"}
BOLD_ON = f"{ESC}E\x01"
BOLD_OFF = f"{ESC}E\x00"
DOUBLE_SIZE = f"{GS}!\x11"
NORMAL_SIZE = f"{GS}!\x00"
# Barcode height 56 dots, module width 2, human-readable text below.
BARCODE_SETUP = f"{GS}h\x38{GS}w\x02{GS}H\x02"
FEED_AND_CUT = f"\n\n\n{GS}V\x42\x00"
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


def printable_text(value, max_len: int | None = None) -> str:
	"""Value as one line of printable ASCII: receipt printers print only their code page, and control
	bytes in user text would be read as commands."""
	text = strip_html_tags(str(value or ""))
	for symbol, plain in ASCII_REPLACEMENTS:
		text = text.replace(symbol, plain)
	text = re.sub(r"[^\x20-\x7e]+", " ", text)
	text = re.sub(r"\s+", " ", text).strip()
	return text[:max_len] if max_len else text


def escpos_receipt(blocks: list[dict], columns: int = COLUMNS) -> str:
	"""ESC/POS command stream for blocks, ending with a paper feed and cut."""
	lines = [INIT]
	for block in blocks:
		lines.extend(_render_block(block, columns))
	return "\n".join(lines) + FEED_AND_CUT


def _render_block(block: dict, columns: int) -> list[str]:
	kind = block.get("type")
	if kind == "heading":
		wrapped = wrap(block.get("text"), columns // 2)
		return [ALIGN["center"] + BOLD_ON + DOUBLE_SIZE + "\n".join(wrapped) + NORMAL_SIZE + BOLD_OFF]
	if kind == "text":
		wrapped = wrap(block.get("text"), columns)
		return [_styled(ALIGN[block.get("align") or "left"], line, block.get("bold")) for line in wrapped]
	if kind == "pair":
		line = pair(block.get("left"), block.get("right"), columns)
		return [_styled(ALIGN["left"], line, block.get("bold"))]
	if kind == "rule":
		return [ALIGN["left"] + "-" * columns]
	if kind == "barcode":
		barcode = code128(block.get("value"))
		return [ALIGN["center"] + barcode] if barcode else []
	raise ValueError(f"Unknown receipt block type: {kind}")


def _styled(align: str, text: str, bold) -> str:
	return f"{align}{BOLD_ON}{text}{BOLD_OFF}" if bold else f"{align}{text}"


def pair(left, right, columns: int = COLUMNS) -> str:
	"""Left and right text on one line; the left text is shortened when both do not fit."""
	left, right = printable_text(left), printable_text(right)
	if len(left) + len(right) + 1 > columns:
		left = left[: max(1, columns - len(right) - 1)]
	return left + " " * max(1, columns - len(left) - len(right)) + right


def wrap(text, columns: int = COLUMNS) -> list[str]:
	cleaned = printable_text(text)
	if not cleaned:
		return []
	return textwrap.wrap(cleaned, width=columns, break_long_words=True, break_on_hyphens=False)


def code128(value) -> str:
	"""GS k command for value as Code 128 (code set B), or an empty string when nothing is printable."""
	code = re.sub(r"[^\x20-\x7e]", "", str(value or "").strip())[:MAX_BARCODE_LENGTH]
	if not code:
		return ""
	payload = f"{{B{code}"
	return f"{BARCODE_SETUP}{GS}kI{chr(len(payload))}{payload}"
