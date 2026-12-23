
import os
import uuid
import streamlit as st
import pandas as pd

from database import (
    init_db,
    register_user,
    authenticate,
    add_document,
    get_documents,
    get_all_documents,
    update_status
)

from ai import summarize_document


# ---------------- PAGE SETTINGS ----------------

st.set_page_config(
    page_title="DocuFlow AI",
    page_icon="📄",
    layout="wide"
)

UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

init_db()


# ---------------- DESIGN ----------------

st.markdown("""
<style>
.stApp {
    background: #f5f7fb;
}
.main-title {
    font-size: 38px;
    font-weight: 800;
    color: #172554;
}
.subtitle {
    color: #64748b;
    font-size: 16px;
}
div.stButton > button {
    border-radius: 10px;
    font-weight: 600;
}
[data-testid="stMetric"] {
    background: white;
    padding: 18px;
    border-radius: 12px;
    border: 1px solid #e2e8f0;
}
</style>
""", unsafe_allow_html=True)


# ---------------- SESSION ----------------

if "user" not in st.session_state:
    st.session_state.user = None


# ---------------- SIDEBAR ----------------

with st.sidebar:
    st.markdown("## 📄 DocuFlow AI")
    st.caption("Smart Document Management")

    if st.session_state.user:
        st.success(
            f"Logged in as {st.session_state.user['username']}"
        )

        if st.button("Logout", use_container_width=True):
            st.session_state.user = None
            st.rerun()


# ---------------- LOGIN / REGISTER ----------------

def login_page():

    st.markdown(
        '<div class="main-title">Welcome to DocuFlow AI</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="subtitle">Upload, manage and review your documents easily.</div>',
        unsafe_allow_html=True
    )

    st.write("")

    login_tab, register_tab = st.tabs(["Login", "Create Account"])

    with login_tab:

        st.subheader("Login to your account")

        username = st.text_input(
            "Username",
            key="login_username"
        )

        password = st.text_input(
            "Password",
            type="password",
            key="login_password"
        )

        if st.button("Login", type="primary"):

            user = authenticate(username, password)

            if user:
                st.session_state.user = user
                st.rerun()
            else:
                st.error("Invalid username or password.")

    with register_tab:

        st.subheader("Create a new account")

        new_username = st.text_input(
            "Choose username",
            key="register_username"
        )

        new_password = st.text_input(
            "Choose password",
            type="password",
            key="register_password"
        )

        confirm_password = st.text_input(
            "Confirm password",
            type="password",
            key="confirm_password"
        )

        if st.button("Register", type="primary"):

            if not new_username.strip() or not new_password:
                st.error("Please fill in all fields.")

            elif len(new_password) < 8:
                st.error("Password must be at least 8 characters.")

            elif new_password != confirm_password:
                st.error("Passwords do not match.")

            else:
                success, message = register_user(
                    new_username.strip(),
                    new_password
                )

                if success:
                    st.success(message)
                else:
                    st.error(message)


# ---------------- USER DASHBOARD ----------------

def user_dashboard(user):

    st.markdown(
        '<div class="main-title">User Dashboard</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="subtitle">Upload and track your documents.</div>',
        unsafe_allow_html=True
    )

    st.write("")

    documents = get_documents(user["id"])

    total = len(documents)
    approved = sum(1 for d in documents if d[2] == "Approved")
    rejected = sum(1 for d in documents if d[2] == "Rejected")
    pending = sum(1 for d in documents if d[2] == "Pending")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Total Documents", total)
    col2.metric("Approved", approved)
    col3.metric("Pending", pending)
    col4.metric("Rejected", rejected)

    st.divider()

    st.subheader("📤 Upload a Document")

    uploaded_file = st.file_uploader(
        "Choose a PDF or Word document",
        type=["pdf", "docx"]
    )

    if uploaded_file:

        if st.button("Upload Document", type="primary"):

            safe_name = os.path.basename(uploaded_file.name)
            unique_name = f"{uuid.uuid4().hex}_{safe_name}"
            file_path = os.path.join(UPLOAD_DIR, unique_name)

            try:
                file_bytes = uploaded_file.getvalue()

                if not file_bytes:
                    st.error("The selected file is empty.")

                elif len(file_bytes) > 10 * 1024 * 1024:
                    st.error("Maximum file size is 10 MB.")

                else:
                    with open(file_path, "wb") as file:
                        file.write(file_bytes)

                    add_document(
                        user["id"],
                        safe_name,
                        file_path
                    )

                    st.success("Document uploaded successfully!")
                    st.rerun()

            except Exception as error:
                st.error(f"Upload failed: {error}")

    st.divider()

    st.subheader("📁 My Documents")

    if documents:

        for doc in documents:

            doc_id, filename, status, note, uploaded_at = doc

            with st.expander(f"📄 {filename}"):

                st.write(f"**Status:** {status}")
                st.write(f"**Uploaded:** {uploaded_at}")

                if status == "Approved":
                    st.success("Your document has been approved.")

                elif status == "Rejected":
                    st.error("Your document has been rejected.")

                else:
                    st.info("Your document is waiting for review.")

                if note:
                    st.write(f"**Admin note:** {note}")

    else:
        st.info("You have not uploaded any documents yet.")


# ---------------- ADMIN DASHBOARD ----------------

def admin_dashboard():

    st.markdown(
        '<div class="main-title">Admin Dashboard</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="subtitle">Review and manage submitted documents.</div>',
        unsafe_allow_html=True
    )

    st.write("")

    documents = get_all_documents()

    total = len(documents)
    approved = sum(1 for d in documents if d[4] == "Approved")
    rejected = sum(1 for d in documents if d[4] == "Rejected")
    pending = sum(1 for d in documents if d[4] == "Pending")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Total", total)
    col2.metric("Approved", approved)
    col3.metric("Pending", pending)
    col4.metric("Rejected", rejected)

    st.divider()

    st.subheader("📋 Submitted Documents")

    if not documents:
        st.info("No documents have been submitted yet.")
        return

    search = st.text_input("Search by username or filename")

    filtered_documents = [
        doc for doc in documents
        if search.lower() in doc[1].lower()
        or search.lower() in doc[2].lower()
    ]

    for doc in filtered_documents:

        doc_id, username, filename, filepath, status, note, uploaded_at = doc

        with st.expander(
            f"📄 {filename} — {username} — {status}"
        ):

            st.write(f"**Submitted by:** {username}")
            st.write(f"**File:** {filename}")
            st.write(f"**Uploaded:** {uploaded_at}")
            st.write(f"**Current status:** {status}")

            if os.path.isfile(filepath):

                with open(filepath, "rb") as file:
                    file_data = file.read()

                st.download_button(
                    "Download Document",
                    data=file_data,
                    file_name=filename,
                    key=f"download_{doc_id}"
                )

            else:
                st.warning("Document file is missing.")

            st.divider()

            st.write("### Gemini AI Document Analysis")

            if st.button(
                "Generate AI Summary",
                key=f"ai_{doc_id}"
            ):

                with st.spinner("Gemini is analyzing the document..."):
                    summary = summarize_document(filepath)

                st.session_state[f"summary_{doc_id}"] = summary

            if f"summary_{doc_id}" in st.session_state:
                st.write(st.session_state[f"summary_{doc_id}"])

            st.divider()

            st.write("### Admin Decision")

            admin_note = st.text_area(
                "Admin comments or rejection reason",
                value=note or "",
                key=f"note_{doc_id}"
            )

            col_a, col_b, col_c = st.columns(3)

            with col_a:
                if st.button(
                    "Approve",
                    key=f"approve_{doc_id}",
                    type="primary"
                ):
                    update_status(doc_id, "Approved", admin_note)
                    st.success("Document approved.")
                    st.rerun()

            with col_b:
                if st.button(
                    "Reject",
                    key=f"reject_{doc_id}"
                ):
                    if not admin_note.strip():
                        st.warning("Please enter a rejection reason.")
                    else:
                        update_status(doc_id, "Rejected", admin_note)
                        st.success("Document rejected.")
                        st.rerun()

            with col_c:
                if st.button(
                    "Keep Pending",
                    key=f"pending_{doc_id}"
                ):
                    update_status(doc_id, "Pending", admin_note)
                    st.info("Document remains pending.")
                    st.rerun()


# ---------------- MAIN APPLICATION ----------------

if st.session_state.user is None:

    login_page()

else:

    user = st.session_state.user

    if user["role"] == "admin":
        admin_dashboard()

    else:
        user_dashboard(user)
