# Printer Integration

Standalone on-premise LAN network printing and document trigger automation for Frappe and ERPNext—no browser extensions or background client agents required.

## Features

- **Direct Server-Side LAN Dispatch:** Transmits raw `ESC/POS`, `TSPL`, `ZPL`, `EPL`, `DPL`, `CPCL`, and custom raw command streams over TCP (`port 9100`) from the on-premise Frappe server to printers on the shop LAN, so desktop browsers, mobile devices, and background jobs can print without client software.
- **Universal `Network Printer` DocType:** Configures receipt, sticker/label, and raw printers with paper width/height, label gap, print direction, darkness density, auto-cut, and cash drawer kick controls.
- **DocType-Driven `Print Trigger Rule` Automation:** Dispatches single or multi-printer jobs automatically on document creation, submission, or state/field transitions with dynamic field and value dropdowns populated from the target DocType and active Workflow.
- **Decoupled Desk & POS Integration:** Intercepts raw `Print Format` jobs (`raw_printing = 1`) cleanly at the Frappe `PrintView` and `frappe.utils.print` layer while leaving HTML/PDF formats and external apps completely independent.

## Configuration

1. Open **Printer Integration** (`/desk/printer-integration`).
2. Create a **Network Printer** with its private RFC1918 LAN IPv4 address (for example `192.168.1.203`) and port (default `9100`), then click **Test Print**.
3. Optionally create **Print Trigger Rules** to route specific DocType status or workflow transitions to one or more target `(Printer, Print Format, Copies)` rows. A **Field Value Changes** rule names the field, the **From Value** and the **To Value**; it prints only when the field changes from exactly one to the other.
4. For POS or Desk forms, choose a Raw **Print Format** (such as `POS Receipt 80mm Raw` or `Overhaul Service Receipt Raw`) and print normally.

### Which printer prints a format

- A Raw Print Format names its **Printer Language** (ESC/POS for receipts, TSPL, CPCL, ZPL or EPL for labels). It prints only on a Network Printer of that type, so a label never goes to a receipt printer. The Raw formats that other apps ship have it set.
- List a format in a Network Printer's **Print Formats** table to send it to that printer every time. A format can be listed on one printer only.
- Any other format goes to the **Default Printer** of its language. Each printer type has its own default, so a receipt printer and a label printer can both be default.

## Raw print formats from other apps

Printer Integration writes the printer commands for receipts (ESC/POS) and labels (TSPL, CPCL, ZPL,
EPL). Other apps describe only what to print, through Jinja methods:

- `escpos_receipt(blocks)`: an 80 mm receipt from a list of blocks (heading, text, pair, rule, barcode).
- `tspl_label(label)`, `cpcl_label(label)`, `zpl_label(label)` and `epl_label(label)`: a label from its
  size and a list of elements (text, stack of text, bar, Code 128 barcode, QR code), positioned in dots
  at 203 dpi. One label description prints in every language (`label_layout.py`); each language uses its
  own fixed-pitch fonts nearest to the label's font sizes.

Each language follows its maker's programming manual:

| Language | Manual |
|---|---|
| TSPL | TSC TSPL/TSPL2 Programming Manual |
| CPCL | Zebra CPCL Programming Guide for Link-OS-Enabled Printers (P1073699-001 Rev. A) |
| ZPL | Zebra ZPL II, ZBI 2, Set-Get-Do, Mirror, WML Programming Guide (P1134473-11EN Rev A) |
| EPL | Zebra EPL Programming Guide (14245L-003 Rev. A) |

EPL labels print without QR codes: the EPL guide offers its QR command only on Japanese printer models.
DPL (Honeywell/Datamax) printers can be set up as Network Printers and take Raw formats written by hand;
a DPL label writer is not built, as Honeywell's DPL Command Reference is not publicly available.

An app lists the folders of its Raw print formats in its hooks:

```python
printer_integration_raw_print_formats = ["overhaul/raw_print_format"]
```

Printer Integration installs those formats while it is installed, also when the other app is
installed later, and removes them when it is uninstalled. The other apps' HTML formats do not need it.

## Security Model

- **SSRF Prevention:** Only strict RFC1918 private LAN IPv4 addresses (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, excluding broadcast addresses) are permitted—loopback, CGNAT (`100.64.0.0/10`), link-local metadata (`169.254.169.254`), multicast, and public IPs are rejected both on save and before socket creation.
- **Permission Enforcement:** Printing verifies user authentication, `read` and `print` permissions on the target document, and format/DocType matching before rendering or sending bytes.
- **Bounds & Input Sanitization:** Control characters are stripped from hardware test payloads, and copies (`1–5`), targets per rule (`1–5`), timeouts (`1–15s`), and payload sizes (`<= 512 KB`) are strictly bounded.
