// On-prem server-side LAN network printing integration for Frappe/ERPNext.
frappe.provide("printer_integration");

(() => {
  const raw_format_cache = new Map();

  printer_integration.is_raw_format = function (print_format) {
    if (!print_format) return Promise.resolve(false);
    if (raw_format_cache.has(print_format)) {
      return Promise.resolve(raw_format_cache.get(print_format));
    }
    return frappe
      .xcall("printer_integration.api.get_print_format_mode", { print_format })
      .then((res) => {
        const is_raw = cint(res?.raw_printing) === 1;
        raw_format_cache.set(print_format, is_raw);
        return is_raw;
      })
      .catch(() => false);
  };

  printer_integration.open_setup_dialog = function ({
    doctype = null,
    docname = null,
    print_format = null,
    printAfterSave = false,
  } = {}) {
    return frappe
      .xcall("printer_integration.api.get_printer_for_print", {
        doctype,
        print_format,
      })
      .catch(() => ({ configured: false }))
      .then((res) => {
        const existing = res?.printer || {};
        const can_edit =
          frappe.model.can_write("Network Printer") ||
          frappe.model.can_create("Network Printer");
        if (!can_edit) {
          frappe.msgprint(
            __(
              "No Network Printer is configured yet. Ask your System Manager to add a Network Printer IP."
            )
          );
          return;
        }
        const dialog = new frappe.ui.Dialog({
          title: __("Network Printer Setup"),
          fields: [
            {
              fieldname: "printer_name",
              fieldtype: "Data",
              label: __("Printer Name"),
              default: existing.printer_name || "Counter Printer",
              reqd: 1,
            },
            {
              fieldname: "printer_type",
              fieldtype: "Select",
              label: __("Printer Language / Type"),
              options: ["ESC/POS", "TSPL", "ZPL", "EPL", "DPL", "CPCL", "Raw"],
              default: existing.printer_type || "ESC/POS",
              reqd: 1,
              change() {
                const is_label = ["TSPL", "ZPL", "EPL", "DPL", "CPCL"].includes(
                  dialog.get_value("printer_type")
                );
                if (!existing.name) {
                  dialog.set_value("paper_width_mm", is_label ? 60 : 80);
                  dialog.set_value("paper_height_mm", is_label ? 40 : 0);
                }
              },
            },
            {
              fieldname: "host",
              fieldtype: "Data",
              label: __("IP Address"),
              default: existing.host,
              reqd: 1,
            },
            {
              fieldname: "port",
              fieldtype: "Int",
              label: __("Port"),
              default: existing.port || 9100,
              reqd: 1,
            },
            {
              fieldname: "paper_width_mm",
              fieldtype: "Int",
              label: __("Paper Width (mm)"),
              default: existing.paper_width_mm || 80,
            },
            {
              fieldname: "paper_height_mm",
              fieldtype: "Int",
              label: __("Label Height (mm, 0 for Receipt Roll)"),
              default: existing.paper_height_mm ?? 0,
            },
            {
              fieldname: "cut_paper",
              fieldtype: "Check",
              label: __("Auto-Cut Paper"),
              default: existing.cut_paper ?? 1,
            },
            {
              fieldname: "open_cash_drawer",
              fieldtype: "Check",
              label: __("Open Cash Drawer"),
              default: existing.open_cash_drawer ?? 0,
            },
          ],
          primary_action_label: printAfterSave
            ? __("Save & Print")
            : __("Save"),
          primary_action(values) {
            frappe
              .xcall("printer_integration.api.save_printer", {
                printer_name: values.printer_name,
                printer_type: values.printer_type || "ESC/POS",
                host: values.host,
                port: values.port,
                paper_width_mm: values.paper_width_mm,
                paper_height_mm: values.paper_height_mm,
                cut_paper: values.cut_paper ? 1 : 0,
                open_cash_drawer: values.open_cash_drawer ? 1 : 0,
                is_default: 1,
              })
              .then(() => {
                dialog.hide();
                frappe.show_alert({
                  message: __("Saved printer {0} ({1}:{2})", [
                    frappe.utils.escape_html(values.printer_name),
                    frappe.utils.escape_html(values.host),
                    cint(values.port) || 9100,
                  ]),
                  indicator: "green",
                });
                if (printAfterSave && doctype && docname) {
                  printer_integration.print_raw(doctype, docname, print_format);
                }
              });
          },
        });
        dialog.show();
      });
  };

  printer_integration.send_test_print = function (printer_name) {
    return frappe
      .xcall("printer_integration.api.send_test_print", { printer_name })
      .then((res) => {
        frappe.show_alert({
          message: __("Test print sent from server to {0}:{1}", [
            frappe.utils.escape_html(res.host),
            cint(res.port) || 9100,
          ]),
          indicator: "green",
        });
      });
  };

  printer_integration.print_raw = function (
    doctype,
    docname,
    print_format,
    { printer_name = null } = {}
  ) {
    return frappe
      .xcall("printer_integration.api.print_raw", {
        doctype,
        docname,
        print_format,
        printer_name,
      })
      .then((res) => {
        if (res?.printed) {
          frappe.show_alert({
            message: __("Printed to {0} ({1}:{2})", [
              frappe.utils.escape_html(res.printer),
              frappe.utils.escape_html(res.host),
              cint(res.port) || 9100,
            ]),
            indicator: "green",
          });
          return res;
        }
        printer_integration.open_setup_dialog({
          doctype,
          docname,
          print_format,
          printAfterSave: true,
        });
      });
  };

  function wrap_global_utils_print() {
    if (!frappe.utils?.print || printer_integration._utils_print_wrapped) {
      return;
    }
    printer_integration._utils_print_wrapped = true;
    const orig_print = frappe.utils.print;
    frappe.utils.print = function (
      doctype,
      docname,
      print_format,
      letterhead,
      lang_code
    ) {
      if (!print_format) {
        return orig_print.call(
          this,
          doctype,
          docname,
          print_format,
          letterhead,
          lang_code
        );
      }
      if (raw_format_cache.get(print_format) === true) {
        return printer_integration.print_raw(doctype, docname, print_format);
      }
      if (raw_format_cache.get(print_format) === false) {
        return orig_print.call(
          this,
          doctype,
          docname,
          print_format,
          letterhead,
          lang_code
        );
      }
      return printer_integration.is_raw_format(print_format).then((is_raw) => {
        if (is_raw) {
          return printer_integration.print_raw(doctype, docname, print_format);
        }
        return orig_print.call(
          this,
          doctype,
          docname,
          print_format,
          letterhead,
          lang_code
        );
      });
    };
  }

  wrap_global_utils_print();
  if (typeof $ !== "undefined") {
    $(document).on("app_ready", wrap_global_utils_print);
  }
})();
