// Route Desk PrintView raw printing and settings through server-side Network Printer
// so Frappe never opens legacy browser printer dialogs.
(() => {
  const PrintView = frappe.ui.form.PrintView;
  if (!PrintView || PrintView.printer_integration_raw) return;
  PrintView.printer_integration_raw = true;

  PrintView.prototype.printer_setting_dialog = function () {
    if (window.printer_integration?.open_setup_dialog) {
      window.printer_integration.open_setup_dialog({
        doctype: this.frm?.doc?.doctype || null,
        docname: this.frm?.doc?.name || null,
        print_format: this.selected_format?.() || null,
      });
    } else {
      frappe.msgprint(
        __("Printer Integration is not ready yet. Please reload the page.")
      );
    }
  };

  const orig_printit = PrintView.prototype.printit;
  PrintView.prototype.printit = function () {
    if (
      this.is_raw_printing?.() &&
      !cint(this.print_settings?.enable_print_server)
    ) {
      if (!window.printer_integration?.print_raw) {
        frappe.msgprint(
          __("Printer Integration is not ready yet. Please reload the page.")
        );
        return;
      }
      window.printer_integration.print_raw(
        this.frm.doc.doctype,
        this.frm.doc.name,
        this.selected_format()
      );
      return;
    }
    return orig_printit.call(this);
  };

  const orig_setup_menu = PrintView.prototype.setup_menu;
  PrintView.prototype.setup_menu = function () {
    orig_setup_menu.call(this);
    const can_manage =
      frappe.model.can_write("Network Printer") ||
      frappe.model.can_create("Network Printer");
    if (can_manage && window.printer_integration?.open_setup_dialog) {
      this.page.add_menu_item(__("Network Printer Setup"), () => {
        window.printer_integration.open_setup_dialog({
          doctype: this.frm?.doc?.doctype || null,
          docname: this.frm?.doc?.name || null,
          print_format: this.selected_format?.() || null,
        });
      });
    }
  };
})();
