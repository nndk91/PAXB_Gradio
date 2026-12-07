import datetime
import os

import gradio as gr
import pandas as pd
import pulp

APP_VERSION = "1.4"
LOG_FILE = "/tmp/access_log.txt" if os.environ.get("VERCEL") else "access_log.txt"


def _density_kg_m3(density):
    d = float(density)
    return d * 1000.0 if d < 100.0 else d


def _convert_width(value, unit):
    w = float(value)
    if unit == "inch":
        return round(w * 25.4, 2)
    return round(w, 2)


def _enumerate_patterns(widths, mother_width, edge, caps, max_strands):
    limit = mother_width - edge
    n = len(widths)
    patterns = []

    def rec(i, counts, used, strands):
        if i == n:
            if any(c > 0 for c in counts):
                patterns.append(tuple(counts))
            return
        w = widths[i]
        for c in range(min(caps[i], max_strands - strands) + 1):
            nu = used + c * w
            if nu > limit + 1e-6:
                break
            rec(i + 1, counts + [c], nu, strands + c)

    rec(0, [], 0.0, 0)
    return patterns


def _fill_pass(band, edge, rem, Wj, cw, widths, max_strands):
    n = len(widths)
    usable = band - edge
    counts = [0] * n
    used = 0.0
    strands = 0
    for i in sorted(range(n), key=lambda i: -widths[i]):
        w = widths[i]
        if w <= 0:
            continue
        sw = (w / Wj) * cw
        cap_strands = max_strands - strands
        if cap_strands <= 0:
            break
        max_by_cap = int((usable - used + 1e-9) // w)
        max_by_rem = int(rem[i] / sw) + (1 if rem[i] > 1e-6 else 0)
        c = min(cap_strands, max_by_cap, max_by_rem)
        if c <= 0:
            continue
        counts[i] += c
        used += c * w
        strands += c
    return counts, used, strands


def _simulate_coil(Wj, cw, widths, remaining, min_waste, max_strands):
    n = len(widths)
    one_side = min_waste / 2.0
    scrap_threshold = 10.0
    rem = [float(x) for x in remaining]
    passes = []
    band = Wj

    def make_pass(counts, used, strands, edge, final, stored):
        return {
            "counts": counts,
            "used": round(used, 2),
            "strands": strands,
            "band": round(band, 2),
            "edge": edge,
            "final": final,
            "stored": stored,
            "leftover": max(0.0, round(band - used - edge, 2)),
        }

    while True:
        is_first = len(passes) == 0
        edge = one_side if is_first else 0.0
        counts, used, strands = _fill_pass(band, edge, rem, Wj, cw, widths, max_strands)

        if strands > 0:
            rem_after = [max(0.0, rem[i] - counts[i] * ((widths[i] / Wj) * cw)) for i in range(n)]
            leftover = band - used - edge
            active = [widths[i] for i in range(n) if rem_after[i] > 1e-6]
            can_continue = bool(active) and leftover + 1e-9 >= min(active)
            if can_continue:
                passes.append(make_pass(counts, used, strands, edge, False, False))
                rem = rem_after
                band = leftover
                continue

            if not is_first:
                f_counts, f_used, f_strands = _fill_pass(band, one_side, rem, Wj, cw, widths, max_strands)
                if f_strands > 0:
                    counts, used, strands = f_counts, f_used, f_strands
            final_leftover = band - used - one_side
            stored = final_leftover + 1e-9 >= scrap_threshold
            passes.append(make_pass(counts, used, strands, one_side, True, stored))
            for i, c in enumerate(counts):
                rem[i] = max(0.0, rem[i] - c * ((widths[i] / Wj) * cw))
            break

        if not is_first:
            counts, used, strands = _fill_pass(band, one_side, rem, Wj, cw, widths, max_strands)
            if strands > 0:
                final_leftover = band - used - one_side
                stored = final_leftover + 1e-9 >= scrap_threshold
                passes.append(make_pass(counts, used, strands, one_side, True, stored))
                for i, c in enumerate(counts):
                    rem[i] = max(0.0, rem[i] - c * ((widths[i] / Wj) * cw))
        break

    return passes, rem


def _greedy_pass_plan(mother_specs, widths, weights, min_waste, max_strands):
    remaining = [float(x) for x in weights]
    plan = []
    used = [0] * len(mother_specs)
    guard = 0

    while max(remaining) > 1e-6 and guard < 100000:
        guard += 1
        best = None
        best_idx = -1

        for idx, (Wj, cw, sll) in enumerate(mother_specs):
            if sll <= 0 or used[idx] >= sll:
                continue
            passes, rem = _simulate_coil(Wj, cw, widths, remaining, min_waste, max_strands)
            used_total = sum(p["used"] for p in passes)
            if used_total > 1e-9 and (best is None or used_total / Wj > best["ratio"]):
                best = {"Wj": Wj, "cw": cw, "passes": passes, "rem": rem, "ratio": used_total / Wj}
                best_idx = idx

        if best is None:
            for idx, (Wj, cw, sll) in enumerate(mother_specs):
                if sll != 0:
                    continue
                passes, rem = _simulate_coil(Wj, cw, widths, remaining, min_waste, max_strands)
                used_total = sum(p["used"] for p in passes)
                if used_total > 1e-9 and (best is None or used_total / Wj > best["ratio"]):
                    best = {"Wj": Wj, "cw": cw, "passes": passes, "rem": rem, "ratio": used_total / Wj}
                    best_idx = idx

        if best is None:
            break

        plan.append({
            "mother_width": best["Wj"],
            "coil_weight": best["cw"],
            "coils": 1,
            "passes": best["passes"],
        })
        remaining = best["rem"]
        used[best_idx] += 1

    return plan


def _run_case(mother_specs, widths, weights, min_waste, max_strands):
    n = len(widths)
    one_side = min_waste / 2.0
    for w in widths:
        if not any(W - one_side >= w - 1e-6 for W, _, _ in mother_specs):
            raise ValueError(
                f"Khổ {w:g} mm không nằm vừa cuộn mẹ nào (đã trừ băng biên {one_side:g} mm)."
            )

    need_multi_pass = any(
        int((Wj - one_side + 1e-6) // min(widths)) > max_strands
        for Wj, _, _ in mother_specs
    )
    if need_multi_pass:
        return _greedy_pass_plan(mother_specs, widths, weights, min_waste, max_strands)

    enumerable = True
    for Wj, _, _ in mother_specs:
        caps = [int((Wj - one_side + 1e-6) // w) for w in widths]
        total = 1
        for c in caps:
            total *= min(c, max_strands) + 1
        if total > 500_000:
            enumerable = False
            break

    if not enumerable:
        return _greedy_pass_plan(mother_specs, widths, weights, min_waste, max_strands)

    prob = pulp.LpProblem("paxb", pulp.LpMinimize)
    records = []

    for j, (Wj, cw, sll) in enumerate(mother_specs):
        limit = Wj - one_side
        caps = [int((limit + 1e-6) // w) for w in widths]
        for cnt in _enumerate_patterns(widths, Wj, one_side, caps, max_strands):
            x = pulp.LpVariable(f"x_{j}_{len(records)}", lowBound=0, cat="Integer")
            records.append((j, Wj, cw, cnt, x))

    if not records:
        raise ValueError("Không có cách xả băng hợp lệ.")

    prob += pulp.lpSum([cw * x for _, _, cw, _, x in records])

    priority_bonus = 1_000_000_000.0
    priority_terms = []
    for j, (Wj, cw, sll) in enumerate(mother_specs):
        if sll and int(sll) > 0:
            priority_terms.extend([-priority_bonus * x for jj, _, _, _, x in records if jj == j])
    if priority_terms:
        prob += pulp.lpSum(priority_terms)

    for j, (Wj, cw, sll) in enumerate(mother_specs):
        if sll and int(sll) > 0:
            prob += pulp.lpSum([x for jj, _, _, _, x in records if jj == j]) <= int(sll)

    for i, w in enumerate(widths):
        expr = []
        max_strip = max((w / Wj) * cw for Wj, cw, _ in mother_specs)
        for _, Wj, cw, cnt, x in records:
            c = cnt[i]
            if c > 0:
                strip_weight = (w / Wj) * cw
                expr.append(x * c * strip_weight)
        prob += pulp.lpSum(expr) >= weights[i]
        prob += pulp.lpSum(expr) <= weights[i] + max_strip

    try:
        prob.solve(pulp.PULP_CBC_CMD(msg=0, timeLimit=60))
    except Exception as exc:
        raise ValueError(f"Không khởi chạy được solver tối ưu: {exc}")

    if pulp.LpStatus[prob.status] == "Infeasible":
        raise ValueError("Thiếu cuộn mẹ để sử dụng — không đủ số lượng cuộn mẹ cho phép.")

    if pulp.LpStatus[prob.status] != "Optimal":
        raise ValueError(f"Không giải được phương án (trạng thái: {pulp.LpStatus[prob.status]}).")

    plan = []
    for _, Wj, cw, cnt, x in records:
        v = int(round(x.value() or 0))
        if v > 0:
            used = sum(cnt[i] * widths[i] for i in range(n))
            leftover = round(Wj - used - one_side, 2)
            stored = leftover + 1e-9 >= 10.0
            plan.append({
                "mother_width": Wj,
                "coil_weight": cw,
                "coils": v,
                "passes": [{
                    "counts": list(cnt),
                    "used": round(used, 2),
                    "strands": sum(cnt),
                    "band": round(Wj, 2),
                    "edge": one_side,
                    "final": True,
                    "stored": stored,
                    "leftover": max(0.0, leftover),
                }],
            })
    return plan


def _compute_stats(widths, weights, plan):
    n = len(widths)
    total_input = 0.0
    produced = [0.0] * n
    total_waste = 0.0
    total_stored = 0.0
    total_passes = 0

    for e in plan:
        Wj = e["mother_width"]
        cw = e["coil_weight"]
        v = e["coils"]
        total_input += v * cw
        total_passes += v * len(e["passes"])
        used_total = 0.0
        stored_width = 0.0
        for p in e["passes"]:
            for i, c in enumerate(p["counts"]):
                produced[i] += v * c * (widths[i] / Wj) * cw
            used_total += p["used"]
            if p.get("stored"):
                stored_width += p["leftover"]
        waste_width = Wj - used_total - stored_width
        total_waste += v * cw * (waste_width / Wj)
        total_stored += v * cw * (stored_width / Wj)

    produced_total = sum(produced)
    required = sum(weights)
    coils = sum(e["coils"] for e in plan)
    waste_pct = (total_waste / total_input * 100.0) if total_input else 0.0
    return {
        "total_input": total_input,
        "total_waste": total_waste,
        "waste_pct": waste_pct,
        "coils": coils,
        "produced": produced,
        "produced_total": produced_total,
        "required": required,
        "surplus": produced_total - required,
        "stored": total_stored,
        "passes": total_passes,
    }


def _format_case(title, widths, weights, plan, stats, density_kg_m3, thickness_m, min_waste):
    lines = [f"\n===== {title} ====="]
    lines.append(f"Tổng trọng lượng yêu cầu: {stats['required']:,.0f} kg")
    for w, wt in zip(widths, weights):
        length_m = wt / (density_kg_m3 * thickness_m * (w / 1000.0))
        lines.append(f"Khổ {w:g} mm — yêu cầu {wt:,.0f} kg — chiều dài {length_m:,.1f} m")
    lines.append("")
    if not plan:
        lines.append("Không có phương án phù hợp.")
        return "\n".join(lines)

    groups = {}
    order = []
    for e in plan:
        key = (e["mother_width"], tuple(tuple(p["counts"]) for p in e["passes"]))
        if key not in groups:
            groups[key] = {
                "mother_width": e["mother_width"],
                "coil_weight": e["coil_weight"],
                "coils": 0,
                "passes": e["passes"],
            }
            order.append(key)
        groups[key]["coils"] += e["coils"]

    for idx, key in enumerate(order, 1):
        g = groups[key]
        Wj = g["mother_width"]
        cw = g["coil_weight"]
        npass = len(g["passes"])
        lines.append(f"PAXB #{idx} — Cuộn mẹ {Wj:g} mm — {g['coils']} cuộn (mỗi cuộn {npass} lần xả):")
        for k, p in enumerate(g["passes"], 1):
            parts = []
            for i, c in enumerate(p["counts"]):
                if c > 0:
                    w = widths[i]
                    sw = (w / Wj) * cw
                    parts.append(f"{c} x {w:g} mm ({sw:,.0f} kg/cuộn)")
            band = p.get("band", Wj)
            leftover = p.get("leftover", 0.0)
            one_side = min_waste / 2.0
            leftover_kg = leftover / Wj * cw if Wj > 0 else 0.0
            lines.append(f"    Lần {k} (băng vào {band:g} mm): " + " + ".join(parts))
            if p.get("final"):
                if p.get("stored"):
                    lines.append(f"        dùng {p['used']:g} mm — biên {one_side:g} mm (1 bên) — băng lưu lưu kho {leftover:g} mm ({leftover_kg:,.0f} kg)")
                else:
                    lines.append(f"        dùng {p['used']:g} mm — biên {one_side:g} mm (1 bên) — băng lưu {leftover:g} mm ({leftover_kg:,.0f} kg) (phế)")
            elif k == 1:
                lines.append(f"        dùng {p['used']:g} mm — biên {one_side:g} mm (1 bên) — băng lưu {leftover:g} mm ({leftover_kg:,.0f} kg)")
            else:
                lines.append(f"        dùng {p['used']:g} mm — băng lưu {leftover:g} mm ({leftover_kg:,.0f} kg)")
        lines.append("")

    lines.append("Cân đối theo khổ:")
    for i, w in enumerate(widths):
        lines.append(
            f"    {w:g} mm — yêu cầu {weights[i]:,.0f} kg — sản xuất {stats['produced'][i]:,.0f} kg"
        )
    lines.append("")
    lines.append("TỔNG KẾT:")
    lines.append(f"Đầu vào: {stats['total_input']:,.0f} kg")
    lines.append(f"Sản xuất: {stats['produced_total']:,.0f} kg")
    lines.append(f"Băng biên: {stats['total_waste']:,.0f} kg ({stats['waste_pct']:.2f}%)")
    lines.append(f"Băng lưu giữ lại: {stats['stored']:,.0f} kg")
    lines.append(f"Tổng cuộn mẹ: {stats['coils']}")
    lines.append(f"Tổng số lần xả: {stats['passes']}")
    lines.append(f"Dư so với yêu cầu: {stats['surplus']:,.0f} kg")
    return "\n".join(lines)


def _default_strip_data():
    return pd.DataFrame({
        "width": [150, 210, 220, 662, 662, 376],
        "weight": [50000, 120000, 70000, 185000, 150000, 120000],
    })


def _default_mother_coil_data():
    return pd.DataFrame({
        "width": [1219, 1250],
        "weight": [10000, 12000],
        "sll": [0, 0],
    })


def log_user_data(ip, user_agent, strip_data, mother_coil_data, thickness):
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = (
        f"[{timestamp}] IP: {ip} | User-Agent: {user_agent} | Thickness: {thickness} | "
        f"Mother Coil Data: {str(mother_coil_data)} | Strip Data: {str(strip_data)}\n"
    )
    with open(LOG_FILE, "a") as f:
        f.write(entry)


def process_optimization(steel_density, mother_specs, min_waste, thickness, max_strands, data):
    unique = {}
    for d in data:
        key = round(float(d["width"]), 2)
        unique[key] = unique.get(key, 0.0) + float(d["weight"])

    widths = list(unique.keys())
    weights = list(unique.values())
    order = sorted(range(len(widths)), key=lambda i: (-weights[i], -widths[i]))
    widths = [widths[i] for i in order]
    weights = [weights[i] for i in order]

    density_kg_m3 = _density_kg_m3(steel_density)
    thickness_m = thickness / 1000.0

    cases = [("Phương án phối hợp nhiều loại cuộn mẹ", mother_specs)]
    for W, cw, sll in mother_specs:
        cases.append((f"Phương án chỉ dùng cuộn mẹ {W:g} mm", [(W, cw, sll)]))

    outputs = []
    table_rows = []
    for label, specs in cases:
        try:
            plan = _run_case(specs, widths, weights, min_waste, max_strands)
            stats = _compute_stats(widths, weights, plan)
            shortfall = [
                (widths[i], weights[i] - stats["produced"][i])
                for i in range(len(widths))
                if stats["produced"][i] < weights[i] - 1e-6
            ]
            if shortfall:
                msg = "Thiếu cuộn mẹ để sử dụng — còn thiếu: " + "; ".join(
                    f"{w:g} mm còn {s:,.0f} kg" for w, s in shortfall
                )
                outputs.append((label, specs, None, None, msg))
            else:
                outputs.append((label, specs, plan, stats, None))
                table_rows.append((label, stats))
        except ValueError as exc:
            outputs.append((label, specs, None, None, str(exc)))

    text_parts = []
    for label, specs, plan, stats, err in outputs:
        if err:
            text_parts.append(f"\n===== {label} =====\nLỗi: {err}")
        else:
            text_parts.append(_format_case(label, widths, weights, plan, stats, density_kg_m3, thickness_m, min_waste))
    output_text = "\n".join(text_parts)

    comparison_data = {
        "Option": [],
        "Total Output Weight (kg)": [],
        "Input Weight (kg)": [],
        "Waste Weight (kg)": [],
        "Waste Percentage (%)": [],
        "Coil Count": [],
    }
    best_label = None
    best_waste = None
    for label, stats in table_rows:
        comparison_data["Option"].append(label)
        comparison_data["Total Output Weight (kg)"].append(f"{stats['required']:,.0f}")
        comparison_data["Input Weight (kg)"].append(f"{stats['total_input']:,.0f}")
        comparison_data["Waste Weight (kg)"].append(f"{stats['total_waste']:,.0f}")
        comparison_data["Waste Percentage (%)"].append(f"{stats['waste_pct']:.2f}")
        comparison_data["Coil Count"].append(stats["coils"])
        if best_waste is None or stats["waste_pct"] < best_waste:
            best_waste = stats["waste_pct"]
            best_label = label

    comparison_df = pd.DataFrame(comparison_data)
    if best_label:
        best_option_text = f"Best Option: {best_label} (Waste: {best_waste:.2f}%)"
    else:
        best_option_text = "Không có phương án hợp lệ."

    return output_text, comparison_df, best_option_text


TEMPLATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PAXB_mau.xlsx")


def _create_template_xlsx():
    try:
        with pd.ExcelWriter(TEMPLATE_PATH, engine="openpyxl") as writer:
            _default_strip_data().to_excel(writer, sheet_name="Khổ băng", index=False)
            _default_mother_coil_data().to_excel(writer, sheet_name="Cuộn mẹ", index=False)
    except Exception:
        pass
    return TEMPLATE_PATH


TEMPLATE_PATH = _create_template_xlsx()


def load_xlsx(file):
    if not file:
        return gr.update(), gr.update()
    try:
        xl = pd.ExcelFile(file)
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
        return (
            gr.update(value=strip_df) if strip_df is not None else gr.update(),
            gr.update(value=mother_df) if mother_df is not None else gr.update(),
        )
    except Exception:
        return gr.update(), gr.update()


with gr.Blocks(title="Chương Trình Tính Phương Án Xả Băng") as demo:
    gr.Markdown("# Công cụ tính Phương Án Xả Băng")
    gr.Markdown("Chương trình tính Phương Án Xả Băng do Nguyễn Ngọc Đăng Khoa - P.GĐ Gia Công Thép SMC lập trình")
    gr.Markdown(f"Phiên bản v{APP_VERSION}")

    with gr.Tab("Tham Số và Kết Quả"):
        with gr.Row():
            with gr.Column():
                steel_density = gr.Number(value=7.85, label="Tỷ trọng thép (g/cm³)")
                min_waste = gr.Number(value=5, label="Băng biên ít nhất (mm)")
                thickness = gr.Number(value=2, label="Độ dày thép (mm)")
                max_strands = gr.Number(value=30, label="Số băng tối đa / lần xả")
                strip_unit = gr.Radio(["mm", "inch"], value="mm", label="Đơn vị khổ băng")

                gr.Markdown("### Khổ và trọng lượng cuộn mẹ (mm, kg, sll)")
                mother_coil_data = gr.Dataframe(
                    headers=["width", "weight", "sll"],
                    datatype=["number", "number", "number"],
                    value=_default_mother_coil_data,
                )

            with gr.Column():
                gr.Markdown("### Khổ băng yêu cầu")
                gr.Markdown("Nhập khổ băng (mm) và trọng lượng (kg).")
                strip_data = gr.Dataframe(
                    headers=["width", "weight"],
                    datatype=["number", "number"],
                    value=_default_strip_data,
                )

        with gr.Row():
            upload_file = gr.File(label="Upload file .xlsx (khổ băng + cuộn mẹ)", file_types=[".xlsx"])
            download_btn = gr.DownloadButton(label="Tải file .xlsx mẫu", value=TEMPLATE_PATH)

        run_btn = gr.Button("Chạy Phương Án", variant="primary")

        gr.Markdown("### Kết Quả")
        best_option = gr.Textbox(label="PA Tối Ưu")
        comparison_table = gr.Dataframe(label="So Sánh Phương Án")
        output_text = gr.Textbox(label="Chi Tiết PAXB", lines=30)

    def run_optimization(
        steel_density,
        min_waste,
        thickness,
        max_strands,
        strip_unit,
        mother_coil_data,
        strip_data,
        request: gr.Request,
    ):
        log_user_data(
            request.client.host,
            request.headers.get("user-agent", "Unknown"),
            strip_data,
            mother_coil_data,
            thickness,
        )

        max_strands = int(max_strands) if max_strands and int(max_strands) > 0 else 30

        if isinstance(mother_coil_data, pd.DataFrame) and not mother_coil_data.empty:
            mother_specs = []
            has_sll = "sll" in mother_coil_data.columns
            for _, row in mother_coil_data.iterrows():
                try:
                    W = float(row["width"])
                    cw = float(row["weight"])
                    sll = int(float(row["sll"])) if has_sll and pd.notna(row["sll"]) else 0
                except (TypeError, ValueError):
                    continue
                if W > 0 and cw > 0:
                    mother_specs.append((W, cw, max(0, sll)))
        else:
            mother_specs = [(1219.0, 10000.0, 0)]

        if not mother_specs:
            return "Không có dữ liệu cuộn mẹ hợp lệ.", pd.DataFrame(), "Lỗi"

        if isinstance(strip_data, pd.DataFrame) and not strip_data.empty:
            data = []
            for _, row in strip_data.iterrows():
                try:
                    w = _convert_width(row["width"], strip_unit)
                    wt = float(row["weight"])
                except (TypeError, ValueError):
                    continue
                if w > 0 and wt > 0:
                    data.append({"width": w, "weight": wt})
        else:
            data = [
                {"width": 150, "weight": 50000},
                {"width": 210, "weight": 120000},
                {"width": 220, "weight": 70000},
                {"width": 662, "weight": 185000},
                {"width": 662, "weight": 150000},
                {"width": 376, "weight": 120000},
            ]

        if not data:
            return "Không có dữ liệu khổ băng hợp lệ.", pd.DataFrame(), "Lỗi"

        return process_optimization(
            steel_density,
            mother_specs,
            min_waste,
            thickness,
            max_strands,
            data,
        )

    run_btn.click(
        fn=run_optimization,
        inputs=[
            steel_density,
            min_waste,
            thickness,
            max_strands,
            strip_unit,
            mother_coil_data,
            strip_data,
        ],
        outputs=[output_text, comparison_table, best_option],
    )

    upload_file.change(
        fn=load_xlsx,
        inputs=[upload_file],
        outputs=[strip_data, mother_coil_data],
    )

if __name__ == "__main__":
    demo.launch()
