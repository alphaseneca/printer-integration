frappe.ui.form.on("Network Printer", {
  setup(frm) {
    frm.set_query("print_format", "print_formats", () => ({
      filters: { raw_printing: 1, disabled: 0 },
    }));
  },
  printer_type(frm) {
    if (!frm.is_new()) return;
    const is_label = ["TSPL", "ZPL", "EPL", "DPL", "CPCL"].includes(
      frm.doc.printer_type
    );
    frm.set_value("paper_width_mm", is_label ? 60 : 80);
    frm.set_value("paper_height_mm", is_label ? 40 : 0);
  },
  refresh(frm) {
    if (frm.is_new()) return;
    frm.add_custom_button(__("Test Print"), () => {
      if (!window.printer_integration?.send_test_print) {
        frappe.msgprint(
          __(
            "Printer Integration browser bundle is not loaded yet. Please reload."
          )
        );
        return;
      }
      window.printer_integration.send_test_print(frm.doc.name);
    });
  },
});
