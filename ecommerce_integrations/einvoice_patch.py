import frappe

_patch_applied = False


def _attach_einvoice_xml(content, doctype, name, doc=None):
    """Attach E-Invoice XML to PDF content if applicable."""
    if not (doctype == "Sales Invoice" and content):
        return content

    try:
        # Lazy import to avoid circular dependencies
        from eu_einvoice.european_e_invoice.custom.sales_invoice import attach_xml_to_pdf

        # Identify Invoice ID
        invoice_id = name
        if not invoice_id and doc:
            invoice_id = doc.name

        if invoice_id:
            # Attach XML - content is expected to be bytes when as_pdf=True
            new_content = attach_xml_to_pdf(invoice_id, content)
            if new_content:
                return new_content

    except ImportError:
        # eu_einvoice app might not be installed
        pass
    except Exception as e:
        frappe.log_error(f"E-Invoice Patch Error for {name}: {str(e)}", "E-Invoice Patch")

    return content


def patched_get_print(doctype, name, print_format=None, style=None, as_pdf=False, doc=None, output=None, no_letterhead=0, password=None, pdf_options=None, letterhead=None, pdf_generator=None, **kwargs):
    """Patched version of frappe.get_print that attaches E-Invoice XML to Sales Invoice PDFs."""
    # Call original function with keyword arguments to avoid parameter ordering issues
    content = frappe.original_get_print(
        doctype=doctype,
        name=name,
        print_format=print_format,
        style=style,
        as_pdf=as_pdf,
        doc=doc,
        output=output,
        no_letterhead=no_letterhead,
        password=password,
        pdf_options=pdf_options,
        letterhead=letterhead,
        pdf_generator=pdf_generator,
        **kwargs
    )

    # Attach E-Invoice XML if this is a PDF of a Sales Invoice
    if as_pdf:
        content = _attach_einvoice_xml(content, doctype, name, doc)

    return content


def patched_attach_print(doctype, name, file_name=None, print_format=None, style=None, html=None, doc=None, lang=None, print_letterhead=True, password=None, letterhead=None):
    """Patched version of frappe.attach_print that attaches E-Invoice XML to Sales Invoice PDFs."""
    # Call original function - returns (file_name, content)
    result = frappe.original_attach_print(
        doctype, name, file_name=file_name, print_format=print_format,
        style=style, html=html, doc=doc, lang=lang,
        print_letterhead=print_letterhead, password=password, letterhead=letterhead
    )

    # Check if this is a PDF (file_name ends with .pdf)
    if result and len(result) == 2:
        fname, content = result
        if fname and fname.endswith('.pdf') and content:
            # Attach E-Invoice XML if this is a Sales Invoice
            content = _attach_einvoice_xml(content, doctype, name, doc)
            return (fname, content)

    return result


def apply_patch(*args, **kwargs):
    """
    Apply the patch to frappe.get_print and frappe.attach_print.
    Safe to call multiple times. Accepts arbitrary args for hook compatibility.
    """
    global _patch_applied

    if _patch_applied:
        return

    # Check if frappe.get_print exists
    if not hasattr(frappe, "get_print"):
        return

    # Patch get_print if not already patched
    if not hasattr(frappe, "original_get_print"):
        frappe.original_get_print = frappe.get_print
        frappe.get_print = patched_get_print

    # Patch attach_print if not already patched
    if hasattr(frappe, "attach_print") and not hasattr(frappe, "original_attach_print"):
        frappe.original_attach_print = frappe.attach_print
        frappe.attach_print = patched_attach_print

    _patch_applied = True
