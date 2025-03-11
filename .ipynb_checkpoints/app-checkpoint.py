import numpy as np
import gradio as gr
import pandas as pd
def find_combinations_with_division(items, mother_coil_width, min_waste, coil_weight, division_options=[0.5]):
    """Find possible combinations for a mother coil width with division options"""
    best_combinations = []
    remaining_weights = {item["width"]: item["weight"] for item in items}
    
    # Original full-sized mother coil
    full_coil_combinations = find_combinations(items, mother_coil_width, min_waste)
    for combo in full_coil_combinations:
        combo["division"] = 1.0  # Mark as full-sized coil
        combo["divided_weight"] = coil_weight
        best_combinations.append(combo)
    
    # Try with divided coils
    for division in division_options:
        divided_width = mother_coil_width  # Width stays the same
        divided_weight = coil_weight * division
        
        divided_combinations = find_combinations(items, divided_width, min_waste)
        for combo in divided_combinations:
            combo["division"] = division
            combo["divided_weight"] = divided_weight
            
            # Recalculate how many coils we can make with this combination
            max_coils = float('inf')
            for width, count in combo["combination"].items():
                if count > 0:
                    item = next(item for item in items if item["width"] == width)
                    # We need to use the divided weight for strip weight calculation
                    strip_weight = (width / divided_width) * divided_weight
                    coils_possible = remaining_weights[width] / (count * strip_weight)
                    max_coils = min(max_coils, coils_possible) + 1  # Can use extra 1 coil
            
            max_coils = int(max_coils)
            if max_coils > 0:
                combo["coils"] = max_coils
                best_combinations.append(combo)
    
    # Sort by waste percentage (lower is better)
    best_combinations.sort(key=lambda x: (x["waste_percent"], -x["coils"]))
    return best_combinations

def optimize_single_mothercoil_with_division(data, mother_coil_width, coil_weight, min_waste, steel_density, thickness, total_output_weight, division_options=[0.5]):
    """Optimize slitting for a single mother coil width with division options"""
    # Get valid items for this mother coil width
    valid_items = [item.copy() for item in data if item["width"] <= mother_coil_width - min_waste]
    
    if not valid_items:
        return {
            "total_input_weight": 0,
            "total_waste_weight": 0,
            "waste_percentage": 0,
            "coil_count": 0,
            "slitting_plan": [],
            "plan_text": f"Không có khổ băng phù hợp cho cuộn mẹ {mother_coil_width}mm\n",
            "total_output_weight": total_output_weight
        }

    remaining_weights = {item["width"]: item["weight"] for item in data}
    total_input_weight = 0
    total_waste_weight = 0
    coil_count = 0
    slitting_plan = []
    plan_text = f"\n--- ĐÁNH GIÁ CUỘN MẸ {mother_coil_width}mm (CÓ THỂ CHIA NHỎ) ---\n"
    plan_text += "Tổng lượng cần:\n"
    for item in data:
        plan_text += f"Khổ: {item['width']}mm, yêu cầu trọng lượng: {item['weight']:.2f}kg\n"

    while any(weight > 0 for weight in remaining_weights.values()):
        # Get valid items (those with remaining weight)
        valid_items = [item.copy() for item in data if remaining_weights[item["width"]] > 0 and item["width"] <= mother_coil_width - min_waste]

        if not valid_items:
            break

        # Update the remaining weights for valid items
        for item in valid_items:
            item["weight"] = remaining_weights[item["width"]]

        # Find combinations with division options
        combinations = find_combinations_with_division(valid_items, mother_coil_width, min_waste, coil_weight, division_options)

        if not combinations:
            plan_text += f"Không tìm thấy phối băng phù hợp cho cuộn mẹ {mother_coil_width}mm\n"
            break

        # Use the best combination (least waste)
        best = combinations[0]
        coil_count += best["coils"]
        
        # The actual coil weight to use
        actual_coil_weight = best["divided_weight"]
        
        # Division factor description
        division_desc = ""
        if best["division"] < 1.0:
            division_desc = f" ({best['division'] * 100:.0f}% của cuộn mẹ)"

        # Add to slitting plan
        slitting_plan.append({
            "combination": best["combination"],
            "waste": best["waste"],
            "waste_percent": best["waste_percent"],
            "coils": best["coils"],
            "division": best["division"],
            "divided_weight": best["divided_weight"]
        })

        # Format output similar to mixed coil format
        plan_text += f"\nPAXB #{len(slitting_plan)}:\n"
        plan_text += f"Khổ cuộn mẹ  |   số cuộn   | số kg{division_desc}\n"
        plan_text += f"{mother_coil_width:4d}        |  {best['coils']:3d}      |   {best['coils'] * actual_coil_weight:5.0f}\n\n"

        plan_text += "| Thông tin      |" + " | ".join([f" Quy cách {i+1:2d} " for i in range(len(best['combination']))]) + " | Băng Biên |\n"
        plan_text += "|" + "-"*15 + "|" + "-"*14 * len(best['combination']) + "----------|\n"

        plan_text += "| Băng (mm)      |" + " | ".join([f" {width:11d} " for width in best['combination'].keys()]) + f" | {best['waste']:9d} |\n"
        plan_text += "| Số Băng            |" + " | ".join([f" {count:11d} " for count in best['combination'].values()]) + " |     1     |\n"

        # We need to use the actual coil weight (which might be divided)
        strip_weights = [calculate_strip_weight(mother_coil_width, width, actual_coil_weight) for width in best['combination'].keys()]
        plan_text += "| KL băng (kg)   |" + " | ".join([f" {weight:11,.0f} " for weight in strip_weights]) + f" | {calculate_strip_weight(mother_coil_width, best['waste'], actual_coil_weight):9,.0f} |\n"

        total_weights = [weight * count * best['coils'] for weight, count in zip(strip_weights, best['combination'].values())]
        plan_text += "| KL tổng (kg)   |" + " | ".join([f" {weight:11,.0f} " for weight in total_weights]) + f" | {calculate_strip_weight(mother_coil_width, best['waste'], actual_coil_weight) * best['coils']:9,.0f} |\n\n"

        # Calculate input and waste weight
        batch_input_weight = actual_coil_weight * best["coils"]
        batch_waste_weight = (best["waste"] / mother_coil_width) * batch_input_weight

        total_input_weight += batch_input_weight
        total_waste_weight += batch_waste_weight

        # Update remaining weights needed
        for strip_width, count in best["combination"].items():
            # Use the actual weight for calculating the strip weight
            strip_weight = calculate_strip_weight(mother_coil_width, strip_width, actual_coil_weight)
            weight_used = strip_weight * count * best["coils"]
            remaining_weights[strip_width] -= weight_used
            remaining_weights[strip_width] = max(0, remaining_weights[strip_width])
        
        # Update remaining weights and display
        plan_text += "### Tổng lượng còn lại của từng khổ thép:\n"
        plan_text += "| Khổ (mm) | Lượng còn lại (kg) |\n"
        plan_text += "|----------|--------------------|"
        for width, weight in remaining_weights.items():
            plan_text += f"\n| {width:8d} | {weight:18,.2f} |"
        plan_text += "\n\n"
    
    # Add summary
    plan_text += f"\n### TỔNG KẾT CHO CUỘN MẸ {mother_coil_width}mm (CÓ THỂ CHIA NHỎ) ###\n"
    plan_text += f"Trọng lượng đầu vào: {total_input_weight:.2f}kg\n"
    plan_text += f"Trọng lượng Phế: {total_waste_weight:.2f}kg\n"
    waste_percentage = (total_waste_weight/total_input_weight)*100 if total_input_weight > 0 else 0
    plan_text += f"Tỷ Lệ Phế: {waste_percentage:.2f}%\n"
    plan_text += f"Số cuộn cần: {coil_count}\n"
    
    # Summarize divisions used
    division_counts = {}
    for plan in slitting_plan:
        div = plan["division"]
        division_counts[div] = division_counts.get(div, 0) + plan["coils"]
    
    plan_text += "\nSố lượng cuộn theo kích cỡ:\n"
    for div, count in division_counts.items():
        if div == 1.0:
            plan_text += f"Cuộn mẹ đầy đủ {mother_coil_width}mm ({coil_weight}kg): {count} cuộn\n"
        else:
            plan_text += f"Cuộn mẹ {mother_coil_width}mm chia nhỏ ({div*100:.0f}%, {div*coil_weight:.0f}kg): {count} cuộn\n"
    
    return {
        "total_input_weight": total_input_weight,
        "total_waste_weight": total_waste_weight,
        "waste_percentage": waste_percentage,
        "coil_count": coil_count,
        "slitting_plan": slitting_plan,
        "plan_text": plan_text,
        "total_output_weight": total_output_weight,
        "division_counts": division_counts
    }

def process_optimization_with_division(data, steel_density, mother_coil_options, coil_weight, min_waste, thickness, division_options=[0.5]):
    """Process the entire optimization workflow with coil division options"""
    # Global variables needed for calculations
    global COIL_WEIGHT
    COIL_WEIGHT = coil_weight
    
    output_text = "===== STEEL COIL SLITTING OPTIMIZATION RESULTS (WITH COIL DIVISION) =====\n\n"
    
    # Calculate total output weight
    total_output_weight = calculate_total_output_weight(data)
    output_text += f"Tổng Trọng lượng đầu ra: {total_output_weight:.2f}kg\n"
    
    # Convert weights to lengths (for reference only)
    for item in data:
        thickness_m = thickness/1000
        width_m = item["width"] / 1000
        area = item["weight"] / (steel_density * thickness_m)
        length_m = area / width_m
        item["length_m"] = length_m
        item["length_per_coil_m"] = (coil_weight / (steel_density * thickness_m)) / width_m

        output_text += f"Khổ: {item['width']}mm, Trọng Lượng: {item['weight']}kg, Chiều Dài: {item['length_m']:.2f}m\n"

    # Combine duplicate widths
    unique_data = {}
    for item in data:
        if item["width"] in unique_data:
            unique_data[item["width"]]["weight"] += item["weight"]
        else:
            unique_data[item["width"]] = item.copy()
            
    data = list(unique_data.values())
   
    # Sort by weight and width for easier combination planning
    data.sort(key=lambda x: (-x["weight"], -x["width"]))

    # Run the mixed slitting plan (with standard function)
    output_text += "\n### CHẠY PHƯƠNG ÁN PHỐI HỢP ###"
    mixed_result = execute_mixed_slitting_plan(data, mother_coil_options, coil_weight, min_waste, total_output_weight)
    output_text += mixed_result["plan_text"]
    
    # Evaluate each mother coil width individually (with division)
    individual_results = {}
    individual_text = "\n### ĐÁNH GIÁ TỪNG LOẠI CUỘN MẸ RIÊNG BIỆT (CÓ THỂ CHIA NHỎ) ###\n"
    
    for width in mother_coil_options:
        result = optimize_single_mothercoil_with_division(data, width, coil_weight, min_waste, steel_density, thickness, total_output_weight, division_options)
        individual_results[width] = result
        individual_text += result["plan_text"]

    output_text += individual_text

    # Compare all results
    output_text += "\n### SO SÁNH TẤT CẢ PHƯƠNG ÁN ###\n"
    output_text += "1. Phương án phối hợp nhiều loại cuộn mẹ:\n"
    output_text += f"   Trọng lượng đầu vào: {mixed_result['total_input_weight']:.2f}kg\n"
    output_text += f"   Tổng Trọng lượng đầu ra: {mixed_result['total_input_weight']-mixed_result['total_waste_weight']:.2f}kg\n"
    output_text += f"   Tổng Trọng lượng yêu cầu: {mixed_result['total_output_weight']:.2f}kg\n"
    output_text += f"   Trọng lượng Phế: {mixed_result['total_waste_weight']:.2f}kg\n"
    output_text += f"   Tỷ Lệ Phế: {mixed_result['waste_percentage']:.2f}%\n"
    output_text += f"   Số cuộn cần: {mixed_result['coil_count']}\n"
    output_text += "   Số lượng cuộn mẹ theo từng loại:\n"
    for width, count in mixed_result['mother_coil_counts'].items():
        output_text += f"   - Cuộn mẹ {width}mm: {count} cuộn\n"

    option_num = 2
    for width, result in individual_results.items():
        if result["coil_count"] > 0:
            output_text += f"\n{option_num}. Phương án sử dụng cuộn mẹ {width}mm (có thể chia nhỏ):\n"
            output_text += f"   Trọng lượng đầu vào: {result['total_input_weight']:.2f}kg\n"
            output_text += f"   Tổng Trọng lượng đầu ra: {result['total_input_weight']-result['total_waste_weight']:.2f}kg\n"
            output_text += f"   Tổng Trọng lượng yêu cầu: {result['total_output_weight']:.2f}kg\n"
            output_text += f"   Trọng lượng Phế: {result['total_waste_weight']:.2f}kg\n"
            output_text += f"   Tỷ Lệ Phế: {result['waste_percentage']:.2f}%\n"
            output_text += f"   Số cuộn cần: {result['coil_count']}\n"
            # Add division details
            output_text += "   Số lượng cuộn theo kích cỡ:\n"
            for div, count in result['division_counts'].items():
                if div == 1.0:
                    output_text += f"   - Cuộn mẹ đầy đủ {width}mm ({coil_weight}kg): {count} cuộn\n"
                else:
                    output_text += f"   - Cuộn mẹ {width}mm chia nhỏ ({div*100:.0f}%, {div*coil_weight:.0f}kg): {count} cuộn\n"
            option_num += 1

    # Determine the better option
    all_options = {**individual_results, "mixed": mixed_result}
    better_option = min(all_options, key=lambda x: all_options[x]["waste_percentage"] if all_options[x]["coil_count"] > 0 else float('inf'))

    if better_option == "mixed":
        output_text += f"\nPhương án phối hợp nhiều loại cuộn mẹ có tỷ lệ phế thấp nhất: {mixed_result['waste_percentage']:.2f}%"
    else:
        output_text += f"\nPhương án sử dụng cuộn mẹ {better_option}mm (có thể chia nhỏ) có tỷ lệ phế thấp nhất: {individual_results[better_option]['waste_percentage']:.2f}%"
    
    # Create a DataFrame for the comparison table
    comparison_data = {
        'Option': ['Mixed Plan'],
        'Total Output Weight (kg)': [f"{total_output_weight:.2f}"],
        'Input Weight (kg)': [f"{mixed_result['total_input_weight']:.2f}"],
        'Waste Weight (kg)': [f"{mixed_result['total_waste_weight']:.2f}"],
        'Waste Percentage (%)': [f"{mixed_result['waste_percentage']:.2f}"],
        'Coil Count': [mixed_result['coil_count']]
    }
    
    for width, result in individual_results.items():
        if result["coil_count"] > 0:
            comparison_data['Option'].append(f"Mother Coil {width}mm (Divisible)")
            comparison_data['Total Output Weight (kg)'].append(f"{total_output_weight:.2f}")
            comparison_data['Input Weight (kg)'].append(f"{result['total_input_weight']:.2f}")
            comparison_data['Waste Weight (kg)'].append(f"{result['total_waste_weight']:.2f}")
            comparison_data['Waste Percentage (%)'].append(f"{result['waste_percentage']:.2f}")
            comparison_data['Coil Count'].append(result['coil_count'])
    
    comparison_df = pd.DataFrame(comparison_data)
    
    # Highlight the best option
    if better_option == "mixed":
        best_option_text = f"Best Option: Mixed Plan (Waste: {mixed_result['waste_percentage']:.2f}%)"
    else:
        best_option_text = f"Best Option: Mother Coil {better_option}mm with Division (Waste: {individual_results[better_option]['waste_percentage']:.2f}%)"
    
    return output_text, comparison_df, best_option_text

# Update the optimize_slitting function to include division options
def optimize_slitting_with_division(steel_density, mother_coil_widths, coil_weight, min_waste, thickness, strip_data, division_options=[0.5]):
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
    data = process_strip_data(strip_data)
    
    return process_optimization_with_division(data, STEEL_DENSITY, MOTHER_COIL_OPTIONS, COIL_WEIGHT, MIN_WASTE, THICKNESS, division_options)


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
    data = process_strip_data(strip_data)
    
    return process_optimization(data, STEEL_DENSITY, MOTHER_COIL_OPTIONS, COIL_WEIGHT, MIN_WASTE, THICKNESS)

def process_strip_data(strip_data):
    """Process strip data from various input formats"""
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
                return get_default_strip_data()
        
        # Convert dataframe to list of dicts
        if 'df' in locals():
            for _, row in df.iterrows():
                width = int(row['width'])
                weight = float(row['weight'])
                data.append({"width": width, "weight": weight})
    except Exception as e:
        # If there's an error, use default data
        return get_default_strip_data()
    
    return data

def get_default_strip_data():
    """Return default strip data"""
    return [
        {"width": 150, "weight": 50868},
        {"width": 210, "weight": 127924},
        {"width": 220, "weight": 69633},
        {"width": 662, "weight": 184379},
        {"width": 662, "weight": 184379},
        {"width": 376, "weight": 117119}
    ]
    
def calculate_total_output_weight(data):
    """Calculate total output weight from strip data"""
    return sum(item['weight'] for item in data)

def calculate_strip_weight(mother_coil_width, strip_width, mother_coil_weight):
    """Calculate weight of a strip from a mother coil"""
    # The weight of a strip is proportional to its width relative to the mother coil
    return (strip_width / mother_coil_width) * mother_coil_weight

def find_combinations(items, mother_coil_width, min_waste):
    """Find possible combinations for a mother coil width"""
    best_combinations = []
    remaining_weights = {item["width"]: item["weight"] for item in items}

    def backtrack(combination, current_width, start_idx):
        # Calculate waste
        waste = mother_coil_width - current_width

        # Valid combination if waste is acceptable
        if min_waste <= waste < mother_coil_width:
            # Calculate how many coils we can make with this combination
            max_coils = float('inf')
            for width, count in combination.items():
                if count > 0:
                    item = next(item for item in items if item["width"] == width)
                    coils_possible = remaining_weights[width] / (count * calculate_strip_weight(mother_coil_width, width, COIL_WEIGHT))
                    max_coils = min(max_coils, coils_possible) + 1  # Can use extra 1 coil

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
            if current_width + width <= mother_coil_width - min_waste:
                combination[width] = combination.get(width, 0) + 1
                backtrack(combination, current_width + width, i)
                combination[width] = combination.get(width, 0) - 1

    backtrack({}, 0, 0)

    # Sort by waste percentage (lower is better)
    best_combinations.sort(key=lambda x: (x["waste_percent"], -x["coils"]))
    return best_combinations

def find_best_combination(data, mother_coil_options, min_waste, coil_weight):
    """Find the best combination across all mother coil options"""
    all_combinations = []

    # Find combinations for each mother coil width
    for mother_coil_width in mother_coil_options:
        valid_items = [item for item in data if item["width"] <= mother_coil_width - min_waste]
        if valid_items:
            combinations = find_combinations(valid_items, mother_coil_width, min_waste)
            all_combinations.extend(combinations)

    # Sort by waste percentage (lower is better)
    all_combinations.sort(key=lambda x: x["waste_percent"])
    
    return all_combinations[:5]  # Return top 5 best combinations

def optimize_single_mothercoil(data, mother_coil_width, coil_weight, min_waste, steel_density, thickness, total_output_weight):
    """Optimize slitting for a single mother coil width"""
    # Get valid items for this mother coil width
    valid_items = [item.copy() for item in data if item["width"] <= mother_coil_width - min_waste]
    
    if not valid_items:
        return {
            "total_input_weight": 0,
            "total_waste_weight": 0,
            "waste_percentage": 0,
            "coil_count": 0,
            "slitting_plan": [],
            "plan_text": f"Không có khổ băng phù hợp cho cuộn mẹ {mother_coil_width}mm\n",
            "total_output_weight": total_output_weight
        }

    remaining_weights = {item["width"]: item["weight"] for item in data}
    total_input_weight = 0
    total_waste_weight = 0
    coil_count = 0
    slitting_plan = []
    plan_text = f"\n--- ĐÁNH GIÁ CUỘN MẸ {mother_coil_width}mm ---\n"
    plan_text += "Tổng lượng cần:\n"
    for item in data:
        plan_text += f"Khổ: {item['width']}mm, yêu cầu trọng lượng: {item['weight']:.2f}kg\n"

    while any(weight > 0 for weight in remaining_weights.values()):
        # Get valid items (those with remaining weight)
        valid_items = [item.copy() for item in data if remaining_weights[item["width"]] > 0 and item["width"] <= mother_coil_width - min_waste]

        if not valid_items:
            break

        # Update the remaining weights for valid items
        for item in valid_items:
            item["weight"] = remaining_weights[item["width"]]

        # Find combinations for this mother coil width
        combinations = find_combinations(valid_items, mother_coil_width, min_waste)

        if not combinations:
            plan_text += f"Không tìm thấy phối băng phù hợp cho cuộn mẹ {mother_coil_width}mm\n"
            break

        # Use the best combination (least waste)
        best = combinations[0]
        coil_count += best["coils"]

        # Add to slitting plan
        slitting_plan.append({
            "combination": best["combination"],
            "waste": best["waste"],
            "waste_percent": best["waste_percent"],
            "coils": best["coils"]
        })

        # NEW IMPROVED OUTPUT FORMAT
        plan_text += f"\nPAXB #{len(slitting_plan)}:\n"
        plan_text += f"Khổ cuộn mẹ  |   số cuộn   | số kg\n"
        plan_text += f"{mother_coil_width:4d}        |  {best['coils']:3d}      |   {best['coils'] * coil_weight:5.0f}\n\n"

        plan_text += "| Thông tin      |" + " | ".join([f" Quy cách {i+1:2d} " for i in range(len(best['combination']))]) + " | Băng Biên |\n"
        plan_text += "|" + "-"*15 + "|" + "-"*14 * len(best['combination']) + "----------|\n"

        plan_text += "| Băng (mm)      |" + " | ".join([f" {width:11d} " for width in best['combination'].keys()]) + f" | {best['waste']:9d} |\n"
        plan_text += "| Số Băng            |" + " | ".join([f" {count:11d} " for count in best['combination'].values()]) + " |     1     |\n"

        strip_weights = [calculate_strip_weight(mother_coil_width, width, coil_weight) for width in best['combination'].keys()]
        plan_text += "| KL băng (kg)   |" + " | ".join([f" {weight:11,.0f} " for weight in strip_weights]) + f" | {calculate_strip_weight(mother_coil_width, best['waste'], coil_weight):9,.0f} |\n"

        total_weights = [weight * count * best['coils'] for weight, count in zip(strip_weights, best['combination'].values())]
        plan_text += "| KL tổng (kg)   |" + " | ".join([f" {weight:11,.0f} " for weight in total_weights]) + f" | {calculate_strip_weight(mother_coil_width, best['waste'], coil_weight) * best['coils']:9,.0f} |\n\n"

        # Calculate input and waste weight
        batch_input_weight = coil_weight * best["coils"]
        batch_waste_weight = (best["waste"] / mother_coil_width) * batch_input_weight

        total_input_weight += batch_input_weight
        total_waste_weight += batch_waste_weight

        # Update remaining weights needed
        for strip_width, count in best["combination"].items():
            weight_used = calculate_strip_weight(mother_coil_width, strip_width, coil_weight) * count * best["coils"]
            remaining_weights[strip_width] -= weight_used
            remaining_weights[strip_width] = max(0, remaining_weights[strip_width])
        
        # Update remaining weights and display
        plan_text += "### Tổng lượng còn lại của từng khổ thép:\n"
        plan_text += "| Khổ (mm) | Lượng còn lại (kg) |\n"
        plan_text += "|----------|--------------------|"
        for width, weight in remaining_weights.items():
            plan_text += f"\n| {width:8d} | {weight:18,.2f} |"
        plan_text += "\n\n"
    
    # Add summary
    plan_text += f"\n### TỔNG KẾT CHO CUỘN MẸ {mother_coil_width}mm ###\n"
    plan_text += f"Trọng lượng đầu vào: {total_input_weight:.2f}kg\n"
    plan_text += f"Trọng lượng Phế: {total_waste_weight:.2f}kg\n"
    waste_percentage = (total_waste_weight/total_input_weight)*100 if total_input_weight > 0 else 0
    plan_text += f"Tỷ Lệ Phế: {waste_percentage:.2f}%\n"
    plan_text += f"Số cuộn cần: {coil_count}\n"
    
    return {
        "total_input_weight": total_input_weight,
        "total_waste_weight": total_waste_weight,
        "waste_percentage": waste_percentage,
        "coil_count": coil_count,
        "slitting_plan": slitting_plan,
        "plan_text": plan_text,
        "total_output_weight": total_output_weight
    }
def execute_mixed_slitting_plan(data, mother_coil_options, coil_weight, min_waste, total_output_weight):
    """Execute a mixed slitting plan using multiple mother coil widths"""
    remaining_weights = {item["width"]: item["weight"] for item in data}
    total_input_weight = 0
    total_waste_weight = 0
    coil_count = 0
    slitting_plan = []       
    
    plan_text = "\n\n### KẾ HOẠCH XẢ BĂNG PHỐI HỢP NHIỀU LOẠI CUỘN MẸ ###\n"
    plan_text += "Tổng lượng cần:\n"
    for item in data:
        plan_text += f"Khổ: {item['width']}mm, yêu cầu trọng lượng: {item['weight']:.2f}kg\n"
    
    # Initialize dictionary to track remaining strips for each PAXB
    remaining_strips = {}

    while any(weight > 0 for weight in remaining_weights.values()):
        # Get valid items (those with remaining weight)
        valid_items = [item.copy() for item in data if remaining_weights[item["width"]] > 0]

        if not valid_items:
            break

        # Update the remaining weights for valid items
        for item in valid_items:
            item["weight"] = remaining_weights[item["width"]]

        # Find best combinations across all mother coil widths
        best_combinations = find_best_combination(valid_items, mother_coil_options, min_waste, coil_weight)

        if not best_combinations:
            plan_text += "No valid combinations found.\n"
            break

        # Use the best combination (least waste)
        best = best_combinations[0]
        mother_coil_width = best["mother_coil_width"]

        # Calculate the maximum number of coils we can make
        max_coils = float('inf')
        for width, count in best["combination"].items():
            if count > 0:
                strip_weight = calculate_strip_weight(mother_coil_width, width, coil_weight)
                coils_possible = remaining_weights[width] / (count * strip_weight)
                max_coils = min(max_coils, coils_possible)

        coils_to_make = max(1, int(max_coils))
        coil_count += coils_to_make

        # Add to slitting plan
        slitting_plan.append({
            "mother_coil_width": mother_coil_width,
            "combination": best["combination"],
            "waste": best["waste"],
            "waste_percent": best["waste_percent"],
            "coils": best["coils"]
        })

        
        combination_str = ""
        total_width_used = 0
        
        # Print strip information with calculated weights
        for width, count in best["combination"].items():
            if count > 0:
                total_width_used += width * count
                strip_weight = calculate_strip_weight(mother_coil_width, width, coil_weight)
                combination_str += f"{count}x{width}mm ({strip_weight:.2f}kg/cuộn) + "

        plan_text += f"\nPAXB #{len(slitting_plan)}:\n"
        plan_text += f"Khổ cuộn mẹ  |   số cuộn   | số kg\n"
        plan_text += f"{mother_coil_width:4d}        |  {best['coils']:3d}      |   {best['coils'] * coil_weight:5.0f}\n\n"

        plan_text += "| Thông tin      |" + " | ".join([f" Quy cách {i+1:2d} " for i in range(len(best['combination']))]) + " | Băng Biên |\n"
        plan_text += "|" + "-"*15 + "|" + "-"*14 * len(best['combination']) + "----------|\n"

        plan_text += "| Băng (mm)      |" + " | ".join([f" {width:11d} " for width in best['combination'].keys()]) + f" | {best['waste']:9d} |\n"
        plan_text += "| Số Băng            |" + " | ".join([f" {count:11d} " for count in best['combination'].values()]) + " |     1     |\n"

        strip_weights = [calculate_strip_weight(mother_coil_width, width, coil_weight) for width in best['combination'].keys()]
        plan_text += "| KL băng (kg)   |" + " | ".join([f" {weight:11,.0f} " for weight in strip_weights]) + f" | {calculate_strip_weight(mother_coil_width, best['waste'], coil_weight):9,.0f} |\n"

        total_weights = [weight * count * best['coils'] for weight, count in zip(strip_weights, best['combination'].values())]
        plan_text += "| KL tổng (kg)   |" + " | ".join([f" {weight:11,.0f} " for weight in total_weights]) + f" | {calculate_strip_weight(mother_coil_width, best['waste'], coil_weight) * best['coils']:9,.0f} |\n\n"

        # Calculate input and waste weight
        batch_input_weight = coil_weight * best["coils"]
        batch_waste_weight = (best["waste"] / mother_coil_width) * batch_input_weight

        total_input_weight += batch_input_weight
        total_waste_weight += batch_waste_weight

        # Update remaining weights needed
        remaining_strips[len(slitting_plan)] = {}
        for width, count in best["combination"].items():
            if count > 0:
                weight_used = calculate_strip_weight(mother_coil_width, width, coil_weight) * count * coils_to_make
                remaining_weights[width] -= weight_used
                remaining_weights[width] = max(0, remaining_weights[width])
                remaining_strips[len(slitting_plan)][width] = remaining_weights[width]

        # Update remaining weights and display
        plan_text += "### Tổng lượng còn lại của từng khổ thép:\n"
        plan_text += "| Khổ (mm) | Lượng còn lại (kg) |\n"
        plan_text += "|----------|--------------------|"
        for width, weight in remaining_weights.items():
            plan_text += f"\n| {width:8d} | {weight:18,.2f} |"
        plan_text += "\n\n"

    # Summary
    plan_text += "\n### TỔNG KẾT PHƯƠNG ÁN PHỐI HỢP NHIỀU LOẠI CUỘN MẸ ###\n"
    plan_text += f"Trọng lượng đầu vào: {total_input_weight:.2f}kg\n"
    plan_text += f"Trọng lượng Phế: {total_waste_weight:.2f}kg\n"
    waste_percentage = (total_waste_weight/total_input_weight)*100 if total_input_weight > 0 else 0
    plan_text += f"Tỷ Lệ Phế: {waste_percentage:.2f}%\n"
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
        "waste_percentage": waste_percentage,
        "coil_count": coil_count,
        "slitting_plan": slitting_plan,
        "mother_coil_counts": mother_coil_counts,
        "plan_text": plan_text,
        "total_output_weight": total_output_weight
    }

def process_optimization(data, steel_density, mother_coil_options, coil_weight, min_waste, thickness):
    """Process the entire optimization workflow"""
    # Global variables needed for calculations
    global COIL_WEIGHT
    COIL_WEIGHT = coil_weight
    
    output_text = "===== STEEL COIL SLITTING OPTIMIZATION RESULTS =====\n\n"
    
    # Calculate total output weight
    total_output_weight = calculate_total_output_weight(data)
    output_text += f"Tổng Trọng lượng đầu ra: {total_output_weight:.2f}kg\n"
    
    # Convert weights to lengths (for reference only)
    for item in data:
        thickness_m = thickness/1000
        width_m = item["width"] / 1000
        area = item["weight"] / (steel_density * thickness_m)
        length_m = area / width_m
        item["length_m"] = length_m
        item["length_per_coil_m"] = (coil_weight / (steel_density * thickness_m)) / width_m

        output_text += f"Khổ: {item['width']}mm, Trọng Lượng: {item['weight']}kg, Chiều Dài: {item['length_m']:.2f}m\n"

    # Combine duplicate widths
    unique_data = {}
    for item in data:
        if item["width"] in unique_data:
            unique_data[item["width"]]["weight"] += item["weight"]
        else:
            unique_data[item["width"]] = item.copy()
            
    data = list(unique_data.values())
   
    # Sort by weight and width for easier combination planning
    data.sort(key=lambda x: (-x["weight"], -x["width"]))

    # Run the mixed slitting plan
    output_text += "\n### CHẠY PHƯƠNG ÁN PHỐI HỢP ###"
    mixed_result = execute_mixed_slitting_plan(data, mother_coil_options, coil_weight, min_waste, total_output_weight)
    output_text += mixed_result["plan_text"]
    
    # Evaluate each mother coil width individually
    individual_results = {}
    individual_text = "\n### ĐÁNH GIÁ TỪNG LOẠI CUỘN MẸ RIÊNG BIỆT ###\n"
    
    for width in mother_coil_options:
        result = optimize_single_mothercoil(data, width, coil_weight, min_waste, steel_density, thickness, total_output_weight)
        individual_results[width] = result
        individual_text += result["plan_text"]

    output_text += individual_text

    # Compare all results
    output_text += "\n### SO SÁNH TẤT CẢ PHƯƠNG ÁN ###\n"
    output_text += "1. Phương án phối hợp nhiều loại cuộn mẹ:\n"
    output_text += f"   Trọng lượng đầu vào: {mixed_result['total_input_weight']:.2f}kg\n"
    output_text += f"   Tổng Trọng lượng đầu ra: {mixed_result['total_input_weight']-mixed_result['total_waste_weight']:.2f}kg\n"
    output_text += f"   Tổng Trọng lượng yêu cầu: {mixed_result['total_output_weight']:.2f}kg\n"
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
            output_text += f"   Tổng Trọng lượng đầu ra: {result['total_input_weight']-result['total_waste_weight']:.2f}kg\n"
            output_text += f"   Tổng Trọng lượng yêu cầu: {result['total_output_weight']:.2f}kg\n"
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
        'Total Output Weight (kg)': [f"{total_output_weight:.2f}"],
        'Input Weight (kg)': [f"{mixed_result['total_input_weight']:.2f}"],
        'Waste Weight (kg)': [f"{mixed_result['total_waste_weight']:.2f}"],
        'Waste Percentage (%)': [f"{mixed_result['waste_percentage']:.2f}"],
        'Coil Count': [mixed_result['coil_count']]
    }
    
    for width, result in individual_results.items():
        if result["coil_count"] > 0:
            comparison_data['Option'].append(f"Mother Coil {width}mm")
            comparison_data['Total Output Weight (kg)'].append(f"{total_output_weight:.2f}")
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
        'weight': [50000, 120000, 70000, 185000, 150000, 120000]
    })
    df.to_csv('example_strip_data.csv', index=False)
    return "example_strip_data.csv"

# Function to create the strip data input interface
def create_strip_data_input():
    example_df = pd.DataFrame({
        'width': [150, 210, 220, 662, 662, 376],
        'weight': [50000, 120000, 70000, 185000, 150000, 120000]
    })
    return example_df

# Update the Gradio interface to include division options
with gr.Blocks(title="Chương Trình Tính Phương Án Xả Băng (Nâng Cao)") as demo:
    gr.Markdown("# Công cụ tính Phương Án Xả Băng (Nâng Cao)")
    gr.Markdown("Chương trình tính Phương Án Xả Băng do Nguyễn Ngọc Đăng Khoa - P.GĐ Gia Công Thép SMC lập trình")
    gr.Markdown("Phiên bản v0.5 - Có thể chia nhỏ cuộn mẹ")
    
    with gr.Tab("Tham Số và Kết Quả"):
        with gr.Row():
            with gr.Column():
                steel_density = gr.Number(value=7.85, label="Tỷ trọng thép(kg/m³)")
                mother_coil_widths = gr.Textbox(value="1219, 1250", label="Khổ cuộn mẹ, thêm dấu phẩy vào giữa các size.")
                coil_weight = gr.Number(value=10000, label="Trọng Lượng cuộn mẹ(kg), Lưu ý cuộn mẹ phải nhỏ hơn tổng trọng lượng các size")
                min_waste = gr.Number(value=5, label="Băng biên ít nhất(mm)")
                thickness = gr.Number(value=2, label="Độ dày thép(mm)")
                use_division = gr.Checkbox(value=True, label="Cho phép chia nhỏ cuộn mẹ")
                division_options = gr.Textbox(value="0.5", label="Tỷ lệ chia nhỏ (0.5 = 50%), nhiều giá trị cách nhau bởi dấu phẩy")
            
            with gr.Column():
                gr.Markdown("### Khổ Băng yêu cầu")
                gr.Markdown("Nhập khổ băng (mm) và trọng lượng (kg)")
                gr.Markdown("Có thể xoá bớt dòng hoặc thêm dòng, vui lòng đừng để trống sẽ chạy ra sai hoặc không ra kết quả")
                
                strip_data = gr.Dataframe(
                    headers=["width", "weight"],
                    datatype=["number", "number"],
                    value=create_strip_data_input,
                    label="Khổ Thành Phẩm"
                )
        
        run_btn = gr.Button("Chạy Phương Án", variant="primary")

        gr.Markdown("### Kết Quả")
        best_option = gr.Textbox(label="PA Tối Ưu")
        comparison_table = gr.Dataframe(label="So Sánh Phương Án")
        output_text = gr.Textbox(label="Chi Tiết PAXB", lines=30)
    
    # Updated event handler with division option
    def run_optimization(steel_density, mother_coil_widths, coil_weight, min_waste, thickness, strip_data, 
                        use_division, division_options):
        if use_division:
            # Process division options
            if isinstance(division_options, str):
                div_options = [float(x.strip()) for x in division_options.split(",")]
            else:
                div_options = [0.5]  # Default
            return optimize_slitting_with_division(steel_density, mother_coil_widths, coil_weight, min_waste, 
                                                  thickness, strip_data, div_options)
        else:
            # Use original function without division
            return optimize_slitting(steel_density, mother_coil_widths, coil_weight, min_waste, thickness, strip_data)
    
    # Define event handler with the new parameters
    run_btn.click(
        fn=run_optimization,
        inputs=[
            steel_density,
            mother_coil_widths,
            coil_weight,
            min_waste,
            thickness,
            strip_data,
            use_division,
            division_options
        ],
        outputs=[output_text, comparison_table, best_option]
    )

if __name__ == "__main__":
    demo.launch()