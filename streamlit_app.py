import pandas as pd
import streamlit as st

import paxb_app as core

st.set_page_config(page_title="PAXB", layout="wide")

st.title("Công cụ tính Phương Án Xả Băng")
st.caption(f"Phiên bản v{core.APP_VERSION}")

with st.sidebar:
    st.header("Tham số")
    steel_density = st.number_input("Tỷ trọng thép (g/cm³)", value=7.85, step=0.01)
    min_waste = st.number_input("Băng biên ít nhất (mm)", value=5.0, step=0.5)
    thickness = st.number_input("Độ dày thép (mm)", value=2.0, step=0.1)
    max_strands = st.number_input("Số băng tối đa / lần xả", value=30, min_value=1, step=1)
    strip_unit = st.radio("Đơn vị khổ băng", ["mm", "inch"])

    try:
        with open(core.TEMPLATE_PATH, "rb") as f:
            template_bytes = f.read()
        st.download_button("Tải file .xlsx mẫu", data=template_bytes, file_name="PAXB_mau.xlsx")
    except Exception:
        pass

if "data_version" not in st.session_state:
    st.session_state["data_version"] = 0
if "mother_data" not in st.session_state:
    st.session_state["mother_data"] = core._default_mother_coil_data()
if "strip_data" not in st.session_state:
    st.session_state["strip_data"] = core._default_strip_data()

st.markdown("Upload file .xlsx để nạp nhanh 2 bảng (sheet `Khổ băng` và `Cuộn mẹ`).")
upload = st.file_uploader("Chọn file .xlsx", type=["xlsx"])

if upload is not None:
    try:
        xl = pd.ExcelFile(upload)
        strip_df = None
        mother_df = None
        for sheet in xl.sheet_names:
            low = sheet.strip().lower().replace(" ", "").replace("_", "")
            df = xl.parse(sheet)
            df.columns = [str(c).strip().lower().replace(" ", "") for c in df.columns]
            if low in ("khổbăng", "khobang", "strip", "width") or "strip" in low:
                if "width" in df.columns and "weight" in df.columns:
                    strip_df = df[["width", "weight"]]
            elif low in ("cuộnmẹ", "cuonme", "mothercoil", "mother") or "mother" in low or "cuon" in low:
                if "width" in df.columns and "weight" in df.columns:
                    sll = df["sll"] if "sll" in df.columns else 0
                    mother_df = pd.DataFrame({"width": df["width"], "weight": df["weight"], "sll": sll})
        if strip_df is not None:
            st.session_state["strip_data"] = strip_df
        if mother_df is not None:
            st.session_state["mother_data"] = mother_df
        st.session_state["data_version"] += 1
        st.rerun()
    except Exception as exc:
        st.error(f"Lỗi đọc file: {exc}")

ver = st.session_state["data_version"]

col1, col2 = st.columns(2)
with col1:
    st.subheader("Cuộn mẹ (width, weight, sll)")
    mother_edit = st.data_editor(
        st.session_state["mother_data"],
        num_rows="dynamic",
        key=f"mother_ed_{ver}",
    )
with col2:
    st.subheader("Khổ băng yêu cầu (width, weight)")
    strip_edit = st.data_editor(
        st.session_state["strip_data"],
        num_rows="dynamic",
        key=f"strip_ed_{ver}",
    )

if st.button("Chạy Phương Án", type="primary"):
    mother_specs = []
    mdf = mother_edit if mother_edit is not None else core._default_mother_coil_data()
    has_sll = "sll" in mdf.columns
    for _, row in mdf.iterrows():
        try:
            W = float(row["width"])
            cw = float(row["weight"])
            sll = int(float(row["sll"])) if has_sll and pd.notna(row["sll"]) else 0
        except (TypeError, ValueError):
            continue
        if W > 0 and cw > 0:
            mother_specs.append((W, cw, max(0, sll)))

    if not mother_specs:
        st.error("Không có dữ liệu cuộn mẹ hợp lệ.")
    else:
        data = []
        sdf = strip_edit if strip_edit is not None else core._default_strip_data()
        for _, row in sdf.iterrows():
            try:
                w = core._convert_width(row["width"], strip_unit)
                wt = float(row["weight"])
            except (TypeError, ValueError):
                continue
            if w > 0 and wt > 0:
                data.append({"width": w, "weight": wt})

        if not data:
            st.error("Không có dữ liệu khổ băng hợp lệ.")
        else:
            out, table, best = core.process_optimization(
                steel_density, mother_specs, min_waste, thickness, int(max_strands), data
            )
            st.success(best)
            st.dataframe(table)
            st.text(out)
