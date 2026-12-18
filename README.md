# Printer Integration

Standalone on-premise LAN network printing and document trigger automation for Frappe and ERPNext—no browser extensions or background client agents required.

## Features

- **Direct Server-Side LAN Dispatch:** Transmits raw `ESC/POS` (receipts) and `TSPL` (labels) commands over TCP (`port 9100`) from the on-premise Frappe server to printers on the shop LAN, so desktop browsers, mobile devices, and background jobs can print without client software.
- **`Network Printer` DocType:** Configures receipt and label printers with paper width/height, label gap, print direction, darkness density, auto-cut, and cash drawer kick controls.
- **DocType-Driven `Print Trigger Rule` Automation:** Dispatches single or multi-printer jobs automatically on document creation, submission, or state/field transitions with dynamic field and value dropdowns populated from the target DocType and active Workflow.
- **Decoupled Desk & POS Integration:** Intercepts `Print Format` jobs with Frappe's **Raw Printing** ticked cleanly at the Frappe `PrintView` and `frappe.utils.print` layer while leaving HTML/PDF formats and external apps completely independent.

## Configuration

1. Open **Printer Integration** (`/desk/printer-integration`).
2. Create a **Network Printer** with its private RFC1918 LAN IPv4 address (for example `192.168.1.203`) and port (default `9100`), then click **Test Print**.
3. Optionally create **Print Trigger Rules** to route specific DocType status or workflow transitions to one or more target `(Printer, Print Format, Copies)` rows. A **Field Value Changes** rule names the field, the **From Value** and the **To Value**; it prints only when the field changes from exactly one to the other.
4. For POS or Desk forms, choose a printer command **Print Format** (such as `POS Receipt 80mm ESC POS` or `Overhaul Service Receipt ESC POS`) and print normally.

### Which printer prints a format

- A printer command format names its **Printer Language** (ESC/POS for receipts, TSPL for labels). It prints only on a Network Printer of that type, so a label never goes to a receipt printer. The printer command formats that other apps ship have it set.
- List a format in a Network Printer's **Print Formats** table to send it to that printer every time. A format can be listed on one printer only.
- Any other format goes to the **Default Printer** of its language. Each printer type has its own default, so a receipt printer and a label printer can both be default.

## Printer command formats from other apps

Printer Integration writes the printer commands for receipts (ESC/POS) and labels (TSPL). Other apps
describe only what to print, through Jinja methods:

- `escpos_receipt(blocks)`: an 80 mm receipt from a list of blocks (heading, text, pair, rule, barcode).
- `tspl_label(label)`: a label from its size and a list of elements (text, stack of text, bar,
  Code 128 barcode, QR code), positioned in dots at 203 dpi (`label_layout.py`). Commands follow the
  TSC TSPL/TSPL2 Programming Manual.

An app lists the folders of its printer command formats in its hooks:

```python
printer_integration_command_print_formats = ["overhaul/command_print_format"]
```

Printer Integration installs those formats while it is installed, also when the other app is
installed later, and removes them when it is uninstalled. The other apps' HTML formats do not need it.

## Requirements

- Frappe `version-16` (ERPNext is not required)
- The server must reach each printer's LAN address on its port. When the server is not on the
  shop's network, route the shop's LAN to it, for example with a Tailscale subnet router.

## Install

```bash
bench get-app https://github.com/alphaseneca/printer-integration.git --branch main
bench --site <site> install-app printer_integration
```

## Security Model

- **SSRF Prevention:** Only strict RFC1918 private LAN IPv4 addresses (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, excluding broadcast addresses) are permitted—loopback, CGNAT (`100.64.0.0/10`), link-local metadata (`169.254.169.254`), multicast, and public IPs are rejected both on save and before socket creation.
- **Permission Enforcement:** Printing verifies user authentication, `read` and `print` permissions on the target document, and format/DocType matching before rendering or sending bytes.
- **Bounds & Input Sanitization:** Control characters are stripped from hardware test payloads, and copies (`1–5`), targets per rule (`1–5`), timeouts (`1–15s`), and payload sizes (`<= 512 KB`) are strictly bounded.

## License

GNU General Public License v3.0. See [license.txt](license.txt).
