import os
import uuid
import base64
import streamlit as st
import fitz
from docx import Document

from database import (
    init_db, register_user, authenticate, add_document,
    get_documents, get_all_documents, update_status
)
from ai import summarize_document


# ---------------- PAGE SETTINGS ----------------
st.set_page_config(
    page_title="Sigma Expense Portal",
    page_icon="🔴",
    layout="centered",
    initial_sidebar_state="collapsed"
)

UPLOAD_DIR = "uploads"
LOGO_PATH = os.path.join("assets", "sigma_logo.png")
os.makedirs(UPLOAD_DIR, exist_ok=True)
init_db()


# ---------------- SIGMA DESIGN ----------------
def apply_sigma_design():
    logo_background = ""
    if os.path.isfile(LOGO_PATH):
        with open(LOGO_PATH, "rb") as logo_file:
            logo_base64 = base64.b64encode(logo_file.read()).decode("utf-8")
        logo_background = f'background-image: url("data:image/png;base64,{logo_base64}");'

    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Roboto:wght@400;500;600;700;800&display=swap');
        html, body, [class*="css"] {{ font-family: 'Roboto', sans-serif; }}
        .stApp {{
            background:
                radial-gradient(circle at 12% 10%, #ffffff 0%, transparent 34%),
                linear-gradient(135deg, #eeeeF1 0%, #f7f7f8 48%, #e7e7eb 100%);
            color: #25252b;
        }}
        .stApp::before {{
            content: ""; position: fixed; inset: 0; {logo_background}
            background-repeat: no-repeat; background-position: center center;
            background-size: min(620px, 72vw) auto; opacity: 0.16;
            filter: grayscale(5%); pointer-events: none; z-index: 0;
        }}
        .stApp > header, .stApp .main {{ position: relative; z-index: 1; }}
        div[data-testid="stVerticalBlockBorderWrapper"] {{
            background: rgba(255,255,255,0.76); backdrop-filter: blur(2px);
            border: 1px solid #d4d4da; border-radius: 18px;
            box-shadow: 0 12px 35px rgba(35,35,42,0.08);
        }}
        [data-testid="stExpander"] {{
            background: rgba(255,255,255,0.92); border: 1px solid #dedee3;
            border-radius: 12px;
        }}
        [data-testid="stMetric"] {{
            background: rgba(255,255,255,0.96); padding: 16px;
            border-radius: 12px; border: 1px solid #e5e5e9;
            text-align: center; box-shadow: 0 5px 16px rgba(35,35,42,0.04);
        }}
        .block-container {{
            margin-top: 30px; max-width: 850px; margin-left: auto;
            margin-right: auto; padding-top: 12%; padding-bottom: 12%;
        }}
        .main-title {{
            text-align: center; font-size: 34px; font-weight: 800;
            color: #202027; letter-spacing: -0.7px;
        }}
        .subtitle {{ text-align: center; color: #74747d; font-size: 14px; margin-bottom: 22px; }}
        .sigma-brand {{ text-align: center; color: #25252b; font-size: 25px; font-weight: 800; margin-bottom: 5px; }}
        .sigma-brand span, .sigma-login-heading span {{ color: #d71920; }}
        div[data-testid="stTextInput"] input {{
            background: #ffffff !important; width: 70% !important;
            border: 1px solid #d9d9df !important; border-radius: 7px !important;
            min-height: 43px;
        }}
        div[data-testid="stTextInput"] input:focus {{
            border-color: #d71920 !important; width: 70% !important;
            box-shadow: 0 0 0 1px rgba(215,25,32,0.12) !important;
        }}
        div.stButton > button {{
            border-radius: 24px; font-weight: 600; min-height: 42px;
            width: 55% !important; display: block; margin: 0 auto;
            transition: all 0.2s ease;
        }}
        div.stButton > button[kind="primary"] {{
            background: linear-gradient(90deg,#b5121b,#e21b23) !important;
            color: #ffffff !important; border: none !important;
        }}
        div.stButton > button[kind="primary"]:hover {{
            box-shadow: 0 5px 14px rgba(215,25,32,0.22); transform: translateY(-1px);
        }}
        .sigma-login-card {{ padding: 34px 20px 20px 20px; }}
        .sigma-login-heading {{
            text-align: center; color: #25252b; font-size: 42px;
            line-height: 1.2; font-weight: 800; margin: 18px 0;
        }}
        .sigma-login-subtitle {{
            text-align: center; color: #85858d; font-size: 15px; margin-bottom: 30px;
        }}
        .sigma-footer {{
            text-align: center; color: #85858d; font-size: 12px;
            line-height: 1.8; margin-top: 42px; margin-bottom: 49px;
        }}
        [data-testid="stSidebar"], [data-testid="collapsedControl"] {{ display: none !important; }}
        </style>
        """,
        unsafe_allow_html=True
    )


apply_sigma_design()


# ---------------- SESSION ----------------
if "user" not in st.session_state:
    st.session_state.user = None
if "selected_document_id" not in st.session_state:
    st.session_state.selected_document_id = None


# ---------------- TOP HEADER / LOGOUT ----------------
if st.session_state.user:
    header_left, header_center, header_right = st.columns([1, 3, 1])
    with header_center:
        st.markdown(
            '<div class="sigma-brand">SIGMA <span>EXPENSE PORTAL</span></div>',
            unsafe_allow_html=True
        )
    with header_right:
        if st.button("Logout", use_container_width=True):
            st.session_state.user = None
            st.session_state.pop("selected_document_id", None)
            st.rerun()


# ---------------- LOGIN PAGE ----------------
def login_page():
    st.markdown("""
    <style>
        html, body { height: 100%; overflow: hidden !important; }
        [data-testid="stAppViewContainer"], [data-testid="stMain"], section.main {
            height: 100vh !important; overflow: hidden !important;
        }
        .block-container {
            max-width: 850px !important; height: 100vh !important;
            min-height: 100vh !important; padding-top: 0 !important;
            padding-bottom: 0 !important; display: flex;
            flex-direction: column; justify-content: center; overflow: hidden !important;
        }
    </style>
    """, unsafe_allow_html=True)

    left_space, center, right_space = st.columns([0.55, 2.8, 0.55])
    with center:
        with st.container(border=True):
            st.markdown("""
                <div class="sigma-login-card">
                    <div class="sigma-login-heading">Sigma <span>Expense Portal</span></div>
                    <div class="sigma-login-subtitle">Sign in to access your account</div>
                </div>
            """, unsafe_allow_html=True)

            username = st.text_input("Your username", placeholder="Enter your username", key="login_username")
            password = st.text_input("Your password", placeholder="Enter your password", type="password", key="login_password")

            if st.button("Sign In", type="primary", use_container_width=True, key="login_button"):
                if not username.strip() or not password:
                    st.warning("Please enter your username and password.")
                else:
                    user = authenticate(username.strip(), password)
                    if user:
                        st.session_state.user = user
                        st.rerun()
                    else:
                        st.error("Invalid username or password.")

            st.markdown("""
                <div class="sigma-footer">
                    Secure access to your portal<br>
                    © 2026 Sigma Expense Portal. All rights reserved.
                </div>
            """, unsafe_allow_html=True)


# ---------------- ADMIN-ONLY ACCOUNT CREATION ----------------
def admin_create_account():
    """Only called from the authenticated admin dashboard."""
    with st.expander("➕ Create a User Account"):
        st.caption("This account-creation area is available to administrators only.")
        new_username = st.text_input("New username", key="admin_new_username")
        new_password = st.text_input("Temporary password", type="password", key="admin_new_password")
        confirm_password = st.text_input("Confirm password", type="password", key="admin_confirm_password")

        if st.button("Create User Account", type="primary", use_container_width=True, key="admin_create_user_button"):
            if not new_username.strip() or not new_password:
                st.error("Please fill in all fields.")
            elif len(new_password) < 8:
                st.error("Password must be at least 8 characters.")
            elif new_password != confirm_password:
                st.error("Passwords do not match.")
            else:
                success, message = register_user(new_username.strip(), new_password)
                if success:
                    st.success(message)
                    st.info("The new account has been created with the default user role.")
                else:
                    st.error(message)


# ---------------- USER DASHBOARD ----------------
def user_dashboard(user):
    st.markdown('<div class="main-title">User Dashboard</div>', unsafe_allow_html=True)
    st.markdown('<div class="subtitle">Upload and track your documents.</div>', unsafe_allow_html=True)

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
        type=["pdf", "docx"],
        key="document_uploader"
    )

    if uploaded_file and st.button("Upload Document", type="primary", key="upload_document_button"):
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
                add_document(user["id"], safe_name, file_path)
                st.success("Document uploaded successfully!")
                st.rerun()
        except Exception as error:
            if os.path.exists(file_path):
                os.remove(file_path)
            st.error(f"Upload failed: {error}")

    # ---------------- CAMERA DOCUMENT CAPTURE ----------------
    st.divider()
    st.subheader("📸 Capture an Invoice or Receipt")
    picture = st.camera_input(
        "Take a picture using your device camera",
        key="invoice_camera"
    )

    if picture is not None:
        st.image(picture, caption="Captured invoice preview", use_container_width=True)

        if st.button("Submit Captured Invoice", type="primary", key="submit_camera_invoice"):
            image_path = None
            try:
                image_bytes = picture.getvalue()
                if not image_bytes:
                    st.error("The captured image is empty.")
                elif len(image_bytes) > 10 * 1024 * 1024:
                    st.error("Maximum image size is 10 MB.")
                else:
                    image_name = f"invoice_{uuid.uuid4().hex}.jpg"
                    image_path = os.path.join(UPLOAD_DIR, image_name)
                    with open(image_path, "wb") as image_file:
                        image_file.write(image_bytes)
                    add_document(user["id"], image_name, image_path)
                    st.success("Invoice captured and submitted successfully!")
                    st.rerun()
            except Exception as error:
                if image_path and os.path.exists(image_path):
                    os.remove(image_path)
                st.error(f"Camera upload failed: {error}")

    st.divider()
    st.subheader("📁 My Documents")
    documents = get_documents(user["id"])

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


# ---------------- DOCUMENT PREVIEW ----------------
def preview_document(file_path):
    if not os.path.isfile(file_path):
        st.error("Document file not found.")
        return

    file_extension = os.path.splitext(file_path)[1].lower()
    try:
        if file_extension == ".pdf":
            with fitz.open(file_path) as pdf_document:
                st.caption(f"Total pages: {len(pdf_document)}")
                for page_number, page in enumerate(pdf_document):
                    st.markdown(f"**Page {page_number + 1}**")
                    pixmap = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
                    st.image(pixmap.tobytes("png"), use_container_width=True)

        elif file_extension == ".docx":
            word_document = Document(file_path)
            for paragraph in word_document.paragraphs:
                if paragraph.text.strip():
                    st.write(paragraph.text)
            for table in word_document.tables:
                table_data = [[cell.text for cell in row.cells] for row in table.rows]
                if table_data:
                    st.table(table_data)

        elif file_extension in [".jpg", ".jpeg", ".png"]:
            st.image(file_path, caption="Captured Invoice", use_container_width=True)

        else:
            st.info("Preview is currently available for PDF, DOCX, JPG, JPEG and PNG files.")
    except Exception as error:
        st.error(f"Unable to preview document: {error}")


# ---------------- ADMIN DASHBOARD ----------------
def admin_dashboard():
    st.markdown('<div class="main-title">Admin Dashboard</div>', unsafe_allow_html=True)
    st.markdown('<div class="subtitle">Review documents and manage user access.</div>', unsafe_allow_html=True)

    admin_create_account()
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
        if search.lower() in doc[1].lower() or search.lower() in doc[2].lower()
    ]

    if not filtered_documents:
        st.info("No documents match your search.")
        return

    for doc in filtered_documents:
        doc_id, username, filename, filepath, status, note, uploaded_at = doc
        with st.expander(f"📄 {filename} — {username} — {status}"):
            st.write(f"**Submitted by:** {username}")
            st.write(f"**File:** {filename}")
            st.write(f"**Uploaded:** {uploaded_at}")
            st.write(f"**Current status:** {status}")

            if os.path.isfile(filepath):
                action_view, action_download = st.columns(2)
                is_viewing = st.session_state.get("selected_document_id") == doc_id

                with action_view:
                    if st.button(
                        "🙈 Hide Document" if is_viewing else "👁 View Document",
                        key=f"view_{doc_id}",
                        use_container_width=True
                    ):
                        if is_viewing:
                            st.session_state.pop("selected_document_id", None)
                        else:
                            st.session_state["selected_document_id"] = doc_id
                        st.rerun()

                with action_download:
                    with open(filepath, "rb") as file:
                        file_data = file.read()
                    st.download_button(
                        "⬇ Download Document",
                        data=file_data,
                        file_name=filename,
                        key=f"download_{doc_id}",
                        use_container_width=True
                    )

                if st.session_state.get("selected_document_id") == doc_id:
                    st.divider()
                    preview_document(filepath)
            else:
                st.warning("Document file is missing.")

            st.divider()
            st.write("### Gemini AI Document Analysis")
            file_extension = os.path.splitext(filepath)[1].lower()

            if file_extension in [".pdf", ".docx"]:
                if st.button("Generate AI Summary", key=f"ai_{doc_id}"):
                    with st.spinner("Gemini is analyzing the document..."):
                        summary = summarize_document(filepath)
                    st.session_state[f"summary_{doc_id}"] = summary

                if f"summary_{doc_id}" in st.session_state:
                    st.write(st.session_state[f"summary_{doc_id}"])
            else:
                st.info(
                    "AI summary for camera images is not enabled yet. "
                    "Image OCR or Gemini Vision support can be added separately."
                )

            st.divider()
            st.write("### Admin Decision")
            admin_note = st.text_area(
                "Admin comments or rejection reason",
                value=note or "",
                key=f"note_{doc_id}"
            )

            col_a, col_b, col_c = st.columns(3)
            with col_a:
                if st.button("Approve", key=f"approve_{doc_id}", type="primary"):
                    update_status(doc_id, "Approved", admin_note)
                    st.success("Document approved.")
                    st.rerun()

            with col_b:
                if st.button("Reject", key=f"reject_{doc_id}"):
                    if not admin_note.strip():
                        st.warning("Please enter a rejection reason.")
                    else:
                        update_status(doc_id, "Rejected", admin_note)
                        st.success("Document rejected.")
                        st.rerun()

            with col_c:
                if st.button("Keep Pending", key=f"pending_{doc_id}"):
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
