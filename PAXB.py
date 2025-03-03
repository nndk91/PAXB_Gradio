import numpy as np
import gradio as gr
import pandas as pd

def optimize_slitting(steel_density, mother_coil_widths, coil_weight, min_waste, thickness, strip_data):
    # Process mother coil widths input
    if isinstance(mother_coil_widths, str):
        MOTHER_COIL_OPTIONS = [int(x.strip()) for x in mother_coil_widths.split(",")]
    else:
        MOTHER_COIL_OPTIONS = mother_coil_widths
    
    STEEL_DENSITY = float(steel_density)
    COIL_WEIGHT = float(coil_weight)
    MIN_WASTE = float(min_waste)
    THICKNESS = float(thickness)
    
    # Process strip data from dataframe or CSV
    data = []
    try:
        # If input is a DataFrame
        if isinstance(strip_data, pd.DataFrame):
            df = strip_data
        # If input is a file path
        elif isinstance(strip_data, str):
            if strip_data.endswith('.csv'):
                df = pd.read_csv(strip_data)
            else:
                # Default data
                data = [
                    {"width": 150, "weight": 50868},
                    {"width": 210, "weight": 127924},
                    {"width": 220, "weight": 69633},
                    {"width": 662, "weight": 184379},
                    {"width": 662, "weight": 184379},
                    {"width": 376, "weight": 117119}
                ]
                return process_optimization(data, STEEL_DENSITY, MOTHER_COIL_OPTIONS, COIL_WEIGHT, MIN_WASTE, THICKNESS)
        
        # Convert dataframe to list of dicts
        if 'df' in locals():
            for _, row in df.iterrows():
                width = int(row['width'])
                weight = float(row['weight'])
                data.append({"width": width, "weight": weight})
    except Exception as e:
        # If there's an error, use default data
        data = [
            {"width": 150, "weight": 50868},
            {"width": 210, "weight": 127924},
            {"width": 220, "weight": 69633},
            {"width": 662, "weight": 184379},
            {"width": 662, "weight": 184379},
            {"width": 376, "weight": 117119}
        ]
    
    return process_optimization(data, STEEL_DENSITY, MOTHER_COIL_OPTIONS, COIL_WEIGHT, MIN_WASTE, THICKNESS)

def process_optimization(data, STEEL_DENSITY, MOTHER_COIL_OPTIONS, COIL_WEIGHT, MIN_WASTE, THICKNESS):
    output_text = "===== STEEL COIL SLITTING OPTIMIZATION RESULTS =====\n\n"
    
    # Convert weights to lengths
    for item in data:
        # Calculate thickness in meters
        thickness = THICKNESS/1000

        # Calculate area in m²
        width_m = item["width"] / 1000
        area = item["weight"] / (STEEL_DENSITY * thickness)

        # Calculate length in meters
        length_m = area / width_m

        # Store length in meters
        item["length_m"] = length_m

        # Calculate length per coil in meters
        coil_area = COIL_WEIGHT / (STEEL_DENSITY * thickness)
        item["length_per_coil_m"] = coil_area / width_m

        output_text += f"Khổ: {item['width']}mm, Trọng Lượng: {item['weight']}kg, Chiều Dài: {item['length_m']:.2f}m\n"

    # Combine duplicate widths
    unique_data = {}
    for item in data:
        if item["width"] in unique_data:
            unique_data[item["width"]]["weight"] += item["weight"]
            unique_data[item["width"]]["length_m"] += item["length_m"]
        else:
            unique_data[item["width"]] = item.copy()

    data = list(unique_data.values())

    # Sort by width for easier combination planning
    data.sort(key=lambda x: x["width"])

    # Calculate weight of a strip from a mother coil
    def calculate_strip_weight(mother_coil_width, strip_width, mother_coil_weight):
        # The weight of a strip is proportional to its width relative to the mother coil
        return (strip_width / mother_coil_width) * mother_coil_weight

    # Function to find possible combinations for a mother coil
    def find_combinations(items, mother_coil_width):
        best_combinations = []
        remaining_lengths = {item["width"]: item["length_m"] for item in items}

        def backtrack(combination, current_width, start_idx):
            # Calculate waste
            waste = mother_coil_width - current_width

            # Valid combination if waste is acceptable
            if MIN_WASTE <= waste < mother_coil_width:
                # Calculate how many coils we can make with this combination
                max_coils = float('inf')
                for width, count in combination.items():
                    if count > 0:
                        item = next(item for item in items if item["width"] == width)
                        max_coils = min(max_coils, remaining_lengths[width] /
                                   (count * item["length_per_coil_m"]))

                max_coils = int(max_coils)
                if max_coils > 0:
                    best_combinations.append({
                        "combination": combination.copy(),
                        "waste": waste,
                        "coils": max_coils,
                        "waste_percent": (waste / mother_coil_width) * 100,
                        "mother_coil_width": mother_coil_width
                    })

            # Try adding more if possible
            for i in range(start_idx, len(items)):
                width = items[i]["width"]
                if current_width + width <= mother_coil_width - MIN_WASTE:
                    combination[width] = combination.get(width, 0) + 1
                    backtrack(combination, current_width + width, i)
                    combination[width] = combination.get(width, 0) - 1

        backtrack({}, 0, 0)

        # Sort by waste percentage (lower is better)
        best_combinations.sort(key=lambda x: x["waste_percent"])
        return best_combinations

    # Function to find the best combination from all mother coil options
    def find_best_combination(data):
        all_combinations = []

        # Find combinations for each mother coil width
        for mother_coil_width in MOTHER_COIL_OPTIONS:
            valid_items = [item for item in data if item["width"] <= mother_coil_width - MIN_WASTE]
            if valid_items:
                combinations = find_combinations(valid_items, mother_coil_width)
                all_combinations.extend(combinations)

        # Sort by waste percentage (lower is better)
        all_combinations.sort(key=lambda x: x["waste_percent"])

        return all_combinations[:5]  # Return top 5 best combinations

    # Execute the mixed slitting plan
    def execute_mixed_slitting_plan():
        remaining_lengths = {item["width"]: item["length_m"] for item in data}
        total_input_weight = 0
        total_waste_weight = 0
        coil_count = 0
        slitting_plan = []

        plan_text = "\n\n### KẾ HOẠCH XẢ BĂNG PHỐI HỢP NHIỀU LOẠI CUỘN MẸ ###\n"
        plan_text += "Tổng lượng cần:\n"
        for item in data:
            plan_text += f"Khổ: {item['width']}mm, yêu cầu chiều dài: {item['length_m']:.2f}m\n"

        while any(length > 0 for length in remaining_lengths.values()):
            # Get valid items (those with remaining length)
            valid_items = [item.copy() for item in data if remaining_lengths[item["width"]] > 0]

            if not valid_items:
                break

            # Update the remaining lengths for valid items
            for item in valid_items:
                item["length_m"] = remaining_lengths[item["width"]]

            # Find best combinations across all mother coil widths
            best_combinations = find_best_combination(valid_items)

            if not best_combinations:
                plan_text += "No valid combinations found.\n"
                break

            # Use the best combination (least waste)
            best = best_combinations[0]
            coil_count += best["coils"]
            mother_coil_width = best["mother_coil_width"]

            # Add to slitting plan
            slitting_plan.append({
                "mother_coil_width": mother_coil_width,
                "combination": best["combination"],
                "waste": best["waste"],
                "waste_percent": best["waste_percent"],
                "coils": best["coils"]
            })

            plan_text += f"\nPAXB #{len(slitting_plan)}:\n"
            plan_text += f"Cuộn mẹ: {mother_coil_width}mm\n"
            plan_text += f"Phối Băng: "
            combination_str = ""
            total_width_used = 0

            # Print strip information with calculated weights
            for width, count in best["combination"].items():
                if count > 0:
                    total_width_used += width * count
                    strip_weight = calculate_strip_weight(mother_coil_width, width, COIL_WEIGHT)
                    combination_str += f"{count}x{width}mm ({strip_weight:.2f}kg/cuộn) + "

            plan_text += combination_str[:-3] + "\n"  # Remove last " + "

            # Print waste information
            plan_text += f"Tổng khổ băng: {total_width_used}mm\n"
            plan_text += f"Băng biên: {best['waste']}mm ({best['waste_percent']:.2f}%)\n"
            plan_text += f"Tổng số cuộn cho PAXB: {best['coils']}\n"

            # Calculate input and waste weight
            thickness_m = THICKNESS/1000

            batch_input_weight = COIL_WEIGHT * best["coils"]
            batch_waste_weight = (best["waste"] / mother_coil_width) * batch_input_weight

            total_input_weight += batch_input_weight
            total_waste_weight += batch_waste_weight

            # Update remaining lengths and calculate used weight
            for width, count in best["combination"].items():
                if count > 0:
                    item = next(item for item in data if item["width"] == width)
                    length_used = count * item["length_per_coil_m"] * best["coils"]

                    # Calculate weight used for this width
                    strip_weight_per_coil = calculate_strip_weight(mother_coil_width, width, COIL_WEIGHT)
                    weight_used = strip_weight_per_coil * count * best["coils"]

                    remaining_lengths[width] -= length_used
                    remaining_lengths[width] = max(0, remaining_lengths[width])
                    plan_text += f"Khổ {width}mm: Đã dùng {weight_used:.2f}kg, Còn lại: {remaining_lengths[width]:.2f}m\n"

        # Summary
        plan_text += "\n### TỔNG KẾT PHƯƠNG ÁN PHỐI HỢP NHIỀU LOẠI CUỘN MẸ ###\n"
        plan_text += f"Trọng lượng đầu vào: {total_input_weight:.2f}kg\n"
        plan_text += f"Trọng lượng Phế: {total_waste_weight:.2f}kg\n"
        plan_text += f"Tỷ Lệ Phế: {(total_waste_weight/total_input_weight)*100:.2f}%\n"
        plan_text += f"Số cuộn cần: {coil_count}\n"

        # Print summary by mother coil type
        mother_coil_counts = {}
        for plan in slitting_plan:
            width = plan["mother_coil_width"]
            mother_coil_counts[width] = mother_coil_counts.get(width, 0) + plan["coils"]

        plan_text += "\nSố lượng cuộn mẹ theo từng loại:\n"
        for width, count in mother_coil_counts.items():
            plan_text += f"Cuộn mẹ {width}mm: {count} cuộn\n"

        return {
            "total_input_weight": total_input_weight,
            "total_waste_weight": total_waste_weight,
            "waste_percentage": (total_waste_weight/total_input_weight)*100 if total_input_weight > 0 else 0,
            "coil_count": coil_count,
            "slitting_plan": slitting_plan,
            "mother_coil_counts": mother_coil_counts,
            "plan_text": plan_text
        }

    # Compare individual mother coil options
    individual_results = {}
    individual_text = "\n### ĐÁNH GIÁ TỪNG LOẠI CUỘN MẸ RIÊNG BIỆT ###\n"
    
    for width in MOTHER_COIL_OPTIONS:
        individual_text += f"\n--- ĐÁNH GIÁ CUỘN MẸ {width}mm ---\n"
        # Get valid items for this mother coil width
        valid_items = [item.copy() for item in data if item["width"] <= width - MIN_WASTE]

        if not valid_items:
            individual_text += f"Không có khổ băng phù hợp cho cuộn mẹ {width}mm\n"
            continue

        remaining_lengths = {item["width"]: item["length_m"] for item in data}
        total_input_weight = 0
        total_waste_weight = 0
        coil_count = 0

        while any(length > 0 for length in remaining_lengths.values()):
            # Get valid items (those with remaining length)
            valid_items = [item.copy() for item in data if remaining_lengths[item["width"]] > 0 and item["width"] <= width - MIN_WASTE]

            if not valid_items:
                break

            # Update the remaining lengths for valid items
            for item in valid_items:
                item["length_m"] = remaining_lengths[item["width"]]

            # Find combinations for this mother coil width
            combinations = find_combinations(valid_items, width)

            if not combinations:
                individual_text += f"Không tìm thấy phối băng phù hợp cho cuộn mẹ {width}mm\n"
                break

            # Use the best combination (least waste)
            best = combinations[0]
            coil_count += best["coils"]

            # Calculate input and waste weight
            batch_input_weight = COIL_WEIGHT * best["coils"]
            batch_waste_weight = (best["waste"] / width) * batch_input_weight

            total_input_weight += batch_input_weight
            total_waste_weight += batch_waste_weight

            # Update remaining lengths
            for width_val, count in best["combination"].items():
                if count > 0:
                    item = next(item for item in data if item["width"] == width_val)
                    length_used = count * item["length_per_coil_m"] * best["coils"]
                    remaining_lengths[width_val] -= length_used
                    remaining_lengths[width_val] = max(0, remaining_lengths[width_val])

        # Store results
        individual_results[width] = {
            "total_input_weight": total_input_weight,
            "total_waste_weight": total_waste_weight,
            "waste_percentage": (total_waste_weight/total_input_weight)*100 if total_input_weight > 0 else 0,
            "coil_count": coil_count
        }

        individual_text += f"Cuộn mẹ {width}mm:\n"
        individual_text += f"Trọng lượng đầu vào: {individual_results[width]['total_input_weight']:.2f}kg\n"
        individual_text += f"Trọng lượng Phế: {individual_results[width]['total_waste_weight']:.2f}kg\n"
        individual_text += f"Tỷ Lệ Phế: {individual_results[width]['waste_percentage']:.2f}%\n"
        individual_text += f"Số cuộn cần: {individual_results[width]['coil_count']}\n"

    # Run the mixed slitting plan
    output_text += "\n### CHẠY PHƯƠNG ÁN PHỐI HỢP ###"
    mixed_result = execute_mixed_slitting_plan()
    output_text += mixed_result["plan_text"]
    output_text += individual_text

    # Compare all results
    output_text += "\n### SO SÁNH TẤT CẢ PHƯƠNG ÁN ###\n"
    output_text += "1. Phương án phối hợp nhiều loại cuộn mẹ:\n"
    output_text += f"   Trọng lượng đầu vào: {mixed_result['total_input_weight']:.2f}kg\n"
    output_text += f"   Trọng lượng Phế: {mixed_result['total_waste_weight']:.2f}kg\n"
    output_text += f"   Tỷ Lệ Phế: {mixed_result['waste_percentage']:.2f}%\n"
    output_text += f"   Số cuộn cần: {mixed_result['coil_count']}\n"
    output_text += "   Số lượng cuộn mẹ theo từng loại:\n"
    for width, count in mixed_result['mother_coil_counts'].items():
        output_text += f"   - Cuộn mẹ {width}mm: {count} cuộn\n"

    option_num = 2
    for width, result in individual_results.items():
        if result["coil_count"] > 0:
            output_text += f"\n{option_num}. Phương án sử dụng cuộn mẹ {width}mm:\n"
            output_text += f"   Trọng lượng đầu vào: {result['total_input_weight']:.2f}kg\n"
            output_text += f"   Trọng lượng Phế: {result['total_waste_weight']:.2f}kg\n"
            output_text += f"   Tỷ Lệ Phế: {result['waste_percentage']:.2f}%\n"
            output_text += f"   Số cuộn cần: {result['coil_count']}\n"
            option_num += 1

    # Determine the better option
    all_options = {**individual_results, "mixed": mixed_result}
    better_option = min(all_options, key=lambda x: all_options[x]["waste_percentage"] if all_options[x]["coil_count"] > 0 else float('inf'))

    if better_option == "mixed":
        output_text += f"\nPhương án phối hợp nhiều loại cuộn mẹ có tỷ lệ phế thấp nhất: {mixed_result['waste_percentage']:.2f}%"
    else:
        output_text += f"\nPhương án sử dụng cuộn mẹ {better_option}mm có tỷ lệ phế thấp nhất: {individual_results[better_option]['waste_percentage']:.2f}%"
    
    # Create a DataFrame for the comparison table
    comparison_data = {
        'Option': ['Mixed Plan'],
        'Input Weight (kg)': [f"{mixed_result['total_input_weight']:.2f}"],
        'Waste Weight (kg)': [f"{mixed_result['total_waste_weight']:.2f}"],
        'Waste Percentage (%)': [f"{mixed_result['waste_percentage']:.2f}"],
        'Coil Count': [mixed_result['coil_count']]
    }
    
    for width, result in individual_results.items():
        if result["coil_count"] > 0:
            comparison_data['Option'].append(f"Mother Coil {width}mm")
            comparison_data['Input Weight (kg)'].append(f"{result['total_input_weight']:.2f}")
            comparison_data['Waste Weight (kg)'].append(f"{result['total_waste_weight']:.2f}")
            comparison_data['Waste Percentage (%)'].append(f"{result['waste_percentage']:.2f}")
            comparison_data['Coil Count'].append(result['coil_count'])
    
    comparison_df = pd.DataFrame(comparison_data)
    
    # Highlight the best option
    if better_option == "mixed":
        best_option_text = f"Best Option: Mixed Plan (Waste: {mixed_result['waste_percentage']:.2f}%)"
    else:
        best_option_text = f"Best Option: Mother Coil {better_option}mm (Waste: {individual_results[better_option]['waste_percentage']:.2f}%)"
    
    return output_text, comparison_df, best_option_text

# Create example data for strip data upload
def create_example_csv():
    df = pd.DataFrame({
        'width': [150, 210, 220, 662, 662, 376],
        'weight': [50868, 127924, 69633, 184379, 184379, 117119]
    })
    df.to_csv('example_strip_data.csv', index=False)
    return "example_strip_data.csv"

# Function to create the strip data input interface
def create_strip_data_input():
    example_df = pd.DataFrame({
        'width': [150, 210, 220, 662, 662, 376],
        'weight': [50868, 127924, 69633, 184379, 184379, 117119]
    })
    return example_df

# Create the Gradio interface
with gr.Blocks(title="Steel Coil Slitting Optimization Tool") as demo:
    gr.Markdown("# Steel Coil Slitting Optimization Tool")
    gr.Markdown("This tool helps optimize the slitting process for steel coils, minimizing waste.")
    
    with gr.Tab("Parameters"):
        with gr.Row():
            with gr.Column():
                steel_density = gr.Number(value=7.85, label="Steel Density (kg/m³)")
                mother_coil_widths = gr.Textbox(value="1219,1250,1350", label="Mother Coil Width Options (mm, comma-separated)")
                coil_weight = gr.Number(value=10000, label="Mother Coil Weight (kg)")
            with gr.Column():
                min_waste = gr.Number(value=5, label="Minimum Waste Width (mm)")
                thickness = gr.Number(value=2, label="Steel Thickness (mm)")
        
        gr.Markdown("### Strip Requirements")
        gr.Markdown("Enter the width (mm) and weight (kg) for each required strip")
        
        strip_data = gr.Dataframe(
            headers=["width", "weight"],
            datatype=["number", "number"],
            value=create_strip_data_input,
            label="Strip Requirements"
        )
        
        example_btn = gr.Button("Load Example Data")
        run_btn = gr.Button("Run Optimization", variant="primary")
    
    with gr.Tab("Results"):
        with gr.Row():
            with gr.Column():
                output_text = gr.Textbox(label="Detailed Results", lines=20)
            with gr.Column():
                best_option = gr.Textbox(label="Best Option")
                comparison_table = gr.Dataframe(label="Comparison of Options")
    
    # Define event handlers
    example_btn.click(fn=create_strip_data_input, outputs=strip_data)
    
    run_btn.click(
        fn=optimize_slitting,
        inputs=[
            steel_density,
            mother_coil_widths,
            coil_weight,
            min_waste,
            thickness,
            strip_data
        ],
        outputs=[output_text, comparison_table, best_option]
    )

if __name__ == "__main__":
    # Create an example CSV file that users can download
    create_example_csv()
    demo.launch(share=True)