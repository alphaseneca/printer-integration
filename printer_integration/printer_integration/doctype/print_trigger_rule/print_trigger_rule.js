const VALUE_FIELDS = ["from_value", "target_value"];

function sync_value_options(frm) {
  const meta = frm._trigger_meta || {};
  const fieldname = (frm.doc.watch_field || "").trim();
  const options =
    (meta.values_by_field && meta.values_by_field[fieldname]) || [];
  for (const fieldname of VALUE_FIELDS) {
    frm.set_df_property(fieldname, "options", options);
    frm.get_field(fieldname)?.set_data?.(options);
  }
}

function load_doctype_metadata(frm, { clear_invalid = false } = {}) {
  const doctype = frm.doc.target_doctype;
  if (!doctype) {
    frm._trigger_meta = null;
    frm.set_df_property("watch_field", "options", []);
    VALUE_FIELDS.forEach((fieldname) =>
      frm.set_df_property(fieldname, "options", [])
    );
    return;
  }
  frappe
    .xcall("printer_integration.api.get_doctype_trigger_metadata", { doctype })
    .then((data) => {
      if (frm.doc.target_doctype !== doctype) return;
      frm._trigger_meta = data || { fields: [], values_by_field: {} };
      const fields = frm._trigger_meta.fields || [];
      frm.set_df_property("watch_field", "options", fields);
      const wf_ctrl = frm.get_field("watch_field");
      if (wf_ctrl?.set_data) {
        wf_ctrl.set_data(fields);
      }

      const valid_names = new Set(fields.map((f) => f.value));
      const cur_field = (frm.doc.watch_field || "").trim();
      if (clear_invalid && cur_field && !valid_names.has(cur_field)) {
        frm.set_value(
          "watch_field",
          frm._trigger_meta.default_watch_field || ""
        );
        VALUE_FIELDS.forEach((fieldname) => frm.set_value(fieldname, ""));
      } else if (!cur_field && frm._trigger_meta.default_watch_field) {
        frm.set_value("watch_field", frm._trigger_meta.default_watch_field);
      }
      sync_value_options(frm);
    });
}

frappe.ui.form.on("Print Trigger Rule", {
  setup(frm) {
    frm.set_query("target_doctype", () => ({
      filters: {
        istable: 0,
        issingle: 0,
        name: [
          "not in",
          ["Print Trigger Rule", "Print Trigger Target", "Network Printer"],
        ],
      },
    }));
    frm.set_query("print_format", "targets", () => {
      const filters = [
        ["Print Format", "raw_printing", "=", 1],
        ["Print Format", "disabled", "=", 0],
      ];
      if (frm.doc.target_doctype) {
        const doctypes =
          frm.doc.target_doctype === "Sales Invoice"
            ? ["Sales Invoice", "POS Invoice"]
            : [frm.doc.target_doctype];
        filters.push(["Print Format", "doc_type", "in", doctypes]);
      }
      return { filters };
    });
    frm.set_query("printer", "targets", () => ({
      filters: { enabled: 1 },
    }));
  },

  refresh(frm) {
    if (frm.doc.target_doctype) {
      load_doctype_metadata(frm, { clear_invalid: false });
    }
  },

  target_doctype(frm) {
    load_doctype_metadata(frm, { clear_invalid: true });
  },

  watch_field(frm) {
    sync_value_options(frm);
    const meta = frm._trigger_meta || {};
    const valid =
      (meta.values_by_field && meta.values_by_field[frm.doc.watch_field]) || [];
    const valid_vals = new Set(
      valid.map((v) => (typeof v === "object" ? v.value : v))
    );
    for (const fieldname of VALUE_FIELDS) {
      if (
        frm.doc[fieldname] &&
        valid_vals.size &&
        !valid_vals.has(frm.doc[fieldname])
      ) {
        frm.set_value(fieldname, "");
      }
    }
  },
});
