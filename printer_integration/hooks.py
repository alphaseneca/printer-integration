app_name = "printer_integration"
app_title = "Printer Integration"
app_publisher = "alphaseneca"
app_description = "On-prem server-side LAN network printing and trigger automation for Frappe and ERPNext"
app_email = "87013161+alphaseneca@users.noreply.github.com"
app_license = "GPL-3.0-only"
app_logo_url = "/assets/printer_integration/images/printer_integration.svg"

required_apps = ["frappe"]

add_to_apps_screen = [
	{
		"name": "printer_integration",
		"logo": "/assets/printer_integration/images/printer_integration.svg",
		"title": "Printer Integration",
		"route": "/desk/printer-integration",
		"has_permission": "printer_integration.api.has_app_permission",
	}
]

app_include_js = "printer_integration.bundle.js"

page_js = {
	"print": "public/js/print_override.js",
}
doctype_js = {"Print Format": "public/js/print_format.js"}

doc_events = {
	"*": {
		"after_insert": "printer_integration.triggers.on_after_insert",
		"on_update": "printer_integration.triggers.on_update",
		"on_submit": "printer_integration.triggers.on_submit",
		"on_update_after_submit": "printer_integration.triggers.on_update_after_submit",
	}
}

after_install = "printer_integration.command_print_formats.after_install"
after_migrate = "printer_integration.command_print_formats.after_migrate"
after_app_install = "printer_integration.command_print_formats.after_app_install"
before_uninstall = [
	"printer_integration.command_print_formats.before_uninstall",
	"printer_integration.uninstall.before_uninstall",
]

jinja = {
	"methods": [
		"printer_integration.escpos.escpos",
		"printer_integration.escpos.escpos_text",
		"printer_integration.escpos.escpos_lines",
		"printer_integration.escpos.escpos_pair",
		"printer_integration.escpos.escpos_barcode",
		"printer_integration.escpos.printable_money",
		"printer_integration.tspl.tspl_text",
		"printer_integration.tspl.tspl_font",
		"printer_integration.tspl.tspl_lines",
		"printer_integration.tspl.tspl_center",
		"printer_integration.tspl.tspl_barcode",
		"printer_integration.tspl.tspl_qr",
		"printer_integration.company_contact.company_contact",
		"printer_integration.company_contact.vcard",
	]
}
