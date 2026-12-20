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
4. For POS or Desk forms, choose a printer command **Print Format** (such as `Overhaul Service Receipt ESC POS`) and print normally.

### Which printer prints a format

- A printer command format names its **Printer Language** (ESC/POS for receipts, TSPL for labels). It prints only on a Network Printer of that type, so a label never goes to a receipt printer. The printer command formats that other apps ship have it set.
- List a format in a Network Printer's **Print Formats** table to send it to that printer every time. A format can be listed on one printer only.
- Setting up a printer from a format's print view (the printer setup dialog) lists that format on the printer you save, so two label printers each keep their own sticker.
- Any other format goes to the **Default Printer** of its language. Each printer type has its own default, so a receipt printer and a label printer can both be default.

## Editing a printer command format

Every TSPL command must end its line, because the printer runs a command only at its line end. Frappe's template rendering drops the template's last line break, so the app ends every TSPL job with one; a format does not need to add it.

Frappe's Print Format form asks for **HTML** even on a raw format, where HTML is hidden and unused. To save a raw format after an edit, untick **Raw Printing**, enter `{# raw #}` in **HTML** (a Jinja comment that prints nothing), tick **Raw Printing** again and save. The app does not change Frappe's Print Format.

A printer command format's **Raw Commands** are its ESC/POS or TSPL commands, written as a Jinja
template: open the format in **Print Format** and change the text, positions, fonts and fields there.
Printer Integration adds Jinja helpers for what a template cannot write by hand:

| Helper | Gives |
|---|---|
| `escpos("init", "center", "bold", ...)` | ESC/POS commands by name: `init`, `left`, `center`, `right`, `bold`, `bold_off`, `double`, `normal`, `cut` |
| `escpos_text(value)`, `escpos_lines(value, 48)` | Text as printable ASCII on one line, or wrapped to 48 characters (80 mm paper, font A) |
| `escpos_pair(left, right)` | Left and right text on one 48-character line |
| `escpos_barcode(value)` | The ESC/POS commands for a Code 128 barcode |
| `printable_money(amount, currency)` | The amount with the Currency's symbol, or its code when a printer cannot print the symbol |
| `tspl_text(value, 120)` | Text safe inside a TSPL string |
| `tspl_font(value, ["3", "2"], 290)`, `tspl_lines(value, font, 290, 2)` | The largest font in which text fits a lane of 290 dots, and the text wrapped to it |
| `tspl_center(text, font, x, width)` | The x that centres text in a lane |
| `tspl_barcode(value, width)`, `tspl_qr(value, size)` | How a Code 128 barcode or QR code fits: value, module width, offset or cell size |
| `company_contact()`, `vcard(contact)` | The default company's name and phone numbers, and their contact card for a QR code |

TSPL commands follow the TSC TSPL/TSPL2 Programming Manual and are placed in dots at 203 dpi
(8 dots per mm). Each line of a TSPL format is sent with CR LF.

## Printer command formats from other apps

An app ships printer command formats in the layout Frappe uses for print formats, with the commands
in a `.jinja` file beside each format's JSON, and lists their folders in its hooks:

```python
printer_integration_command_print_formats = ["overhaul/command_print_format"]
```

Printer Integration creates each format once, as an ordinary Print Format that the business can edit,
also when the other app is installed later. An update never overwrites it. Uninstalling either app
removes its formats.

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
