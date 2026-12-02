import json
from pathlib import Path
import streamlit as st
from stage1_intake import run_stage1_intake
from stage2_extract import run_stage2_extract
from stage3_match import run_stage3_match
from stage4_validate import run_stage4_validate
from stage5_decision import log_run_to_history, run_stage5_decision

st.set_page_config(
    page_title="Accounts Payable | Invoice Processing Workbench",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    header[data-testid="stHeader"] {
        background: transparent;
        height: 2.2rem;
    }
    .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2.5rem;
        padding-left: 2.5rem;
        padding-right: 2.5rem;
        max-width: 100% !important;
    }
    .header-sub {
        color: #5f6368;
        font-size: 0.92rem;
        margin-top: -0.6rem;
        margin-bottom: 1.2rem;
    }
    .section-label {
        font-size: 0.78rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #5f6368;
        margin-bottom: 0.4rem;
        margin-top: 0.9rem;
    }
    .telemetry-card {
        border: 1px solid #e0e3e7;
        border-radius: 6px;
        padding: 1rem 1.2rem;
        background-color: #fafbfc;
        margin-bottom: 0.9rem;
    }
    .kpi-card {
        border: 1px solid #e0e3e7;
        border-radius: 6px;
        padding: 1rem 1.2rem;
        background-color: #ffffff;
    }
    .kpi-title {
        font-size: 0.76rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #5f6368;
    }
    .kpi-val {
        font-size: 1.55rem;
        font-weight: 700;
        color: #202124;
        margin-top: 0.25rem;
    }
    .decision-card-pass {
        border: 1px solid #ceead6;
        border-left: 4px solid #137333;
        border-radius: 6px;
        padding: 1rem 1.2rem;
        background-color: #f4fbf6;
        margin-bottom: 0.9rem;
    }
    .decision-card-warn {
        border: 1px solid #feefc3;
        border-left: 4px solid #b06000;
        border-radius: 6px;
        padding: 1rem 1.2rem;
        background-color: #fffdf5;
        margin-bottom: 0.9rem;
    }
    .decision-card-fail {
        border: 1px solid #fad2cf;
        border-left: 4px solid #c5221f;
        border-radius: 6px;
        padding: 1rem 1.2rem;
        background-color: #fef7f6;
        margin-bottom: 0.9rem;
    }
    .badge {
        display: inline-block;
        padding: 0.22rem 0.6rem;
        font-size: 0.76rem;
        font-weight: 600;
        border-radius: 4px;
        letter-spacing: 0.03em;
    }
    .badge-pass { background-color: #e6f4ea; color: #137333; border: 1px solid #ceead6; }
    .badge-warn { background-color: #fef7e0; color: #b06000; border: 1px solid #feefc3; }
    .badge-fail { background-color: #fce8e6; color: #c5221f; border: 1px solid #fad2cf; }
    div[data-testid="stHorizontalBlock"] button[kind="primary"] {
        min-height: 4.15rem;
        font-weight: 600;
        font-size: 0.92rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.markdown("### Accounts Payable — Invoice Processing Workbench")
st.markdown(
    '<div class="header-sub">Automated 2-Way &amp; 3-Way PO Matching, Vendor Master IBAN Controls, FX Policy Audit &amp; Exception Routing</div>',
    unsafe_allow_html=True,
)

SAMPLES = {
    "Case 01: Standard Match": "sample_invoices/1_happy_path_apex_cloud.pdf",
    "Case 02: Partial Delivery": "sample_invoices/2_partial_delivery_northstar.pdf",
    "Case 03: Surcharge Variance": "sample_invoices/3_hidden_surcharge_metro.pdf",
    "Case 04: Scanned Duplicate": "sample_invoices/4_scanned_duplicate_summit.pdf",
    "Case 05: FX & Bank Fraud": "sample_invoices/5_currency_remittance_fraud.pdf",
}

if "selected_file" not in st.session_state:
    default_pdf = Path(SAMPLES["Case 01: Standard Match"])
    st.session_state.selected_file = (default_pdf.name, default_pdf.read_bytes()) if default_pdf.exists() else None
if "extract_cache" not in st.session_state:
    st.session_state.extract_cache = {}
if "manual_overrides" not in st.session_state:
    st.session_state.manual_overrides = {}

tab_workbench, tab_audit = st.tabs(["Invoice Processing Workbench", "Audit Ledger & KPIs"])

with tab_workbench:
    st.markdown('<div class="section-label">Batch Triage &amp; Document Source</div>', unsafe_allow_html=True)

    b_col1, b_col2 = st.columns([1.4, 2.6])
    run_batch = b_col1.button("Run All 5 Benchmark Cases (Batch Queue)", type="primary", use_container_width=True)
    uploaded_files = b_col2.file_uploader(
        "Upload one or multiple vendor invoice PDFs",
        type=["pdf"],
        accept_multiple_files=True,
        label_visibility="collapsed",
    )

    if run_batch:
        batch_rows = []
        with st.spinner("Running 5-stage autonomous triage across all 5 benchmark invoices..."):
            for label, path_str in SAMPLES.items():
                p = Path(path_str)
                if not p.exists():
                    continue
                pkt, err = run_stage1_intake(p.name, p.read_bytes())
                if err or not pkt:
                    continue
                if pkt.is_exact_duplicate:
                    batch_rows.append(
                        {
                            "Case": label,
                            "Vendor": "Summit Office Supply Ltd (Binary Duplicate)",
                            "Invoice #": "INV-SOS-3391",
                            "PO #": "MISSING",
                            "Amount": "USD 1,728.00",
                            "Disposition": "REJECTED",
                            "Routing Queue": f"Duplicate Prevention Block ({pkt.duplicate_run_id})",
                        }
                    )
                    continue
                if pkt.sha256_hash not in st.session_state.extract_cache:
                    ext_r, _ = run_stage2_extract(pkt)
                    if ext_r:
                        st.session_state.extract_cache[pkt.sha256_hash] = ext_r
                ext_r = st.session_state.extract_cache.get(pkt.sha256_hash)
                if ext_r:
                    m_res, _ = run_stage3_match(ext_r.invoice)
                    v_res, _ = run_stage4_validate(ext_r.invoice, m_res)
                    dec = run_stage5_decision(pkt, ext_r.invoice, m_res, v_res)
                    log_run_to_history(pkt, ext_r.invoice, dec)
                    batch_rows.append(
                        {
                            "Case": label,
                            "Vendor": ext_r.invoice.vendor_name,
                            "Invoice #": ext_r.invoice.invoice_number,
                            "PO #": ext_r.invoice.po_number or "MISSING",
                            "Amount": f"{ext_r.invoice.currency} {ext_r.invoice.total_amount:,.2f}",
                            "Disposition": dec.status,
                            "Routing Queue": dec.routing_queue,
                        }
                    )
        st.session_state.batch_results = batch_rows

    if uploaded_files:
        if len(uploaded_files) == 1:
            st.session_state.selected_file = (uploaded_files[0].name, uploaded_files[0].getvalue())
        else:
            batch_rows = []
            with st.spinner(f"Processing batch of {len(uploaded_files)} uploaded PDFs..."):
                for uf in uploaded_files:
                    pkt, err = run_stage1_intake(uf.name, uf.getvalue())
                    if err or not pkt:
                        continue
                    if pkt.is_exact_duplicate:
                        batch_rows.append(
                            {
                                "File": uf.name,
                                "Vendor": "Binary Duplicate",
                                "Invoice #": "DUPLICATE",
                                "PO #": "N/A",
                                "Amount": "N/A",
                                "Disposition": "REJECTED",
                                "Routing Queue": f"Duplicate Prevention Block ({pkt.duplicate_run_id})",
                            }
                        )
                        continue
                    if pkt.sha256_hash not in st.session_state.extract_cache:
                        ext_r, _ = run_stage2_extract(pkt)
                        if ext_r:
                            st.session_state.extract_cache[pkt.sha256_hash] = ext_r
                    ext_r = st.session_state.extract_cache.get(pkt.sha256_hash)
                    if ext_r:
                        m_res, _ = run_stage3_match(ext_r.invoice)
                        v_res, _ = run_stage4_validate(ext_r.invoice, m_res)
                        dec = run_stage5_decision(pkt, ext_r.invoice, m_res, v_res)
                        log_run_to_history(pkt, ext_r.invoice, dec)
                        batch_rows.append(
                            {
                                "File": uf.name,
                                "Vendor": ext_r.invoice.vendor_name,
                                "Invoice #": ext_r.invoice.invoice_number,
                                "PO #": ext_r.invoice.po_number or "MISSING",
                                "Amount": f"{ext_r.invoice.currency} {ext_r.invoice.total_amount:,.2f}",
                                "Disposition": dec.status,
                                "Routing Queue": dec.routing_queue,
                            }
                        )
            st.session_state.batch_results = batch_rows
            st.session_state.selected_file = (uploaded_files[0].name, uploaded_files[0].getvalue())

    if st.session_state.get("batch_results"):
        st.markdown('<div class="section-label">Batch Triage Queue Summary</div>', unsafe_allow_html=True)
        st.dataframe(st.session_state.batch_results, use_container_width=True, hide_index=True)

    st.markdown('<div class="section-label">Single-Document Deep Inspection</div>', unsafe_allow_html=True)
    cols = st.columns(5)
    for idx, (label, path_str) in enumerate(SAMPLES.items()):
        if cols[idx].button(label, use_container_width=True):
            p = Path(path_str)
            if p.exists():
                st.session_state.selected_file = (p.name, p.read_bytes())

    st.divider()

    if st.session_state.selected_file is None:
        st.caption("Select a benchmark invoice case above, run the 5-case batch queue, or upload a PDF document to initiate intake.")
    else:
        filename, file_bytes = st.session_state.selected_file
        packet, error = run_stage1_intake(filename, file_bytes)

        if error:
            st.error(f"Intake Validation Failed: {error}")
        else:
            left_col, right_col = st.columns([1.05, 1.1], gap="large")

            with left_col:
                st.markdown('<div class="section-label">Source Document</div>', unsafe_allow_html=True)
                st.pdf(file_bytes, height=920)

            with right_col:
                # --- STAGE 1 ---
                st.markdown('<div class="section-label">Stage 1 — Ingestion & Structural Check</div>', unsafe_allow_html=True)

                mode_badge = (
                    '<span class="badge badge-pass">NATIVE TEXT</span>'
                    if packet.doc_mode == "NATIVE_TEXT"
                    else '<span class="badge badge-warn">SCANNED IMAGE — VISION OCR</span>'
                )

                st.markdown(
                    f"""
                    <div class="telemetry-card">
                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.65rem;">
                            <span style="font-weight:600; font-size:0.93rem;">{packet.filename}</span>
                            {mode_badge}
                        </div>
                        <table style="width:100%; font-size:0.84rem; border-collapse:collapse;">
                            <tr><td style="color:#5f6368; padding:2px 0;">Run ID</td><td style="font-family:monospace; text-align:right;">{packet.run_id}</td></tr>
                            <tr><td style="color:#5f6368; padding:2px 0;">Size / Density</td><td style="text-align:right;">{packet.file_size_kb} KB &middot; {packet.page_count} pg &middot; {packet.extracted_char_count} chars</td></tr>
                            <tr><td style="color:#5f6368; padding:2px 0;">SHA-256 Digest</td><td style="font-family:monospace; text-align:right;">{packet.sha256_hash[:20]}...</td></tr>
                        </table>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

                if packet.is_exact_duplicate:
                    st.markdown(
                        f'<span class="badge badge-fail">REJECTED — BINARY DUPLICATE ({packet.duplicate_run_id})</span>',
                        unsafe_allow_html=True,
                    )
                else:
                    # --- STAGE 2 ---
                    st.markdown('<div class="section-label">Stage 2 — Multimodal Structured Extraction</div>', unsafe_allow_html=True)

                    if packet.sha256_hash not in st.session_state.extract_cache:
                        with st.spinner("Running Gemini 2.5 Flash structured extraction..."):
                            ext_res, ext_err = run_stage2_extract(packet)
                            if ext_res is not None:
                                st.session_state.extract_cache[packet.sha256_hash] = ext_res
                    else:
                        ext_res, ext_err = st.session_state.extract_cache[packet.sha256_hash], None

                    if ext_err:
                        st.error(ext_err)
                    elif ext_res:
                        inv = ext_res.invoice
                        conf_pct = int(inv.confidence_score * 100)
                        conf_class = "badge-pass" if conf_pct >= 90 else "badge-warn"
                        po_display = inv.po_number if inv.po_number else "MISSING"
                        bank_flag = "CHANGE REQUESTED" if inv.bank_change_requested else (inv.remittance_bank_info or "Standard / Unchanged")

                        st.markdown(
                            f"""
                            <div class="telemetry-card">
                                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.65rem;">
                                    <span style="font-weight:600; font-size:0.95rem;">{inv.vendor_name}</span>
                                    <span class="badge {conf_class}">CONFIDENCE {conf_pct}% &middot; {ext_res.latency_ms}ms</span>
                                </div>
                                <table style="width:100%; font-size:0.84rem; border-collapse:collapse;">
                                    <tr><td style="color:#5f6368; padding:2px 0;">Invoice Number</td><td style="font-family:monospace; text-align:right;">{inv.invoice_number}</td></tr>
                                    <tr><td style="color:#5f6368; padding:2px 0;">Invoice Date</td><td style="text-align:right;">{inv.invoice_date or "N/A"}</td></tr>
                                    <tr><td style="color:#5f6368; padding:2px 0;">PO Reference</td><td style="font-family:monospace; text-align:right;">{po_display}</td></tr>
                                    <tr><td style="color:#5f6368; padding:2px 0;">Subtotal / Tax / Total</td><td style="font-weight:600; text-align:right;">{inv.currency} {inv.subtotal:,.2f} / {inv.tax_amount:,.2f} / {inv.total_amount:,.2f}</td></tr>
                                    <tr><td style="color:#5f6368; padding:2px 0;">Remittance Control</td><td style="text-align:right;">{bank_flag}</td></tr>
                                </table>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

                        line_rows = [
                            {
                                "Description": item.description,
                                "Qty": item.quantity,
                                "Unit Price": f"{inv.currency} {item.unit_price:,.2f}",
                                "Line Total": f"{inv.currency} {item.line_total:,.2f}",
                            }
                            for item in inv.line_items
                        ]
                        st.dataframe(line_rows, use_container_width=True, hide_index=True)

                        # --- STAGE 3 ---
                        st.markdown('<div class="section-label">Stage 3 — ERP PO, GRN &amp; Vendor Master Matching</div>', unsafe_allow_html=True)
                        match_res, match_err = run_stage3_match(inv)

                        if match_err:
                            st.error(match_err)
                        elif match_res:
                            if match_res.is_semantic_duplicate:
                                match_badge = '<span class="badge badge-fail">DUPLICATE INVOICE DETECTED</span>'
                            elif match_res.po_found and match_res.po_status == "OPEN" and match_res.vendor_verified:
                                match_badge = f'<span class="badge badge-pass">PO MATCHED &middot; {match_res.match_method}</span>'
                            elif match_res.po_found:
                                match_badge = f'<span class="badge badge-warn">PO {match_res.po_status} &middot; REVIEW</span>'
                            else:
                                match_badge = '<span class="badge badge-fail">NO MATCHING PO</span>'

                            matched_po_num = match_res.matched_po.po_number if match_res.matched_po else "N/A"
                            matched_po_amt = (
                                f"{match_res.matched_po.currency} {match_res.matched_po.total_amount:,.2f} "
                                f"(Invoiced: {match_res.matched_po.invoiced_amount:,.2f})"
                                if match_res.matched_po
                                else "N/A"
                            )
                            vendor_sim_pct = f"{int(match_res.vendor_match_score * 100)}%" if match_res.po_found else "N/A"

                            if match_res.matched_po:
                                m_type = match_res.matched_po.match_type.replace("_", "-")
                                if match_res.matched_po.match_type == "3_WAY":
                                    grn_list = ", ".join(g.grn_number for g in match_res.goods_receipts) or "Pending GRN"
                                    protocol_display = f"{m_type} ({grn_list})"
                                else:
                                    protocol_display = f"{m_type} (Service / SaaS)"
                            else:
                                protocol_display = "N/A"

                            if match_res.vendor_record:
                                v_iban = match_res.vendor_record.verified_iban or "N/A"
                                masked_iban = f"{v_iban[:4]}...{v_iban[-4:]}" if len(v_iban) > 8 else v_iban
                                vnd_master_display = f"{match_res.vendor_record.vendor_id} &middot; IBAN {masked_iban}"
                            else:
                                vnd_master_display = "Unregistered Vendor"

                            st.markdown(
                                f"""
                                <div class="telemetry-card">
                                    <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.65rem;">
                                        <span style="font-weight:600; font-size:0.93rem;">ERP Ledger Cross-Reference</span>
                                        {match_badge}
                                    </div>
                                    <table style="width:100%; font-size:0.84rem; border-collapse:collapse;">
                                        <tr><td style="color:#5f6368; padding:2px 0;">Matched ERP PO</td><td style="font-family:monospace; text-align:right;">{matched_po_num} ({match_res.po_status or "N/A"})</td></tr>
                                        <tr><td style="color:#5f6368; padding:2px 0;">Match Protocol &amp; GRN</td><td style="font-family:monospace; text-align:right;">{protocol_display}</td></tr>
                                        <tr><td style="color:#5f6368; padding:2px 0;">Authorized PO Total</td><td style="font-weight:600; text-align:right;">{matched_po_amt}</td></tr>
                                        <tr><td style="color:#5f6368; padding:2px 0;">Vendor Master Control</td><td style="font-family:monospace; text-align:right;">{vnd_master_display} ({vendor_sim_pct})</td></tr>
                                    </table>
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )

                            if match_res.duplicate_reason:
                                st.error(f"Duplicate Alert: {match_res.duplicate_reason}")

                            # --- STAGE 4 ---
                            st.markdown('<div class="section-label">Stage 4 — Financial, FX &amp; Fraud Policy Audit</div>', unsafe_allow_html=True)
                            val_res, val_err = run_stage4_validate(inv, match_res)

                            if val_err:
                                st.error(val_err)
                            elif val_res:
                                all_passed = all(c.passed for c in val_res.checks)
                                has_fail = any(c.severity == "FAIL" for c in val_res.checks)

                                if all_passed:
                                    val_badge = '<span class="badge badge-pass">ALL POLICY CHECKS PASSED</span>'
                                elif has_fail:
                                    val_badge = '<span class="badge badge-fail">POLICY VIOLATION</span>'
                                else:
                                    val_badge = '<span class="badge badge-warn">EXCEPTION DETECTED</span>'

                                check_rows_html = ""
                                for chk in val_res.checks:
                                    icon = "&#10003;" if chk.severity == "PASS" else ("&#9888;" if chk.severity == "WARN" else "&#10005;")
                                    color = "#137333" if chk.severity == "PASS" else ("#b06000" if chk.severity == "WARN" else "#c5221f")
                                    check_rows_html += (
                                        f'<tr><td style="padding:4px 0; font-weight:500; color:{color};">{icon} {chk.rule_name}</td>'
                                        f'<td style="padding:4px 0; text-align:right; color:#3c4043; font-size:0.81rem;">{chk.detail}</td></tr>'
                                    )

                                st.markdown(
                                    f"""
                                    <div class="telemetry-card">
                                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.65rem;">
                                            <span style="font-weight:600; font-size:0.93rem;">2-Way / 3-Way Audit, FX &amp; BEC Controls</span>
                                            {val_badge}
                                        </div>
                                        <table style="width:100%; font-size:0.84rem; border-collapse:collapse;">
                                            {check_rows_html}
                                        </table>
                                    </div>
                                    """,
                                    unsafe_allow_html=True,
                                )

                                # --- STAGE 5 ---
                                st.markdown('<div class="section-label">Stage 5 — Autonomous Routing &amp; Disposition</div>', unsafe_allow_html=True)
                                decision = run_stage5_decision(packet, inv, match_res, val_res)

                                if packet.sha256_hash in st.session_state.manual_overrides:
                                    decision = st.session_state.manual_overrides[packet.sha256_hash]

                                if decision.status == "AUTO-APPROVED":
                                    d_card = "decision-card-pass"
                                    d_badge = "badge-pass"
                                elif decision.status == "HOLD FOR REVIEW":
                                    d_card = "decision-card-warn"
                                    d_badge = "badge-warn"
                                else:
                                    d_card = "decision-card-fail"
                                    d_badge = "badge-fail"

                                st.markdown(
                                    f"""
                                    <div class="{d_card}">
                                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.55rem;">
                                            <span style="font-weight:600; font-size:0.95rem;">Final Disposition</span>
                                            <span class="badge {d_badge}">{decision.status}</span>
                                        </div>
                                        <div style="font-size:0.84rem; color:#202124; margin-bottom:0.45rem;">{decision.decision_reason}</div>
                                        <div style="font-size:0.79rem; color:#5f6368;">Routing Queue: <strong>{decision.routing_queue}</strong></div>
                                    </div>
                                    """,
                                    unsafe_allow_html=True,
                                )

                                if decision.vendor_email_draft:
                                    with st.expander("Auto-Generated Vendor Resolution Email Draft"):
                                        st.text_area(
                                            "Ready to send to vendor billing contact",
                                            value=decision.vendor_email_draft,
                                            height=180,
                                            label_visibility="collapsed",
                                        )

                                act1, act2, act3 = st.columns(3)
                                if act1.button("Approve & Post to ERP", use_container_width=True):
                                    decision.status = "AUTO-APPROVED"
                                    decision.routing_queue = "ERP Payment Scheduled (Manual Sign-Off)"
                                    decision.decision_reason = f"Manually approved by AP Analyst ({packet.run_id})."
                                    st.session_state.manual_overrides[packet.sha256_hash] = decision
                                    log_run_to_history(packet, inv, decision, override_by="AP_ANALYST")
                                    st.rerun()

                                if act2.button("Reject Invoice", use_container_width=True):
                                    decision.status = "REJECTED"
                                    decision.routing_queue = "Vendor Rejection Notice"
                                    decision.decision_reason = f"Manually rejected by AP Analyst ({packet.run_id})."
                                    st.session_state.manual_overrides[packet.sha256_hash] = decision
                                    log_run_to_history(packet, inv, decision, override_by="AP_ANALYST")
                                    st.rerun()

                                if act3.button("Record Audit Log", use_container_width=True):
                                    log_run_to_history(packet, inv, decision)
                                    st.toast(f"Saved {packet.run_id} to data/run_history.json")

                        with st.expander("View Raw Structured JSON Payload"):
                            st.json(inv.model_dump())

with tab_audit:
    st.markdown('<div class="section-label">Operational AP Telemetry &amp; Immutable Audit Trail</div>', unsafe_allow_html=True)
    hist_path = Path("data/run_history.json")
    records = json.loads(hist_path.read_text()) if hist_path.exists() else []

    total_runs = len(records)
    approved_runs = sum(1 for r in records if r.get("status") in ("AUTO-APPROVED", "APPROVED"))
    blocked_runs = sum(1 for r in records if r.get("status") in ("REJECTED", "HOLD FOR REVIEW"))
    fx_to_usd = {"USD": 1.0, "EUR": 1.08, "GBP": 1.27, "INR": 0.012}
    protected_val = sum(
        float(r.get("total_amount", 0.0)) * fx_to_usd.get((r.get("currency") or "USD").upper(), 1.0)
        for r in records
        if r.get("status") in ("REJECTED", "HOLD FOR REVIEW")
    )
    stp_rate = int((approved_runs / total_runs) * 100) if total_runs > 0 else 0

    k1, k2, k3, k4 = st.columns(4)
    k1.markdown(
        f'<div class="kpi-card"><div class="kpi-title">Total Audit Runs</div><div class="kpi-val">{total_runs}</div></div>',
        unsafe_allow_html=True,
    )
    k2.markdown(
        f'<div class="kpi-card"><div class="kpi-title">Touchless / Approved Rate</div><div class="kpi-val">{stp_rate}%</div></div>',
        unsafe_allow_html=True,
    )
    k3.markdown(
        f'<div class="kpi-card"><div class="kpi-title">Exceptions / Fraud Held</div><div class="kpi-val">{blocked_runs}</div></div>',
        unsafe_allow_html=True,
    )
    k4.markdown(
        f'<div class="kpi-card"><div class="kpi-title">Spend Protected (USD Eq.)</div><div class="kpi-val">${protected_val:,.2f}</div></div>',
        unsafe_allow_html=True,
    )

    st.markdown('<div class="section-label" style="margin-top:1.4rem;">Persisted Ledger History (data/run_history.json)</div>', unsafe_allow_html=True)
    if records:
        table_data = [
            {
                "Run ID": r.get("run_id"),
                "Timestamp": r.get("timestamp"),
                "Vendor": r.get("vendor_name"),
                "Invoice #": r.get("invoice_number"),
                "PO #": r.get("po_number") or "N/A",
                "Amount": f"{r.get('currency', 'USD')} {float(r.get('total_amount', 0)):,.2f}",
                "Disposition": r.get("status"),
                "Reason": r.get("decision_reason"),
            }
            for r in reversed(records)
        ]
        st.dataframe(table_data, use_container_width=True, hide_index=True)
    else:
        st.info("No audit records logged yet.")

    st.markdown('<div class="section-label" style="margin-top:1.4rem;">Live ERP Master State (Stateful Drawdown, GRNs &amp; Vendor Master)</div>', unsafe_allow_html=True)
    erp_tab_po, erp_tab_grn, erp_tab_vnd = st.tabs(["Purchase Orders", "Warehouse GRNs", "Vendor Master"])

    with erp_tab_po:
        po_file = Path("data/purchase_orders.json")
        if po_file.exists():
            pos = json.loads(po_file.read_text())
            st.dataframe(
                [
                    {
                        "PO #": p.get("po_number"),
                        "Vendor": p.get("vendor_name"),
                        "Match Type": p.get("match_type"),
                        "Total": f"{p.get('currency')} {float(p.get('total_amount', 0)):,.2f}",
                        "Invoiced So Far": f"{p.get('currency')} {float(p.get('invoiced_amount', 0)):,.2f}",
                        "Status": p.get("status"),
                    }
                    for p in pos
                ],
                use_container_width=True,
                hide_index=True,
            )

    with erp_tab_grn:
        grn_file = Path("data/goods_receipts.json")
        if grn_file.exists():
            grns = json.loads(grn_file.read_text())
            st.dataframe(
                [
                    {
                        "GRN #": g.get("grn_number"),
                        "PO #": g.get("po_number"),
                        "Warehouse": g.get("warehouse_location"),
                        "Received Date": g.get("received_date"),
                        "Items Received": ", ".join(f"{i.get('description')} ({i.get('received_qty')})" for i in g.get("items", [])),
                    }
                    for g in grns
                ],
                use_container_width=True,
                hide_index=True,
            )

    with erp_tab_vnd:
        vnd_file = Path("data/vendor_master.json")
        if vnd_file.exists():
            vnds = json.loads(vnd_file.read_text())
            st.dataframe(
                [
                    {
                        "Vendor ID": v.get("vendor_id"),
                        "Legal Name": v.get("legal_name"),
                        "Verified IBAN": v.get("verified_iban"),
                        "SWIFT": v.get("verified_swift"),
                        "Approved Aliases": ", ".join(v.get("aliases", [])),
                        "Status": v.get("status"),
                    }
                    for v in vnds
                ],
                use_container_width=True,
                hide_index=True,
            )