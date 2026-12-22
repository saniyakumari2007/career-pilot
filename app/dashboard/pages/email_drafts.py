"""Email Outreach & Gmail Drafts page — OAuth 2.0 connection, grounded drafts, follow-ups & tracker."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.config.settings import get_settings
from app.dashboard.components.ui import render_header, render_kpi_card
from app.database.models import EMAIL_OUTREACH_CATEGORIES, EMAIL_STATUSES
from app.database.repositories.activity_repo import list_agent_executions, record_approval_request
from app.database.repositories.company_repo import list_companies
from app.database.repositories.email_repo import (
    delete_email_record,
    is_valid_email_address,
    list_email_records,
    list_follow_up_candidates,
    update_email_record,
)
from app.database.repositories.opportunity_repo import list_opportunities
from app.database.repositories.recruiter_repo import list_recruiters
from app.database.session import session_scope
from app.logging_system.activity_logger import ActivityLogger
from app.services.email_outreach.follow_up import prepare_follow_up_draft, sync_thread_replies
from app.services.email_outreach.gmail_client import GmailClient, GmailClientError
from app.services.email_outreach.gmail_oauth import GmailAuthError, GmailOAuthManager
from app.services.email_outreach.pipeline import EmailOutreachEngine


def render() -> None:
    settings = get_settings()
    oauth = GmailOAuthManager(
        credentials_file=settings.gmail_credentials_file,
        token_file=settings.gmail_token_file,
    )
    conn_status = oauth.get_status(attempt_refresh=False)

    with session_scope() as session:
        all_records = list_email_records(session, limit=500)
        all_companies = list_companies(session, limit=500)
        all_recruiters = list_recruiters(session, limit=500)
        all_opps = list_opportunities(session, limit=500)
        follow_up_due = list_follow_up_candidates(session)
        email_execs = list_agent_executions(session, agent_name="email_outreach", limit=20)

    company_map = {c.id: c for c in all_companies}
    recruiter_map = {r.id: r for r in all_recruiters}
    opp_map = {o.id: o for o in all_opps}

    draft_count = sum(1 for r in all_records if r.status in ("Draft", "Draft Generated", "Draft Saved"))
    approved_count = sum(1 for r in all_records if r.approval_status == "approved" or r.status == "Approved")
    sent_count = sum(1 for r in all_records if r.status == "Sent")
    replied_count = sum(1 for r in all_records if r.status == "Replied")

    render_header(
        title="Email Outreach & Gmail Drafts",
        subtitle="OAuth 2.0 (readonly + compose), grounded personalized drafts, explicit approval gate, and follow-up tracking.",
        badge_text="Gmail Connected" if conn_status.connected else "Draft-Only (Gmail Not Connected)",
        badge_kind="active" if conn_status.connected else "info",
    )

    # Outreach Tracker KPIs
    k = st.columns(5)
    with k[0]:
        render_kpi_card("Total Drafts", draft_count, "Local & Gmail drafts")
    with k[1]:
        render_kpi_card("Approved", approved_count, "Explicitly approved")
    with k[2]:
        render_kpi_card("Sent (Verified)", sent_count, "Confirmed sent only")
    with k[3]:
        render_kpi_card("Replies Received", replied_count, "Tracked thread replies")
    with k[4]:
        render_kpi_card("Follow-Ups Due", len(follow_up_due), "Eligible >= 7 days")

    st.write("")
    st.info(
        "Safety policy: CAREER PILOT requests only `gmail.readonly` and `gmail.compose` (no `gmail.send`). "
        "It never sends emails automatically or guesses email addresses."
    )

    t_assist, t_drafts, t_gmail, t_followup, t_history = st.tabs(
        [
            "Outreach Assistant",
            "Email Drafts",
            "Gmail Connection",
            "Follow-Up Assistant",
            "Activity History",
        ]
    )

    # ------------------------------------------------------------------
    # Tab 1: Outreach Assistant
    # ------------------------------------------------------------------
    with t_assist:
        st.subheader("Generate Personalized Outreach Draft")
        c1, c2 = st.columns(2)
        with c1:
            comp_choices = ["(None)"] + [c.name for c in all_companies]
            sel_comp_name = st.selectbox("Select Company", comp_choices, key="eo_comp")
            sel_comp = next((c for c in all_companies if c.name == sel_comp_name), None)

            rec_pool = [
                r for r in all_recruiters
                if sel_comp is None or r.company_id == sel_comp.id
            ]
            rec_choices = ["(None)"] + [f"{r.name} — {r.role or 'Role Unknown'}" for r in rec_pool]
            sel_rec_label = st.selectbox("Select Recruiter / Contact", rec_choices, key="eo_rec")
            sel_rec = (
                rec_pool[rec_choices.index(sel_rec_label) - 1]
                if sel_rec_label != "(None)"
                else None
            )

            opp_pool = [
                o for o in all_opps
                if sel_comp is None or o.company_id == sel_comp.id
            ]
            opp_choices = ["(None)"] + [f"{o.position} @ {o.company_name}" for o in opp_pool]
            sel_opp_label = st.selectbox("Select Opportunity", opp_choices, key="eo_opp")
            sel_opp = (
                opp_pool[opp_choices.index(sel_opp_label) - 1]
                if sel_opp_label != "(None)"
                else None
            )

        with c2:
            category = st.selectbox(
                "Email Category",
                options=[c for c in EMAIL_OUTREACH_CATEGORIES if c != "enquiry"],
                key="eo_cat",
            )
            default_email = sel_rec.public_email if (sel_rec and sel_rec.public_email) else ""
            explicit_recipient = st.text_input(
                "Recipient Email (required to save to Gmail; never guessed)",
                value=default_email,
                placeholder="name@company.com",
            )
            incoming_ctx = ""
            if category == "recruiter_reply":
                incoming_ctx = st.text_input("Incoming recruiter message summary", placeholder="e.g. Asked for May–June 2027 availability")
            use_llm = st.checkbox(
                "Polish with NVIDIA LLM (uses deterministic grounded template if key absent)",
                value=bool((settings.nvidia_api_key or "").strip()),
            )
            save_to_gmail = st.checkbox(
                "Also save draft directly to Gmail",
                value=False,
                disabled=not conn_status.connected,
            )

        if st.button("Generate Email Draft", type="primary"):
            engine = EmailOutreachEngine(
                settings=settings,
                gmail_client=GmailClient(oauth) if (save_to_gmail and conn_status.connected) else None,
            )
            with session_scope() as session:
                res = engine.generate_and_save_draft(
                    session,
                    email_type=category,  # type: ignore[arg-type]
                    company_id=sel_comp.id if sel_comp else None,
                    recruiter_id=sel_rec.id if sel_rec else None,
                    opportunity_id=sel_opp.id if sel_opp else None,
                    explicit_recipient=explicit_recipient,
                    incoming_context=incoming_ctx,
                    use_llm=use_llm,
                    save_to_gmail=save_to_gmail,
                )
            if res.paused:
                st.warning("System is paused. Resume from Overview or Settings first.")
            elif res.duplicate_prevented:
                st.info(f"Duplicate draft prevented — existing record `{res.email_record_id}` ({res.status}).")
            elif res.errors and not res.email_record_id:
                st.error(" | ".join(res.errors))
            else:
                st.success(f"Draft created (`{res.email_record_id}`, status: `{res.status}`). Queued for explicit approval.")
                if res.errors:
                    st.warning("Partial notice: " + " | ".join(res.errors))
            st.rerun()

    # ------------------------------------------------------------------
    # Tab 2: Email Drafts (Local CAREER PILOT records vs Gmail records)
    # ------------------------------------------------------------------
    with t_drafts:
        st.subheader("Local CAREER PILOT Email Records")
        f1, f2, f3 = st.columns([1.6, 1.1, 1.1])
        with f1:
            search_q = st.text_input("Search recipient, subject, body", key="ed_search")
        with f2:
            status_f = st.selectbox("Status", ["All", *EMAIL_STATUSES], key="ed_status_f")
        with f3:
            cat_f = st.selectbox("Category", ["All", *EMAIL_OUTREACH_CATEGORIES], key="ed_cat_f")

        with session_scope() as session:
            filtered = list_email_records(
                session,
                status=status_f,
                email_type=cat_f,
                search=search_q or None,
                limit=200,
            )

        if not filtered:
            st.info("No local email records match your filters. Use **Outreach Assistant** to generate a draft.")
        else:
            df = pd.DataFrame(
                [
                    {
                        "Status": r.status,
                        "Approval": r.approval_status,
                        "Category": r.email_type,
                        "Recipient": r.recipient or "[Not set]",
                        "Company": company_map[r.company_id].name if r.company_id in company_map else "—",
                        "Subject": r.subject,
                        "Gmail Draft ID": r.gmail_draft_id or "Local only",
                        "Updated (UTC)": r.updated_at.strftime("%Y-%m-%d %H:%M"),
                    }
                    for r in filtered
                ]
            )
            st.dataframe(df, use_container_width=True, hide_index=True)

            for rec in filtered:
                comp_label = company_map[rec.company_id].name if rec.company_id in company_map else "No Company"
                opp_label = opp_map[rec.opportunity_id].position if rec.opportunity_id in opp_map else "General"
                with st.expander(f"[{rec.status}] {rec.subject} → {rec.recipient or '[Missing recipient]'} ({comp_label} · {opp_label})"):
                    if rec.notes:
                        st.caption(rec.notes)
                    with st.form(f"edit_draft_{rec.id}"):
                        new_recipient = st.text_input("Recipient Email", value=rec.recipient)
                        new_subject = st.text_input("Subject", value=rec.subject)
                        new_body = st.text_area("Body", value=rec.body, height=200)
                        s1, s2, s3 = st.columns(3)
                        save_local = s1.form_submit_button("Save Edits Locally", use_container_width=True)
                        save_gmail_btn = s2.form_submit_button(
                            "Save / Update in Gmail",
                            use_container_width=True,
                            disabled=not conn_status.connected,
                        )
                        approve_btn = s3.form_submit_button("Mark Approved", use_container_width=True)

                        if save_local or save_gmail_btn or approve_btn:
                            if new_recipient.strip() and not is_valid_email_address(new_recipient):
                                st.error("Please enter a valid recipient email address.")
                            else:
                                with session_scope() as session:
                                    updates = {
                                        "recipient": new_recipient.strip(),
                                        "subject": new_subject.strip(),
                                        "body": new_body.strip(),
                                    }
                                    if approve_btn:
                                        updates["approval_status"] = "approved"
                                        updates["status"] = "Approved"
                                    update_email_record(session, rec.id, updates)
                                    ActivityLogger().log_action(
                                        session,
                                        agent_name="email_outreach",
                                        task_description=f"Updated draft {rec.id}" + (" & approved" if approve_btn else ""),
                                        output_summary=f"subject={new_subject[:60]}",
                                    )
                                    if save_gmail_btn:
                                        try:
                                            EmailOutreachEngine(settings=settings).sync_draft_to_gmail(
                                                session, rec.id, GmailClient(oauth)
                                            )
                                        except (GmailAuthError, GmailClientError, ValueError) as exc:
                                            st.error(f"Gmail draft save failed: {exc}")
                                st.rerun()

                    # Explicit confirmation required to delete a draft
                    d1, d2 = st.columns([2, 1])
                    confirm_del = d1.checkbox("Confirm permanent draft deletion", key=f"conf_del_{rec.id}")
                    if d2.button("Delete Draft", key=f"del_eml_{rec.id}", disabled=not confirm_del, use_container_width=True):
                        if rec.gmail_draft_id and conn_status.connected:
                            try:
                                GmailClient(oauth).delete_draft(rec.gmail_draft_id, confirm=True)
                            except (GmailAuthError, GmailClientError) as exc:
                                st.warning(f"Could not delete remote Gmail draft: {exc}")
                        with session_scope() as session:
                            delete_email_record(session, rec.id)
                            ActivityLogger().log_action(
                                session,
                                agent_name="email_outreach",
                                task_description=f"Deleted email draft {rec.id} after explicit confirmation",
                            )
                        st.rerun()

    # ------------------------------------------------------------------
    # Tab 3: Gmail Connection & Remote Draft Viewer
    # ------------------------------------------------------------------
    with t_gmail:
        st.subheader("Google Gmail OAuth 2.0 Connection")
        st.write(f"- **Client Credentials File:** `{settings.gmail_credentials_file}` ({'Present' if conn_status.credentials_file_exists else 'Missing'})")
        st.write(f"- **Token Cache File:** `{settings.gmail_token_file}` ({'Present' if conn_status.token_file_exists else 'Not connected'})")
        st.write(f"- **Status:** {conn_status.status_message}")
        st.write(f"- **Scopes:** `{', '.join(conn_status.scopes or ['gmail.readonly', 'gmail.compose'])}`")

        g1, g2, g3 = st.columns(3)
        if g1.button("Connect Gmail (OAuth 2.0)", type="primary", disabled=not conn_status.credentials_file_exists, use_container_width=True):
            try:
                oauth.connect_interactive()
                st.success("Gmail connected via OAuth 2.0.")
                st.rerun()
            except GmailAuthError as exc:
                st.error(str(exc))
        if g2.button("Refresh / Check Token", disabled=not conn_status.token_file_exists, use_container_width=True):
            refreshed = oauth.get_status(attempt_refresh=True)
            st.info(refreshed.status_message)
        if g3.button("Disconnect Gmail", disabled=not conn_status.token_file_exists, use_container_width=True):
            oauth.disconnect()
            st.success("Disconnected Gmail and removed local token file.")
            st.rerun()

        if conn_status.connected:
            st.divider()
            st.subheader("Actual Remote Gmail Drafts (Live API)")
            if st.button("Load Remote Gmail Drafts"):
                try:
                    remote_drafts = GmailClient(oauth).list_drafts(max_results=15)
                    if not remote_drafts:
                        st.info("No drafts found in your Gmail account.")
                    else:
                        st.dataframe(
                            pd.DataFrame(
                                [
                                    {
                                        "Gmail Draft ID": d.gmail_draft_id,
                                        "To": d.recipient,
                                        "Subject": d.subject,
                                        "Thread ID": d.gmail_thread_id,
                                    }
                                    for d in remote_drafts
                                ]
                            ),
                            use_container_width=True,
                            hide_index=True,
                        )
                except (GmailAuthError, GmailClientError) as exc:
                    st.error(str(exc))

    # ------------------------------------------------------------------
    # Tab 4: Follow-Up Assistant
    # ------------------------------------------------------------------
    with t_followup:
        st.subheader("Follow-Up Eligibility & Reply Sync")
        if not follow_up_due:
            st.info("No sent emails are currently due for a follow-up (requires verified Sent status, >= 7 days elapsed, and no reply).")
        else:
            for item in follow_up_due:
                with st.expander(f"Due: {item.subject} → {item.recipient} (Sent: {item.sent_at.strftime('%Y-%m-%d') if item.sent_at else '—'})"):
                    fc1, fc2 = st.columns(2)
                    if fc1.button("Check Thread for Replies", key=f"chk_rep_{item.id}", disabled=not conn_status.connected):
                        try:
                            with session_scope() as session:
                                found = sync_thread_replies(session, item, GmailClient(oauth))
                            st.info("Reply detected and recorded!" if found else "No reply found yet.")
                            st.rerun()
                        except (GmailAuthError, GmailClientError) as exc:
                            st.error(str(exc))
                    if fc2.button("Prepare Follow-Up Draft", key=f"prep_fu_{item.id}", type="primary"):
                        with session_scope() as session:
                            fu = prepare_follow_up_draft(
                                session,
                                item,
                                gmail_client=GmailClient(oauth) if conn_status.connected else None,
                            )
                        if fu is not None:
                            st.success(f"Follow-up draft created (`{fu.id}`).")
                        else:
                            st.warning("Follow-up skipped (reply detected or duplicate follow-up already exists).")
                        st.rerun()

    # ------------------------------------------------------------------
    # Tab 5: Activity History
    # ------------------------------------------------------------------
    with t_history:
        st.subheader("Email Outreach Activity Log")
        if not email_execs:
            st.info("No email outreach activity logged yet.")
        else:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Time (UTC)": e.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                            "Task": e.task_description,
                            "Status": e.execution_status,
                            "Summary": e.output_summary,
                            "Error": e.error_details,
                        }
                        for e in email_execs
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
