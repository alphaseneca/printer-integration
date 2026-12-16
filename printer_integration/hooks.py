app_name = "printer_integration"
app_title = "Printer Integration"
app_publisher = "alphaseneca"
app_description = "On-prem server-side LAN raw network printing and trigger automation for Frappe and ERPNext"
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

doc_events = {
	"*": {
		"after_insert": "printer_integration.triggers.on_after_insert",
		"on_update": "printer_integration.triggers.on_update",
		"on_submit": "printer_integration.triggers.on_submit",
		"on_update_after_submit": "printer_integration.triggers.on_update_after_submit",
	}
}

after_install = "printer_integration.raw_print_formats.after_install"
after_migrate = "printer_integration.raw_print_formats.after_migrate"
after_app_install = "printer_integration.raw_print_formats.after_app_install"
before_uninstall = [
	"printer_integration.raw_print_formats.before_uninstall",
	"printer_integration.uninstall.before_uninstall",
]

jinja = {
	"methods": [
		"printer_integration.escpos.escpos_receipt",
		"printer_integration.tspl.tspl_label",
		"printer_integration.cpcl.cpcl_label",
		"printer_integration.zpl.zpl_label",
		"printer_integration.epl.epl_label",
	]
}
