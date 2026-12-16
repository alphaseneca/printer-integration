import re
import socket

import frappe
from frappe import _
from frappe.utils import cint

from printer_integration.printer_integration.doctype.network_printer.network_printer import (
	validate_lan_printer_ip,
	validate_printer_port,
)

MAX_PAYLOAD_BYTES = 512 * 1024
MAX_COPIES = 5
LABEL_PRINTER_TYPES = ("TSPL", "ZPL", "EPL", "DPL", "CPCL")
RECEIPT_PRINTER_TYPE = "ESC/POS"
DOTS_PER_MM = 8


def _sanitize_label(value: str) -> str:
	"""Strip control bytes and command delimiters so printer names cannot inject printer commands."""
	cleaned = re.sub(r'[\x00-\x1f\x7f-\x9f^~"\\]+', " ", str(value or "Printer"))
	return re.sub(r"\s+", " ", cleaned).strip()[:40] or "Printer"


def apply_printer_options(printer, raw_commands: str) -> bytes:
	"""Apply configured hardware options (cut, cash drawer kick) and encode raw commands to bytes."""
	out = str(raw_commands or "")
	ptype = (
		printer.get("printer_type") if hasattr(printer, "get") else getattr(printer, "printer_type", None)
	) or RECEIPT_PRINTER_TYPE
	if ptype in LABEL_PRINTER_TYPES:
		out = re.sub(r"(?<!\r)\n", "\r\n", out)
	elif ptype == RECEIPT_PRINTER_TYPE:
		cut_val = printer.get("cut_paper") if hasattr(printer, "get") else getattr(printer, "cut_paper", 1)
		if cut_val is not None and cint(cut_val) == 0:
			out = re.sub(r"\x1dV[\x00\x01\x41\x42]\x00?$", "", out)
		drawer_val = (
			printer.get("open_cash_drawer")
			if hasattr(printer, "get")
			else getattr(printer, "open_cash_drawer", 0)
		)
		if cint(drawer_val) == 1 and "\x1bp" not in out:
			out += "\x1bp\x00\x19\xfa"

	raw_bytes = bytearray()
	for ch in out:
		code = ord(ch)
		if code <= 0xFF:
			raw_bytes.append(code)
		else:
			raw_bytes.extend(ch.encode("utf-8"))
	return bytes(raw_bytes)


def build_test_payload(printer) -> str:
	"""Build a printer-language-specific test payload from Network Printer settings."""
	name = _sanitize_label(getattr(printer, "printer_name", None) or "Printer")
	host = validate_lan_printer_ip(getattr(printer, "host", ""))
	port = validate_printer_port(getattr(printer, "port", 9100))
	ptype = getattr(printer, "printer_type", None) or RECEIPT_PRINTER_TYPE
	is_label = ptype in LABEL_PRINTER_TYPES
	width = cint(getattr(printer, "paper_width_mm", None)) or (60 if is_label else 80)
	height = cint(getattr(printer, "paper_height_mm", None)) or (40 if is_label else 0)
	gap = cint(getattr(printer, "gap_mm", 3)) if getattr(printer, "gap_mm", None) is not None else 3
	direction = "1" if str(getattr(printer, "direction", "0")) == "1" else "0"
	density = cint(getattr(printer, "density", 8)) if getattr(printer, "density", None) is not None else 8

	if ptype == "TSPL":
		return (
			f"SIZE {width} mm,{height} mm\r\n"
			f"GAP {gap} mm,0 mm\r\n"
			f"DIRECTION {direction}\r\n"
			f"DENSITY {density}\r\n"
			"CLS\r\n"
			f'TEXT 30,30,"2",0,1,1,"{name}"\r\n'
			f'TEXT 30,80,"2",0,1,1,"{host}:{port} TSPL {width}x{height}mm"\r\n'
			"PRINT 1\r\n"
		)
	if ptype == "ZPL":
		return f"^XA^MD{density}^FO30,30^A0N,28,28^FD{name}^FS^FO30,70^A0N,24,24^FD{host}:{port} ZPL {width}x{height}mm^FS^XZ\n"
	if ptype == "EPL":
		w_dots = width * DOTS_PER_MM
		h_dots = height * DOTS_PER_MM
		g_dots = gap * DOTS_PER_MM
		return (
			f"\nN\nq{w_dots}\nQ{h_dots},{g_dots}\n"
			f"D{min(15, density)}\n"
			f'A30,30,0,3,1,1,N,"{name}"\n'
			f'A30,80,0,2,1,1,N,"{host}:{port} EPL {width}x{height}mm"\n'
			"P1\n"
		)
	if ptype == "DPL":
		return (
			f"\x02L\nD11\nH{min(20, max(0, density))}\n"
			f"121100001000030{name}\n"
			f"121100000600030{host}:{port} DPL {width}x{height}mm\n"
			"Q0001\nE\n"
		)
	if ptype == "CPCL":
		return f"! 0 200 200 {max(120, height * DOTS_PER_MM)} 1\nTEXT 4 0 30 40 {name}\nTEXT 4 0 30 90 {host}:{port} CPCL OK\nPRINT\n"
	if ptype == "Raw":
		return f"{name}\n{host}:{port}\nServer LAN Raw Test OK\n\n\n"
	return f"\x1b@\x1ba\x01{name}\n{host}:{port}\nServer LAN Test OK ({width}mm)\n\n\n\x1dVB\x00"


def send_raw_to_printer(printer, raw_commands: str, copies: int = 1) -> int:
	"""Open a direct server-side TCP socket to a validated LAN printer and transmit raw bytes."""
	if not isinstance(raw_commands, str):
		frappe.throw(_("Raw print commands must be a string."))
	host = validate_lan_printer_ip(printer.host)
	port = validate_printer_port(printer.port)
	timeout = max(1, min(15, cint(getattr(printer, "timeout_seconds", 5)) or 5))
	repeat = cint(copies)
	if not (1 <= repeat <= MAX_COPIES):
		frappe.throw(_("Copies must be between 1 and {0}.").format(MAX_COPIES))

	payload = apply_printer_options(printer, raw_commands)
	if not payload:
		frappe.throw(_("Nothing to print because the rendered payload is empty."))
	if len(payload) > MAX_PAYLOAD_BYTES:
		frappe.throw(_("Print payload exceeds the 512 KB size limit."))

	total = 0
	try:
		for _i in range(repeat):
			with socket.create_connection((host, port), timeout=timeout) as sock:
				sock.settimeout(timeout)
				sock.sendall(payload)
			total += len(payload)
	except OSError as exc:
		frappe.throw(
			_(
				"Could not connect to LAN printer {0}:{1} from the server ({2}). Verify printer power, network cable, IP address, and server LAN connectivity."
			).format(host, port, str(exc))
		)
	return total
