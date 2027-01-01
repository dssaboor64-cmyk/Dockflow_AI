import base64
import os
import time
import uuid
import streamlit as st
from database import (
    init_db,
    create_user,
    authenticate_user,
    add_document,
    get_all_documents,
    get_user_documents,
    update_status,
)

try:
    from ai import summarize_document

    AI_IMPORT_ERROR = None
except Exception as exc:
    summarize_document = None
    AI_IMPORT_ERROR = str(exc)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
DOCUMENT_STATUSES = ["Pending", "Approved", "Rejected"]

RAW_WAREHOUSE_ROWS = [
    ("Her", "S3"),
    ("UPL", "HP"),
    ("UPL", "KM"),
    ("UPL", "RLMT"),
    ("UPL", "Top30"),
    ("UPL", "E-comm"),
    ("UPL", "Isl"),
    ("Sun", "HP"),
    ("Sun", "QB"),
    ("Sun", "KM"),
    ("Red", "S1"),
    ("Red", "S4"),
    ("Red", "S3"),
    ("Red", "HP"),
    ("Red", "OP"),
    ("Nutri", "Sigma"),
    ("Nutri", "Cmpny"),
    ("Mitchell", "rwp-Cantt"),
    ("Mitchell", "rwp-City"),
    ("Mitchell", "Isl"),
    ("Dal", "KM"),
    ("Dal", "HP"),
    ("EBM", "ISL-I/9"),
    ("Nes", "SMR"),
    ("Nes", "S3"),
    ("Nes", "S4"),
]


def build_warehouse_structure(rows):
    structure = {}
    for wh, sub in rows:
        wh_clean = wh.strip()
        sub_clean = sub.strip()
        subs = structure.setdefault(wh_clean, [])
        if sub_clean and sub_clean not in subs:
            subs.append(sub_clean)
    return structure


WAREHOUSE_STRUCTURE = build_warehouse_structure(RAW_WAREHOUSE_ROWS)


def folder_safe_name(name):
    return name.replace("/", "-").replace("\\", "-").strip()


def warehouse_dir_path(status, warehouse, subwarehouse=None):
    parts = [UPLOAD_DIR, status, folder_safe_name(warehouse)]
    if subwarehouse:
        parts.append(folder_safe_name(subwarehouse))
    return os.path.join(*parts)


def ensure_warehouse_folders():
    for status in DOCUMENT_STATUSES:
        for wh, subs in WAREHOUSE_STRUCTURE.items():
            if subs:
                for sub in subs:
                    os.makedirs(warehouse_dir_path(status, wh, sub), exist_ok=True)
            else:
                os.makedirs(warehouse_dir_path(status, wh), exist_ok=True)


def resolve_existing_filepath(filepath):
    if not filepath:
        return None
    normalized = os.path.normpath(filepath)
    if os.path.isfile(normalized):
        return normalized
    candidate = os.path.normpath(os.path.join(BASE_DIR, normalized))
    if os.path.isfile(candidate):
        return candidate
    return normalized


def parse_warehouse_from_path(filepath):
    if not filepath:
        return None, None, None

    parts = [p for p in os.path.normpath(filepath).split(os.sep) if p]
    lower_parts = [p.lower() for p in parts]
    if "uploads" not in lower_parts:
        return None, None, None

    idx = lower_parts.index("uploads")
    tail = parts[idx + 1 :]
    if len(tail) < 2:
        return None, None, None

    status_map = {s.lower(): s for s in DOCUMENT_STATUSES}
    status_folder = status_map.get(tail[0].lower())

    wh_map = {folder_safe_name(k).lower(): k for k in WAREHOUSE_STRUCTURE}
    warehouse = wh_map.get(tail[1].lower())
    subwarehouse = None

    if warehouse and len(tail) >= 3:
        sub_map = {
            folder_safe_name(s).lower(): s
            for s in WAREHOUSE_STRUCTURE.get(warehouse, [])
        }
        subwarehouse = sub_map.get(tail[2].lower())

    return status_folder, warehouse, subwarehouse


def save_user_file_to_warehouse(file_bytes, original_name, warehouse, subwarehouse=None):
    if warehouse not in WAREHOUSE_STRUCTURE:
        raise ValueError(f"Unknown warehouse: {warehouse}")

    subs = WAREHOUSE_STRUCTURE.get(warehouse, [])
    if subs:
        if not subwarehouse or subwarehouse not in subs:
            raise ValueError(f"Select a valid sub-warehouse for {warehouse}.")
        target_dir = warehouse_dir_path("Pending", warehouse, subwarehouse)
    else:
        target_dir = warehouse_dir_path("Pending", warehouse)

    os.makedirs(target_dir, exist_ok=True)
    safe_name = os.path.basename(original_name).strip()
    unique_name = f"{uuid.uuid4().hex}_{safe_name}"
    full_path = os.path.normpath(os.path.join(target_dir, unique_name))

    with open(full_path, "wb") as f:
        f.write(file_bytes)

    return safe_name, full_path


def move_document_status_folder(
    doc_id,
    filepath,
    new_status,
    admin_note,
    fallback_warehouse=None,
    fallback_subwarehouse=None,
):
    resolved_path = resolve_existing_filepath(filepath)
    _, warehouse, subwarehouse = parse_warehouse_from_path(resolved_path)

    if not warehouse and fallback_warehouse and fallback_warehouse != "All":
        warehouse = fallback_warehouse
        if fallback_subwarehouse and fallback_subwarehouse != "All Sub-Warehouses":
            subwarehouse = fallback_subwarehouse

    if not warehouse:
        update_status(doc_id, new_status, admin_note)
        return resolved_path

    dest_dir = warehouse_dir_path(new_status, warehouse, subwarehouse)
    os.makedirs(dest_dir, exist_ok=True)

    filename = os.path.basename(resolved_path or f"doc_{doc_id}")
    dest_path = os.path.normpath(os.path.join(dest_dir, filename))

    if resolved_path and os.path.isfile(resolved_path):
        if os.path.abspath(resolved_path) != os.path.abspath(dest_path):
            if os.path.exists(dest_path):
                stem, ext = os.path.splitext(filename)
                dest_path = os.path.normpath(
                    os.path.join(dest_dir, f"{stem}_{uuid.uuid4().hex[:6]}{ext}")
                )
            os.replace(resolved_path, dest_path)
        update_status(doc_id, new_status, admin_note, filepath=dest_path)
        return dest_path

    update_status(doc_id, new_status, admin_note)
    return resolved_path


def _watermark_data_uri():
    asset_candidates = [
        os.path.join(BASE_DIR, "assets", "sigma_logo.png"),
        os.path.join(BASE_DIR, "sigma_logo.png"),
    ]
    for path in asset_candidates:
        if os.path.isfile(path):
            with open(path, "rb") as f:
                encoded = base64.b64encode(f.read()).decode("ascii")
            return f"data:image/png;base64,{encoded}"

    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' width='900' height='600' viewBox='0 0 900 600'>"
        "<text x='50%' y='50%' dominant-baseline='middle' text-anchor='middle' "
        "font-family='Arial, sans-serif' font-size='260' font-weight='900' "
        "fill='%238b1e24' fill-opacity='0.18' letter-spacing='14'>SD</text>"
        "<text x='50%' y='78%' dominant-baseline='middle' text-anchor='middle' "
        "font-family='Arial, sans-serif' font-size='44' font-weight='800' "
        "fill='%238b1e24' fill-opacity='0.22' letter-spacing='14'>SIGMA</text>"
        "</svg>"
    )
    return f"data:image/svg+xml,{svg}"


def apply_sigma_watermark():
    uri = _watermark_data_uri()
    st.markdown(
        f"""
        <style>
        [data-testid="stAppViewContainer"] {{
            position: relative;
            min-height: 100vh;
            overflow-x: hidden;
            overflow-y: auto;
            background: #f8f9fa;
        }}
        [data-testid="stAppViewContainer"]::before {{
            content: "";
            position: fixed;
            top: 0;
            left: 0;
            width: 100vw;
            height: 100vh;
            background-image: url("{uri}");
            background-repeat: no-repeat;
            background-position: center 55%;
            background-size: min(72vw, 780px);
            opacity: 0.14;
            filter: blur(8px) saturate(0.75);
            pointer-events: none;
            z-index: 0;
        }}
        [data-testid="stAppViewContainer"] > .main,
        section.main,
        [data-testid="stMainBlockContainer"] {{
            overflow: visible !important;
            max-height: none !important;
        }}
        [data-testid="stSidebar"] {{
            position: relative;
            z-index: 2;
        }}

        /* Compact margins & padding */
        [data-testid="stMainBlockContainer"] {{
            padding: 0.65rem 1.25rem 1.25rem 1.25rem !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] {{
            gap: 0.3rem !important;
        }}
        [data-testid="stMainBlockContainer"] hr {{
            margin: 0.35rem 0 !important;
        }}

        /* Frosted readable surfaces over the blurred watermark */
        [data-testid="stForm"],
        [data-testid="stExpander"],
        [data-testid="stMetric"] {{
            background: rgba(255, 255, 255, 0.9) !important;
            backdrop-filter: blur(6px);
            border-radius: 8px;
            padding: 0.5rem 0.7rem !important;
        }}

        /* Compact labels, inputs, and buttons */
        [data-testid="stWidgetLabel"] {{
            margin-bottom: 0.1rem !important;
            min-height: 0 !important;
        }}
        [data-testid="stWidgetLabel"] p {{
            font-size: 12px !important;
            line-height: 1.2 !important;
        }}
        section.main [data-baseweb="select"] > div,
        section.main .stTextInput input {{
            min-height: 32px !important;
            height: 32px !important;
            font-size: 12.5px !important;
            padding: 2px 8px !important;
        }}
        section.main .stButton > button {{
            min-height: 32px !important;
            height: 32px !important;
            padding: 2px 10px !important;
            font-size: 12.5px !important;
            font-weight: 600 !important;
            border-radius: 6px !important;
        }}

        /* Status button colors: Pending = Yellow, Approved = Green, Rejected = Red */
        .st-key-main_status_Approved > button,
        .st-key-main_status_Approved > button:hover,
        [class*="st-key-approve_"] > button,
        [class*="st-key-approve_"] > button:hover {{
            background-color: #16a34a !important;
            border-color: #15803d !important;
            color: #ffffff !important;
        }}
        .st-key-main_status_Pending > button,
        .st-key-main_status_Pending > button:hover,
        [class*="st-key-pending_"] > button,
        [class*="st-key-pending_"] > button:hover {{
            background-color: #eab308 !important;
            border-color: #ca8a04 !important;
            color: #111827 !important;
        }}
        .st-key-main_status_Rejected > button,
        .st-key-main_status_Rejected > button:hover,
        [class*="st-key-reject_"] > button,
        [class*="st-key-reject_"] > button:hover {{
            background-color: #dc2626 !important;
            border-color: #b91c1c !important;
            color: #ffffff !important;
        }}
        .st-key-main_status_Approved > button[kind="primary"] {{
            box-shadow: 0 0 0 2px #14532d inset !important;
        }}
        .st-key-main_status_Pending > button[kind="primary"] {{
            box-shadow: 0 0 0 2px #854d0e inset !important;
        }}
        .st-key-main_status_Rejected > button[kind="primary"] {{
            box-shadow: 0 0 0 2px #7f1d1d inset !important;
        }}

        /* Centered login form card & submit button */
        [data-testid="stForm"] {{
            max-width: 420px;
            width: 100% !important;
            margin: 1.25rem auto !important;
            padding: 1.25rem 1.5rem !important;
        }}
        [data-testid="stForm"] [data-testid="stFormSubmitButton"] {{
            display: flex;
            justify-content: center;
        }}
        [data-testid="stForm"] [data-testid="stFormSubmitButton"] > button {{
            min-width: 140px;
            width: auto !important;
        }}

        .sigma-header {{
            font-size: 1.55rem;
            font-weight: 700;
            margin-bottom: 1rem;
            padding-top: 0.5rem;
        }}
        .sigma-header span {{
            color: #b91c1c;
        }}
        .sigma-section-title {{
            font-size: 0.9rem;
            font-weight: 700;
            margin-top: 0.25rem;
            margin-bottom: 1rem;
        }}
        div:has(> .status-btn-pending) + div button,
        [class*="st-key-main_status_Pending"] button {{
            background-color: #eab308 !important;
            border: 1px solid #ca8a04 !important;
            color: #111827 !important;
        }}
        div:has(> .status-btn-approved) + div button,
        [class*="st-key-main_status_Approved"] button {{
            background-color: #16a34a !important;
            border: 1px solid #15803d !important;
            color: #ffffff !important;
        }}
        div:has(> .status-btn-rejected) + div button,
        [class*="st-key-main_status_Rejected"] button {{
            background-color: #dc2626 !important;
            border: 1px solid #b91c1c !important;
            color: #ffffff !important;
        }}
        [data-testid="stSidebar"] > div:first-child {{
            display: flex;
            flex-direction: column;
            height: 100vh;
            padding-bottom: 1rem;
        }}
        [data-testid="stExpander"] [data-testid="stForm"] {{
            margin: 0.5rem auto !important;
            max-width: 100% !important;
        }}
                [data-testid="stPopover"] > button {{
            border-radius: 999px !important;
            background: rgba(255, 255, 255, 0.92) !important;
            border: 1px solid rgba(0, 0, 0, 0.12) !important;
            font-weight: 600 !important;
            padding: 0.25rem 0.75rem !important;
        }}
        .sigma-sidebar-logo {{
            display: flex;
            justify-content: center;
            align-items: center;
            padding: 0.75rem 0.5rem 1rem 0.5rem;
            border-bottom: 1px solid rgba(0, 0, 0, 0.08);
            margin-bottom: 0;
        }}
        .sigma-sidebar-logo img {{
            max-width: 150px;
            max-height: 72px;
            object-fit: contain;
        }}
        .sigma-sidebar-spacer {{
            flex: 0 0 auto !important;
            height: 140px;
        }}

                .doc-row-title {{
            font-weight: 500;
            font-size: 0.95rem;
            padding: 0.45rem 0.25rem;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            background-color: rgba(255, 255, 255, 0.92);
        }}
        [data-testid="stMainBlockContainer"] .st-key-doc_eye_btn button,
        [data-testid="stMainBlockContainer"] .st-key-doc_dl_btn button {{
            padding: 0.25rem 0.45rem !important;
            min-height: 34px !important;
            border-radius: 8px !important;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def preview_document(filepath):
    ext = os.path.splitext(filepath)[1].lower()
    if ext in [".png", ".jpg", ".jpeg", ".webp"]:
        st.image(filepath, use_container_width=True)
    elif ext == ".pdf":
        try:
            import fitz

            doc = fitz.open(filepath)
            page_count = len(doc)
            page_idx = st.number_input(
                "PDF Page",
                min_value=1,
                max_value=max(page_count, 1),
                value=1,
                key=f"pdf_page_{filepath}",
            )
            pix = doc[page_idx - 1].get_pixmap(dpi=140)
            st.image(pix.tobytes("png"), use_container_width=True)
            doc.close()
        except Exception as exc:
            st.info(f"PDF preview unavailable ({exc}). Use Download Document.")
    elif ext == ".docx":
        try:
            import docx

            doc = docx.Document(filepath)
            text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
            st.text_area("Document Text", value=text or "(Empty document)", height=260, disabled=True)
        except Exception as exc:
            st.info(f"DOCX preview unavailable ({exc}). Use Download Document.")
    else:
        st.info("Preview not available for this file type.")


def render_animated_metrics(
    total,
    approved,
    rejected,
    pending,
    scope_key="global",
    animate_on_change=True,
):
    targets = {
        "total": int(total),
        "approved": int(approved),
        "rejected": int(rejected),
        "pending": int(pending),
    }

    st.session_state.setdefault("admin_metric_counts_by_scope", {})
    st.session_state.setdefault("admin_metrics_initialized_scopes", set())

    prev = st.session_state["admin_metric_counts_by_scope"].get(scope_key)
    initialized = scope_key in st.session_state["admin_metrics_initialized_scopes"]

    m1, m2, m3, m4 = st.columns(4)
    slots = [
        (m1, "total", "Total Files"),
        (m2, "approved", "Approved Files"),
        (m3, "rejected", "Rejected Files"),
        (m4, "pending", "Pending Files"),
    ]
    placeholders = {key: col.empty() for col, key, _ in slots}

    should_animate = animate_on_change and (not initialized or prev != targets)

    if should_animate:
        steps = 16
        start = {k: 0 for k in targets} if not initialized or not prev else prev
        for step in range(1, steps + 1):
            progress = step / steps
            for key, label in [(k, lbl) for _, k, lbl in slots]:
                val = round(start[key] + (targets[key] - start[key]) * progress)
                placeholders[key].metric(label, val)
            time.sleep(0.04)

    for key, label in [(k, lbl) for _, k, lbl in slots]:
        placeholders[key].metric(label, targets[key])

    st.session_state["admin_metric_counts_by_scope"][scope_key] = targets
    st.session_state["admin_metrics_initialized_scopes"].add(scope_key)


def admin_sidebar_navigation(
    documents,
    parsed_docs,
    selected_warehouse="All",
    selected_subwarehouse="All Sub-Warehouses",
):
    logo_uri = _watermark_data_uri()
    st.session_state.setdefault("admin_nav", "Overview")

    with st.sidebar:
        # 1. Sigma logo
        st.markdown(
            f"""
            <div class="sigma-sidebar-logo">
                <img src="{logo_uri}" alt="Sigma Logo" />
            </div>
            """,
            unsafe_allow_html=True,
        )

        # 2. Overview & 3. Create User
        for key, label in [("Overview", "Overview"), ("Create User", "Create User")]:
            is_active = st.session_state.admin_nav == key
            if st.button(
                label,
                key=f"admin_nav_{key}",
                use_container_width=True,
                type="primary" if is_active else "secondary",
            ):
                st.session_state.admin_nav = key
                if key == "Overview":
                    st.session_state.pop("admin_metric_counts_by_scope", None)
                    st.session_state["admin_metrics_initialized_scopes"] = set()
                st.rerun()

        # 4. Statuses (only on Overview)
        if st.session_state.admin_nav == "Overview":
            if st.session_state.get("admin_status_filter") not in DOCUMENT_STATUSES:
                st.session_state["admin_status_filter"] = "Pending"

            wh_scoped_docs = [
                (doc, doc_wh, doc_sub)
                for doc, doc_wh, doc_sub in parsed_docs
                if selected_warehouse == "All"
                or (
                    doc_wh
                    and doc_wh.lower() == selected_warehouse.lower()
                    and (
                        selected_subwarehouse == "All Sub-Warehouses"
                        or (doc_sub and doc_sub.lower() == selected_subwarehouse.lower())
                    )
                )
            ]

            p_cnt = sum(1 for d, _, _ in wh_scoped_docs if d[4] == "Pending")
            a_cnt = sum(1 for d, _, _ in wh_scoped_docs if d[4] == "Approved")
            r_cnt = sum(1 for d, _, _ in wh_scoped_docs if d[4] == "Rejected")

            st.markdown("")
            status_buttons = [
                ("Pending", "Pending"),
                ("Approved", "Approved"),
                ("Rejected", "Rejected"),
            ]
            st.markdown('<div class="sigma-status-stack">', unsafe_allow_html=True)
            for status_key, label in status_buttons:
                is_active = st.session_state.admin_status_filter == status_key
                st.markdown(f'<div class="status-btn-{status_key.lower()}">', unsafe_allow_html=True)
                if st.button(
                    label,
                    key=f"main_status_{status_key}",
                    use_container_width=True,
                    type="primary" if is_active else "secondary",
                ):
                    st.session_state.admin_status_filter = status_key
                    st.rerun()
                st.markdown("</div>", unsafe_allow_html=True)
            st.markdown("</div>", unsafe_allow_html=True)

        # 5. Logout at the bottom of the admin sidebar
    return st.session_state.admin_nav


def _avatar_data_uri(role: str) -> str:
    role_norm = (role or "user").lower()
    candidates = [
        os.path.join(BASE_DIR, "assets", "Admin_logo.png"),
        os.path.join(
            BASE_DIR,
            "assets",
            "admin_shield.png" if role_norm == "admin" else "user_avatar.png",
        ),
    ]
    for asset_path in candidates:
        if os.path.isfile(asset_path):
            with open(asset_path, "rb") as f:
                encoded = base64.b64encode(f.read()).decode("ascii")
            return f"data:image/png;base64,{encoded}"

    # Fallback SVG if no PNG exists yet
    svg = (
        "<svg xmlns='http://www.w3.org/2000/svg' width='64' height='64' viewBox='0 0 64 64'>"
        "<circle cx='32' cy='32' r='30' fill='%23ffffff' stroke='%23111827' stroke-width='3'/>"
        "<circle cx='32' cy='24' r='9' fill='%23111827'/>"
        "<path d='M16 50c3-8 9.5-12 16-12s13 4 16 12' fill='%23111827'/>"
        "</svg>"
    )
    return f"data:image/svg+xml,{svg}"


def _clear_session_and_go_login():
    st.session_state.user = None
    st.session_state.selected_document_id = None
    st.session_state.pop("last_upload", None)
    st.session_state.pop("admin_metric_counts_by_scope", None)
    st.session_state["admin_metrics_initialized_scopes"] = set()
    st.rerun()


def render_top_account_menu(user):
    role = (user.get("role") or "user").lower()
    avatar_uri = _avatar_data_uri(role)

    st.markdown(
        f"""
        <style>
        [data-testid="stMainBlockContainer"] [data-testid="stPopover"] {{
            margin-top: 28px !important;
            padding-top: 24px !important;
            display: flex !important;
            justify-content: flex-end !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stPopover"] > button {{
            width: 44px !important;
            height: 44px !important;
            min-width: 44px !important;
            min-height: 44px !important;
            padding: 0 !important;
            border-radius: 50% !important;
            background-color: #ffffff !important;
            background-image: url("{avatar_uri}") !important;
            background-size: 28px 28px !important;
            background-position: center !important;
            background-repeat: no-repeat !important;
            border: 1.5px solid #111827 !important;
            box-shadow: 0 1px 4px rgba(0, 0, 0, 0.12) !important;
            color: transparent !important;
            font-size: 0 !important;
            overflow: hidden !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stPopover"] > button * {{
            opacity: 0 !important;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )

    header_col, menu_col = st.columns([0.9, 0.1], vertical_alignment="center")
    with header_col:
        st.markdown(
            '<div class="sigma-header" style="padding-top: 28px; margin-bottom: 0.4rem;">'
            'Sigma <span>Expense</span></div>',
            unsafe_allow_html=True,
        )
    with menu_col:
        with st.popover("Account", use_container_width=False):
            if st.button("Login", key=f"popover_login_{role}", use_container_width=True):
                _clear_session_and_go_login()
            if st.button(
                "Logout",
                key=f"popover_logout_{role}",
                type="primary",
                use_container_width=True,
            ):
                _clear_session_and_go_login()
def admin_dashboard():
    st.session_state.setdefault("admin_nav", "Overview")
    st.session_state.setdefault("admin_status_filter", "Pending")

    documents = get_all_documents()
    parsed_docs = []
    for doc in documents:
        _, _, _, filepath, *_ = doc
        _, doc_wh, doc_sub = parse_warehouse_from_path(resolve_existing_filepath(filepath))
        parsed_docs.append((doc, doc_wh, doc_sub))

    selected_warehouse = st.session_state.get("main_warehouse_select", "All")
    selected_subwarehouse = st.session_state.get(
        f"main_subwarehouse_select_{selected_warehouse}",
        "All Sub-Warehouses",
    )

    active_nav = admin_sidebar_navigation(
        documents,
        parsed_docs,
        selected_warehouse=selected_warehouse,
        selected_subwarehouse=selected_subwarehouse,
    )

    render_top_account_menu(st.session_state.user)

    if active_nav == "Create User":
        total = len(documents)
        approved = sum(1 for doc in documents if doc[4] == "Approved")
        rejected = sum(1 for doc in documents if doc[4] == "Rejected")
        pending = sum(1 for doc in documents if doc[4] == "Pending")
        render_animated_metrics(total, approved, rejected, pending, scope_key="create_user")
        st.divider()
        admin_create_account()
        return

    wh_options = ["All"] + list(WAREHOUSE_STRUCTURE.keys())
    narrow_col, _ = st.columns([0.32, 0.68])
    with narrow_col:
        selected_warehouse = st.selectbox(
            "Business",
            options=wh_options,
            format_func=lambda w: w,
            key="main_warehouse_select",
        )

        if selected_warehouse == "All":
            sub_options = ["All Sub-Warehouses"]
        else:
            sub_options = ["All Sub-Warehouses"] + WAREHOUSE_STRUCTURE.get(selected_warehouse, [])

        selected_subwarehouse = st.selectbox(
            "Warehouse",
            options=sub_options,
            key=f"main_subwarehouse_select_{selected_warehouse}",
        )

    wh_scoped_docs = [
        (doc, doc_wh, doc_sub)
        for doc, doc_wh, doc_sub in parsed_docs
        if selected_warehouse == "All"
        or (
            doc_wh
            and doc_wh.lower() == selected_warehouse.lower()
            and (
                selected_subwarehouse == "All Sub-Warehouses"
                or (doc_sub and doc_sub.lower() == selected_subwarehouse.lower())
            )
        )
    ]

    scoped_total = len(wh_scoped_docs)
    scoped_approved = sum(1 for d, _, _ in wh_scoped_docs if d[4] == "Approved")
    scoped_rejected = sum(1 for d, _, _ in wh_scoped_docs if d[4] == "Rejected")
    scoped_pending = sum(1 for d, _, _ in wh_scoped_docs if d[4] == "Pending")
    scope_key = f"{selected_warehouse}::{selected_subwarehouse}"

    render_animated_metrics(
        scoped_total,
        scoped_approved,
        scoped_rejected,
        scoped_pending,
        scope_key=scope_key,
    )

    st.divider()

    active_status = st.session_state.admin_status_filter
    filtered_documents = [
        (doc, doc_wh, doc_sub)
        for doc, doc_wh, doc_sub in wh_scoped_docs
        if doc[4] == active_status
    ]

    if not filtered_documents:
        st.info("No documents match this business, warehouse, or status.")
        return

    for doc, doc_wh, doc_sub in filtered_documents:
        doc_id, username, filename, filepath, status, note, uploaded_at = doc
        folder_label = (
            f"{doc_wh} / {doc_sub}"
            if doc_wh and doc_sub
            else (doc_wh or "Root uploads")
        )
        resolved_path = resolve_existing_filepath(filepath)
        active_path = resolved_path or filepath
        has_file = bool(resolved_path and os.path.isfile(resolved_path))
        is_viewing = st.session_state.selected_document_id == doc_id
        open_key = f"doc_open_{doc_id}"
        st.session_state.setdefault(open_key, False)

        with st.container(border=True):
            title_col, toggle_col, eye_col, dl_col = st.columns(
                [0.74, 0.10, 0.08, 0.08],
                vertical_alignment="center",
            )

            with title_col:
                st.markdown(
                    f'<div class="doc-row-title">'
                    f'{doc_wh or "Root uploads"} | {doc_sub or "-"} | {filename} | {status}'
                    f'</div>',
                    unsafe_allow_html=True,
                )

            with toggle_col:
                if st.button(
                    "▾" if st.session_state[open_key] else "▸",
                    key=f"toggle_{doc_id}",
                    use_container_width=True,
                    help="Expand / collapse details",
                ):
                    st.session_state[open_key] = not st.session_state[open_key]
                    st.rerun()

            with eye_col:
                with st.container(key=f"doc_eye_btn_{doc_id}"):
                    if st.button(
                        ":material/visibility_off:" if is_viewing else ":material/visibility:",
                        key=f"view_{doc_id}",
                        use_container_width=True,
                        disabled=not has_file,
                        help="Hide Document" if is_viewing else "View Document",
                    ):
                        st.session_state.selected_document_id = None if is_viewing else doc_id
                        st.session_state[open_key] = True
                        st.rerun()

            with dl_col:
                with st.container(key=f"doc_dl_btn_{doc_id}"):
                    if has_file:
                        with open(resolved_path, "rb") as file:
                            file_data = file.read()
                        st.download_button(
                            ":material/download:",
                            data=file_data,
                            file_name=filename,
                            key=f"download_{doc_id}",
                            use_container_width=True,
                            help="Download Document",
                        )
                    else:
                        st.button(
                            ":material/download:",
                            key=f"download_disabled_{doc_id}",
                            use_container_width=True,
                            disabled=True,
                        )

            if st.session_state[open_key] or is_viewing:
                st.divider()
                c1, c2 = st.columns(2)
                with c1:
                    st.write(f"**Submitted by:** {username}")
                    st.write(f"**Filename:** {filename}")
                    st.write(f"**Business / Warehouse:** {folder_label}")
                with c2:
                    st.write(f"**Uploaded:** {uploaded_at}")
                    st.write(f"**Current status:** {status}")
                    if note:
                        st.write(f"**Note:** {note}")

                if not has_file:
                    st.warning("The uploaded document file is missing.")

                if is_viewing and has_file:
                    st.divider()
                    st.markdown("### Document Preview")
                    preview_document(resolved_path)

                st.divider()
                st.markdown("### Gemini AI Document Analysis")
                extension = os.path.splitext(active_path)[1].lower()
                if extension in [".pdf", ".docx"]:
                    if summarize_document is None:
                        st.info(f"AI summary unavailable: {AI_IMPORT_ERROR}")
                    elif st.button("Generate AI Summary", key=f"ai_{doc_id}", type="primary"):
                        with st.spinner("Gemini is analyzing the document..."):
                            try:
                                st.session_state[f"summary_{doc_id}"] = summarize_document(active_path)
                            except Exception as exc:
                                st.error(f"AI analysis failed: {exc}")

                    if f"summary_{doc_id}" in st.session_state:
                        st.markdown("#### AI Summary")
                        st.write(st.session_state[f"summary_{doc_id}"])
                else:
                    st.info("AI summaries are currently enabled for PDF and DOCX files.")

                st.divider()
                st.markdown("### Admin Review")
                st.caption(f"Current status: **{status}**")
                admin_note = st.text_area(
                    "Admin comments or rejection reason",
                    value=note or "",
                    key=f"note_{doc_id}",
                    placeholder="Write your review comments here...",
                )

                approve_col, reject_col, pending_col = st.columns(3)

                with approve_col:
                    if st.button(
                        "Approve",
                        type="primary" if status != "Approved" else "secondary",
                        key=f"approve_{doc_id}",
                        use_container_width=True,
                    ):
                        new_path = move_document_status_folder(
                            doc_id,
                            filepath,
                            "Approved",
                            admin_note,
                            fallback_warehouse=selected_warehouse,
                            fallback_subwarehouse=selected_subwarehouse,
                        )
                        dest_msg = os.path.dirname(new_path) if new_path else "Approved folder"
                        st.success(f"Approved and moved to {dest_msg}.")
                        st.rerun()

                with reject_col:
                    if st.button(
                        "Reject",
                        type="primary" if status == "Rejected" else "secondary",
                        key=f"reject_{doc_id}",
                        use_container_width=True,
                    ):
                        if not admin_note.strip():
                            st.warning("Please provide a reason for rejection.")
                        else:
                            new_path = move_document_status_folder(
                                doc_id,
                                filepath,
                                "Rejected",
                                admin_note,
                                fallback_warehouse=selected_warehouse,
                                fallback_subwarehouse=selected_subwarehouse,
                            )
                            dest_msg = os.path.dirname(new_path) if new_path else "Rejected folder"
                            st.success(f"Rejected and moved to {dest_msg}.")
                            st.rerun()

                with pending_col:
                    if st.button(
                        "Keep Pending",
                        type="primary" if status == "Pending" else "secondary",
                        key=f"pending_{doc_id}",
                        use_container_width=True,
                    ):
                        new_path = move_document_status_folder(
                            doc_id,
                            filepath,
                            "Pending",
                            admin_note,
                            fallback_warehouse=selected_warehouse,
                            fallback_subwarehouse=selected_subwarehouse,
                        )
                        dest_msg = os.path.dirname(new_path) if new_path else "Pending folder"
                        st.info(f"Moved back to {dest_msg}.")
                        st.rerun()

def render_user_sidebar():
    logo_uri = _watermark_data_uri()
    with st.sidebar:
        st.markdown(
            f"""
            <div class="sigma-sidebar-logo">
                <img src="{logo_uri}" alt="Sigma Logo" />
            </div>
            <div class="sigma-sidebar-spacer"></div>
            """,
            unsafe_allow_html=True,
        )
        if st.button(
            _role_button_label("logout", "user"),
            key="user_logout_btn",
            use_container_width=True,
        ):
            st.session_state.user = None
            st.session_state.selected_document_id = None
            st.session_state.pop("last_upload", None)
            st.rerun()


def user_dashboard(user):
    render_top_account_menu(st.session_state.user)
    st.caption(f"Signed in as **{user['username']}**")

    with st.container(border=True):
        biz_col, wh_col = st.columns(2)
        with biz_col:
            business = st.selectbox(
                "Business",
                list(WAREHOUSE_STRUCTURE.keys()),
                key="user_business",
            )
        warehouses = WAREHOUSE_STRUCTURE.get(business, [])
        with wh_col:
            warehouse = (
                st.selectbox("Warehouse", warehouses, key=f"user_warehouse_{business}")
                if warehouses
                else None
            )

        upload_tab, camera_tab = st.tabs(["Upload File", "Camera"])

        with upload_tab:
            uploaded_file = st.file_uploader(
                "Upload Expense Document",
                type=["pdf", "docx", "png", "jpg", "jpeg", "webp"],
                key="user_file_uploader",
            )
            if uploaded_file is not None and st.button(
                "Submit Document",
                type="primary",
                key="submit_uploaded_doc",
                use_container_width=True,
            ):
                try:
                    safe_name, saved_path = save_user_file_to_warehouse(
                        uploaded_file.getvalue(),
                        uploaded_file.name,
                        business,
                        warehouse,
                    )
                    add_document(user["id"], safe_name, saved_path)
                    st.session_state["last_upload"] = {
                        "ok": True,
                        "filename": safe_name,
                        "business": business,
                        "warehouse": warehouse or "-",
                    }
                except Exception as exc:
                    st.session_state["last_upload"] = {
                        "ok": False,
                        "filename": uploaded_file.name,
                        "error": str(exc),
                    }
                st.rerun()

        with camera_tab:
            camera_photo = st.camera_input("Capture Receipt", key="user_camera_input")
            if camera_photo is not None and st.button(
                "Submit Photo",
                type="primary",
                key="submit_camera_doc",
                use_container_width=True,
            ):
                photo_name = f"camera_{uuid.uuid4().hex[:8]}.jpg"
                try:
                    safe_name, saved_path = save_user_file_to_warehouse(
                        camera_photo.getvalue(),
                        photo_name,
                        business,
                        warehouse,
                    )
                    add_document(user["id"], safe_name, saved_path)
                    st.session_state["last_upload"] = {
                        "ok": True,
                        "filename": safe_name,
                        "business": business,
                        "warehouse": warehouse or "-",
                    }
                except Exception as exc:
                    st.session_state["last_upload"] = {
                        "ok": False,
                        "filename": photo_name,
                        "error": str(exc),
                    }
                st.rerun()

    last_upload = st.session_state.get("last_upload")
    if last_upload:
        with st.container(border=True):
            if last_upload["ok"]:
                st.success(
                    f"**Uploaded successfully:** {last_upload['filename']} "
                    f"({last_upload['business']} | {last_upload['warehouse']})"
                )
            else:
                st.error(
                    f"**Upload failed:** {last_upload['filename']} — {last_upload['error']}"
                )

def _role_button_label(action: str, role: str | None = None) -> str:
    role_norm = (role or "user").lower()
    if action == "login":
        return "🛡️ Admin Sign In" if role_norm == "admin" else "👤 Sign In"
    if action == "logout":
        return "🛡️ Admin Logout" if role_norm == "admin" else "🚪 Logout"
    return action

def login_view():
    st.markdown(
        '<div class="sigma-header" style="text-align:center; margin-top: 18vh;">Sigma <span>Expense Portal</span></div>',
        unsafe_allow_html=True,
    )
    with st.form("login_form"):
        username = st.text_input("Username", key="login_username")
        password = st.text_input("Password", type="password", key="login_password")
        submitted = st.form_submit_button("Sign In", type="primary")

    if submitted:
        auth_user = authenticate_user(username.strip(), password)
        if auth_user:
            if isinstance(auth_user, dict):
                st.session_state.user = auth_user
            else:
                st.session_state.user = {
                    "id": auth_user[0],
                    "username": auth_user[1],
                    "role": auth_user[2] if len(auth_user) > 2 else "user",
                }
            st.session_state.pop("admin_metric_counts_by_scope", None)
            st.session_state["admin_metrics_initialized_scopes"] = set()
            st.session_state.selected_document_id = None
            st.rerun()
        else:
            st.error("Invalid username or password.")


def main():
    st.set_page_config(page_title="Sigma Expense Portal", layout="wide")
    apply_sigma_watermark()

    st.session_state.setdefault("selected_document_id", None)
    st.session_state.setdefault("user", None)

    init_db()
    ensure_warehouse_folders()

    user = st.session_state.user
    if not user:
        login_view()
        return

    if user.get("role") == "admin":
        admin_dashboard()
    else:
        render_user_sidebar()
        user_dashboard(user)


if __name__ == "__main__":
    main()