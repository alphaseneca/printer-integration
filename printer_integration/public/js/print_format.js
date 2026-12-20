// Frappe's Print Format form asks for HTML on every custom format, a raw one too, where HTML is
// never printed. Fill it with a Jinja comment (prints nothing), so a raw format saves with only its
// Raw Commands and Printer Language.
frappe.ui.form.on("Print Format", {
  validate(frm) {
    if (frm.doc.raw_printing && !frm.doc.html) {
      frm.doc.html =
        "{# Printer command format: the commands are in Raw Commands. #}";
    }
  },
});
