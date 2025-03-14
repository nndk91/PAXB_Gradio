from typing import List, Dict, Union, Tuple
import datetime
import logging
from functools import lru_cache
import numpy as np
import pandas as pd
import gradio as gr

# Configure logging
logging.basicConfig(level=logging.INFO, filename='slitting_optimizer.log',
                   format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class SlittingOptimizer:
    """Steel coil slitting optimization class"""
    
    def __init__(self, steel_density: float, coil_weight: float, 
                 min_waste: float, thickness: float):
        """Initialize optimizer with material parameters"""
        self.steel_density = float(steel_density)
        self.coil_weight = float(coil_weight)
        self.min_waste = float(min_waste)
        self.thickness = float(thickness)
        self.validate_params()

    def validate_params(self) -> None:
        """Validate initialization parameters"""
        params = {
            "steel_density": self.steel_density,
            "coil_weight": self.coil_weight,
            "min_waste": self.min_waste,
            "thickness": self.thickness
        }
        for name, value in params.items():
            if value <= 0:
                raise ValueError(f"{name} must be positive: {value}")
        logger.info("Parameters validated successfully")

    @staticmethod
    def process_strip_data(strip_data: Union[pd.DataFrame, str, List[Dict]]) -> List[Dict]:
        """Process and validate strip data from various input formats"""
        try:
            if isinstance(strip_data, pd.DataFrame):
                df = strip_data
            elif isinstance(strip_data, str) and strip_data.endswith('.csv'):
                df = pd.read_csv(strip_data)
            else:
                return SlittingOptimizer._get_default_strip_data()

            if not {'width', 'weight'}.issubset(df.columns):
                raise ValueError("Input must contain 'width' and 'weight' columns")

            data = []
            for _, row in df.iterrows():
                width = float(row['width'])
                weight = float(row['weight'])
                if width <= 0 or weight <= 0:
                    raise ValueError(f"Invalid value: width={width}, weight={weight}")
                data.append({"width": width, "weight": weight})
            
            if not data:
                raise ValueError("No valid strip data provided")
                
            logger.info(f"Processed {len(data)} strip entries")
            return data
            
        except Exception as e:
            logger.warning(f"Error processing strip data: {str(e)}. Using default data")
            return SlittingOptimizer._get_default_strip_data()

    @staticmethod
    def _get_default_strip_data() -> List[Dict]:
        """Return default strip data"""
        return [
            {"width": 150, "weight": 50868},
            {"width": 210, "weight": 127924},
            {"width": 220, "weight": 69633},
            {"width": 662, "weight": 184379},
            {"width": 662, "weight": 184379},
            {"width": 376, "weight": 117119}
        ]

    @lru_cache(maxsize=1000)
    def calculate_strip_weight(self, mother_coil_width: float, 
                             strip_width: float) -> float:
        """Calculate weight of a strip from mother coil"""
        return (strip_width / mother_coil_width) * self.coil_weight

    def find_combinations(self, items: List[Dict], mother_coil_width: float) -> List[Dict]:
        """Find optimal slitting combinations"""
        remaining_weights = {item["width"]: item["weight"] for item in items}
        items_sorted = sorted(items, key=lambda x: x["width"], reverse=True)
        best_combinations = []

        def backtrack(combination: Dict, current_width: float, 
                     start_idx: int, best_waste: float = float('inf')) -> None:
            waste = mother_coil_width - current_width
            
            if waste >= best_waste:
                return
                
            if self.min_waste <= waste < mother_coil_width:
                max_coils = float('inf')
                combo_dict = combination.copy()
                
                for width, count in combo_dict.items():
                    if count > 0:
                        strip_weight = self.calculate_strip_weight(mother_coil_width, width)
                        coils_possible = remaining_weights[width] / (count * strip_weight)
                        max_coils = min(max_coils, coils_possible) + 1
                
                max_coils = int(max_coils)
                if max_coils > 0:
                    best_combinations.append({
                        "combination": combo_dict,
                        "waste": waste,
                        "coils": max_coils,
                        "waste_percent": (waste / mother_coil_width) * 100,
                        "mother_coil_width": mother_coil_width
                    })
                    best_waste = min(best_waste, waste)
            
            for i in range(start_idx, len(items_sorted)):
                width = items_sorted[i]["width"]
                if current_width + width > mother_coil_width - self.min_waste:
                    continue
                combination[width] = combination.get(width, 0) + 1
                backtrack(combination, current_width + width, i, best_waste)
                combination[width] -= 1

        backtrack({}, 0, 0)
        best_combinations.sort(key=lambda x: (x["waste_percent"], -x["coils"]))
        return best_combinations[:10]

    def optimize_single_coil(self, data: List[Dict], mother_coil_width: float, 
                           division: float = 1.0) -> Dict:
        """Optimize slitting for a single mother coil with optional division"""
        actual_coil_weight = self.coil_weight * division
        valid_items = [
            item.copy() for item in data 
            if item["width"] <= mother_coil_width - self.min_waste
        ]
        
        if not valid_items:
            return self._empty_result(mother_coil_width)

        remaining_weights = {item["width"]: item["weight"] for item in data}
        total_input_weight = 0
        total_waste_weight = 0
        coil_count = 0
        slitting_plan = []
        plan_text = f"\n--- MOTHER COIL {mother_coil_width}mm (DIVISION: {division*100:.0f}%) ---\n"

        while any(w > 0 for w in remaining_weights.values()):
            valid_items = [
                {"width": item["width"], "weight": remaining_weights[item["width"]]}
                for item in data 
                if remaining_weights[item["width"]] > 0 
                and item["width"] <= mother_coil_width - self.min_waste
            ]
            
            if not valid_items:
                break
                
            combinations = self.find_combinations(valid_items, mother_coil_width)
            if not combinations:
                break

            best = combinations[0]
            coil_count += best["coils"]
            total_input_weight += actual_coil_weight * best["coils"]
            total_waste_weight += (best["waste"] / mother_coil_width) * actual_coil_weight * best["coils"]

            slitting_plan.append({
                "combination": best["combination"],
                "waste": best["waste"],
                "coils": best["coils"],
                "division": division
            })

            plan_text += self._format_plan_entry(
                len(slitting_plan), mother_coil_width, best, actual_coil_weight
            )

            for width, count in best["combination"].items():
                weight_used = self.calculate_strip_weight(mother_coil_width, width) * count * best["coils"]
                remaining_weights[width] = max(0, remaining_weights[width] - weight_used)

            plan_text += self._format_remaining_weights(remaining_weights)

        waste_percentage = (total_waste_weight / total_input_weight * 100) if total_input_weight > 0 else 0
        plan_text += f"\nSUMMARY:\nInput: {total_input_weight:.2f}kg\nWaste: {total_waste_weight:.2f}kg\nWaste%: {waste_percentage:.2f}%\nCoils: {coil_count}"
        
        return {
            "total_input_weight": total_input_weight,
            "total_waste_weight": total_waste_weight,
            "waste_percentage": waste_percentage,
            "coil_count": coil_count,
            "slitting_plan": slitting_plan,
            "plan_text": plan_text
        }

    def _empty_result(self, mother_coil_width: float) -> Dict:
        """Return empty optimization result"""
        return {
            "total_input_weight": 0,
            "total_waste_weight": 0,
            "waste_percentage": 0,
            "coil_count": 0,
            "slitting_plan": [],
            "plan_text": f"No suitable strips for mother coil {mother_coil_width}mm\n"
        }

    def _format_plan_entry(self, plan_num: int, mother_coil_width: float, 
                         best: Dict, coil_weight: float) -> str:
        """Format a single plan entry"""
        text = f"\nPLAN #{plan_num}:\n"
        text += f"Mother Width | Coils | Total Weight\n"
        text += f"{mother_coil_width:4.0f}mm      | {best['coils']:3d}   | {best['coils'] * coil_weight:,.0f}kg\n\n"
        
        headers = ["Info"] + [f"Strip {i+1}" for i in range(len(best['combination']))] + ["Waste"]
        text += "|" + "|".join(f"{h:^13}" for h in headers) + "|\n"
        text += "|" + "|".join("-"*13 for _ in headers) + "|\n"
        
        widths = list(best["combination"].keys()) + [best["waste"]]
        counts = list(best["combination"].values()) + [1]
        weights = [self.calculate_strip_weight(mother_coil_width, w) for w in best["combination"].keys()] + \
                 [self.calculate_strip_weight(mother_coil_width, best["waste"])]
        
        text += f"| Width (mm)  |" + "|".join(f"{w:^13.0f}" for w in widths) + "|\n"
        text += f"| Count       |" + "|".join(f"{c:^13d}" for c in counts) + "|\n"
        text += f"| Weight (kg) |" + "|".join(f"{w:^13,.0f}" for w in weights) + "|\n"
        return text

    def _format_remaining_weights(self, remaining_weights: Dict[float, float]) -> str:
        """Format remaining weights table"""
        text = "\nRemaining Quantities:\n"
        text += "| Width (mm) | Remaining (kg) |\n"
        text += "|------------|----------------|\n"
        for width, weight in remaining_weights.items():
            text += f"| {width:10.0f} | {weight:14,.2f} |\n"
        return text

    def optimize(self, mother_coil_widths: Union[str, List[float]], 
                strip_data: Union[pd.DataFrame, str], 
                division_options: List[float] = [1.0]) -> Tuple[str, pd.DataFrame, str]:
        """Run complete optimization with division options"""
        data = self.process_strip_data(strip_data)
        if isinstance(mother_coil_widths, str):
            mother_coil_options = [float(x.strip()) for x in mother_coil_widths.split(",")]
        else:
            mother_coil_options = mother_coil_widths

        output_text = "=== STEEL COIL SLITTING OPTIMIZATION ===\n\n"
        total_output_weight = sum(item["weight"] for item in data)
        output_text += f"Total Required Weight: {total_output_weight:,.2f}kg\n"

        results = {}
        for width in mother_coil_options:
            for division in division_options:
                key = f"{width}mm_{division*100:.0f}%"
                results[key] = self.optimize_single_coil(data, width, division)
                output_text += results[key]["plan_text"]

        # Create comparison table
        comparison_data = {
            "Option": [],
            "Input Weight (kg)": [],
            "Waste Weight (kg)": [],
            "Waste %": [],
            "Coil Count": []
        }
        
        for key, result in results.items():
            if result["coil_count"] > 0:
                comparison_data["Option"].append(key)
                comparison_data["Input Weight (kg)"].append(f"{result['total_input_weight']:,.2f}")
                comparison_data["Waste Weight (kg)"].append(f"{result['total_waste_weight']:,.2f}")
                comparison_data["Waste %"].append(f"{result['waste_percentage']:.2f}")
                comparison_data["Coil Count"].append(result["coil_count"])

        comparison_df = pd.DataFrame(comparison_data)
        best_option = min(results.items(), 
                         key=lambda x: x[1]["waste_percentage"] if x[1]["coil_count"] > 0 else float('inf'))
        best_option_text = f"Best Option: {best_option[0]} (Waste: {best_option[1]['waste_percentage']:.2f}%)"

        logger.info(f"Optimization completed. Best option: {best_option_text}")
        return output_text, comparison_df, best_option_text

def create_gradio_interface() -> gr.Blocks:
    """Create Gradio interface for the optimizer"""
    with gr.Blocks(title="Steel Coil Slitting Optimizer") as demo:
        gr.Markdown("# Steel Coil Slitting Optimizer")
        gr.Markdown("Version 0.5 - Advanced Slitting Optimization")

        with gr.Row():
            with gr.Column():
                inputs = {
                    "steel_density": gr.Number(value=7.85, label="Steel Density (kg/m³)"),
                    "mother_coil_widths": gr.Textbox(value="1219, 1250", label="Mother Coil Widths (mm)"),
                    "coil_weight": gr.Number(value=10000, label="Coil Weight (kg)"),
                    "min_waste": gr.Number(value=5, label="Minimum Waste (mm)"),
                    "thickness": gr.Number(value=2, label="Thickness (mm)"),
                    "division_options": gr.Textbox(value="1.0, 0.5", label="Division Ratios (e.g., 1.0, 0.5)")
                }
                
            with gr.Column():
                strip_data = gr.Dataframe(
                    headers=["width", "weight"],
                    datatype=["number", "number"],
                    value=pd.DataFrame({
                        "width": [150, 210, 220, 662, 376],
                        "weight": [50000, 120000, 70000, 185000, 120000]
                    }),
                    label="Strip Requirements (mm, kg)"
                )

        run_btn = gr.Button("Run Optimization", variant="primary")
        outputs = [
            gr.Textbox(label="Detailed Results", lines=30),
            gr.Dataframe(label="Option Comparison"),
            gr.Textbox(label="Best Option")
        ]

        def run_optimization(*args) -> Tuple[str, pd.DataFrame, str]:
            try:
                optimizer = SlittingOptimizer(
                    args[0], args[2], args[3], args[4]
                )
                division_options = [float(x.strip()) for x in args[5].split(",")]
                return optimizer.optimize(args[1], args[6], division_options)
            except Exception as e:
                error_msg = f"Error: {str(e)}"
                logger.error(error_msg)
                return error_msg, pd.DataFrame(), "Error occurred"

        run_btn.click(
            fn=run_optimization,
            inputs=list(inputs.values()) + [strip_data],
            outputs=outputs
        )
    return demo

if __name__ == "__main__":
    demo = create_gradio_interface()
    demo.launch(server_port=8989)