import ipaddress

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from printer_integration.printer_language import check_printer_language

RFC1918_NETWORKS = (
	ipaddress.IPv4Network("10.0.0.0/8"),
	ipaddress.IPv4Network("172.16.0.0/12"),
	ipaddress.IPv4Network("192.168.0.0/16"),
)


def validate_lan_printer_ip(host: str) -> str:
	"""Accept only RFC1918 private LAN IPv4 host addresses (blocks SSRF to public, CGNAT, loopback, link-local, or broadcast IPs)."""
	if not isinstance(host, str):
		frappe.throw(_("IP Address must be a string containing a private LAN IPv4 address."))

	raw = host.strip()
	try:
		addr = ipaddress.IPv4Address(raw)
	except ipaddress.AddressValueError:
		frappe.throw(_("IP Address must be a valid private LAN IPv4 address (for example, 192.168.1.203)."))

	if (
		not any(addr in net for net in RFC1918_NETWORKS)
		or addr.is_loopback
		or addr.is_link_local
		or addr.is_multicast
		or addr.is_reserved
		or addr.is_unspecified
		or addr.packed[-1] == 255
	):
		frappe.throw(_("IP Address must be a private LAN IPv4 address (10.x, 172.16-31.x, or 192.168.x)."))
	return str(addr)


def validate_printer_port(port) -> int:
	port_num = cint(port)
	if not (1 <= port_num <= 65535):
		frappe.throw(_("Printer Port must be between 1 and 65535 (typically 9100)."))
	return port_num


class NetworkPrinter(Document):
	def validate(self):
		self.host = validate_lan_printer_ip(self.host)
		self.port = validate_printer_port(self.port)

		timeout = cint(self.get("timeout_seconds")) if self.get("timeout_seconds") is not None else 5
		if not (1 <= timeout <= 15):
			frappe.throw(_("Timeout (Seconds) must be between 1 and 15."))
		self.timeout_seconds = timeout

		width = cint(self.paper_width_mm) or 80
		if not (20 <= width <= 250):
			frappe.throw(_("Paper Width (mm) must be between 20 and 250."))
		self.paper_width_mm = width

		height = cint(self.paper_height_mm)
		if not (0 <= height <= 500):
			frappe.throw(_("Paper Height (mm) must be between 0 and 500."))
		self.paper_height_mm = height

		gap = cint(self.gap_mm) if self.gap_mm is not None else 3
		if not (0 <= gap <= 30):
			frappe.throw(_("Label Gap (mm) must be between 0 and 30."))
		self.gap_mm = gap

		density = cint(self.density) if self.density is not None else 8
		if not (0 <= density <= 15):
			frappe.throw(_("Density must be between 0 and 15."))
		self.density = density

		self._validate_print_formats()

	def _validate_print_formats(self):
		"""Each format prints on one printer only, and only on a printer of its language."""
		seen = set()
		for row in self.print_formats:
			if row.print_format in seen:
				frappe.throw(_("Print Format {0} is listed twice.").format(row.print_format))
			seen.add(row.print_format)
			pf = frappe.db.get_value(
				"Print Format", row.print_format, ["raw_printing", "disabled"], as_dict=True
			)
			if not pf or cint(pf.disabled):
				frappe.throw(_("Print Format {0} does not exist or is disabled.").format(row.print_format))
			if cint(pf.raw_printing) != 1:
				frappe.throw(_("Print Format {0} must have Raw Printing enabled.").format(row.print_format))
			check_printer_language(self, row.print_format)
			other = frappe.db.get_value(
				"Network Printer Format",
				{"print_format": row.print_format, "parenttype": self.doctype, "parent": ("!=", self.name)},
				"parent",
			)
			if other:
				frappe.throw(
					_("Print Format {0} already prints on Network Printer {1}.").format(
						row.print_format, other
					)
				)

	def on_update(self):
		if cint(self.is_default):
			frappe.db.sql(
				"""UPDATE `tabNetwork Printer` SET is_default = 0
				WHERE name != %s AND is_default = 1 AND printer_type = %s""",
				(self.name, self.printer_type),
			)
