import os
import json
import time
import random
from pathlib import Path
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm
from system_prompt.system_prompt_table_consistency import system_prompt_table_consistency
from utils.use_gemini import get_gemini_response
import threading


def compare_tables(table_a: str, table_b: str, max_retries: int = 5) -> dict:
    """
    Use Gemini to compare the consistency of two tables

    Args:
        table_a: Content of Table A
        table_b: Content of Table B
        max_retries: Maximum number of retries

    Returns:
        dict: A dictionary containing consistency judgment and a list of discrepancies
    """
    if not table_a or not table_b:
        return {"is_consistent": False, "error": "One or both tables are empty"}

    user_prompt = f"Table A:\n{table_a}\n\nTable B:\n{table_b}"
    last_error = None

    for attempt in range(max_retries):
        try:
            result_text, response = get_gemini_response(
                user_prompt=user_prompt,
                system_prompt=system_prompt_table_consistency
            )

            # Clean up the result to ensure it is valid JSON
            clean_text = result_text.strip()
            if clean_text.startswith("```json"):
                clean_text = clean_text[7:]
            if clean_text.endswith("```"):
                clean_text = clean_text[:-3]

            comparison_result = json.loads(clean_text)

            # Add token usage information
            usage_metadata = None
            if hasattr(response, 'usage_metadata'):
                um = response.usage_metadata
                input_tokens = getattr(um, 'prompt_token_count', 0) or getattr(um, 'input_tokens', 0)
                output_tokens = getattr(um, 'candidates_token_count', 0) or getattr(um, 'completion_tokens', 0) or getattr(um, 'output_tokens', 0)
                total_tokens = getattr(um, 'total_token_count', 0) or getattr(um, 'total_tokens', 0)
                thinking_tokens = 0
                for name in ['thinking_token_count', 'thinking_tokens', 'thought_token_count', 'thoughts_token_count']:
                    val = getattr(um, name, None)
                    if val:
                        try:
                            thinking_tokens += int(val)
                        except Exception:
                            pass
                usage_metadata = {
                    'input_tokens': input_tokens,
                    'output_tokens': output_tokens,
                    'thinking_tokens': thinking_tokens,
                    'total_tokens': total_tokens
                }
            comparison_result["usage"] = usage_metadata

            return comparison_result

        except Exception as e:
            last_error = e
            if attempt < max_retries - 1:
                wait_time = (2 ** attempt) * 1 + random.uniform(0, 1)
                time.sleep(wait_time)

    return {"is_consistent": False, "error": str(last_error)}

def process_comparison_parallel(file1_path: str, file2_path: str, output_file: str = None, max_workers: int = 8):
    """
    Read two log files, compare the tables within them, and save the results in real-time (parallel processing)

    Args:
        file1_path: Path to the first log file
        file2_path: Path to the second log file
        output_file: Path to the output file
        max_workers: Number of parallel threads
    """
    path1 = Path(file1_path)
    path2 = Path(file2_path)

    print(f"Reading file 1: {path1.name}")
    with open(path1, 'r', encoding='utf-8') as f:
        data1 = json.load(f)

    print(f"Reading file 2: {path2.name}")
    with open(path2, 'r', encoding='utf-8') as f:
        data2 = json.load(f)

    if not isinstance(data1, list) or not isinstance(data2, list):
        raise ValueError("The format of input files must be a list! Please check the data structure.")

    # Convert data from both files to dictionaries, aligned by index
    data1_dict = {item["index"]: item for item in data1 if "index" in item}
    data2_dict = {item["index"]: item for item in data2 if "index" in item}

    # Find common indices in both files
    common_indices = sorted(set(data1_dict.keys()) & set(data2_dict.keys()))
    print(f"Found {len(common_indices)} common indices for comparison.\n")

    if not output_file:
        logs_dir = Path(__file__).parent / "logs"
        logs_dir.mkdir(exist_ok=True)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_file = logs_dir / f"comparison_log_{timestamp}.json"

    comparison_results = []
    lock = threading.Lock()

    def compare_worker(index):
        item1 = data1_dict[index]
        item2 = data2_dict[index]

        query = item1.get("query", "")
        result1 = item1.get("result", {})
        table1 = result1.get("generated_table", "")
        result2 = item2.get("result", {})
        table2 = result2.get("generated_table", "")

        if not table1 or not table2:
            return {
                "index": index,
                "query": query,
                "is_consistent": False,
                "error": "One or both tables are empty",
                "table_a_empty": not bool(table1),
                "table_b_empty": not bool(table2)
            }

        result = compare_tables(table1, table2)

        discrepancies = result.get("discrepancies", [])
        total_cells = result.get("total_cells", 0)

        # Calculate per-query match rate
        if total_cells > 0:
            query_match_rate = 1.0 - (len(discrepancies) / total_cells)
            query_match_rate = max(0.0, query_match_rate)  # Ensure not negative
        else:
            query_match_rate = 1.0 if result.get("is_consistent") else 0.0

        entry = {
            "index": index,
            "query": query,
            "table1": table1,
            "table2": table2,
            "is_consistent": result.get("is_consistent"),
            "discrepancies": discrepancies,
            "total_cells": total_cells,
            "match_rate": query_match_rate,
            "usage": result.get("usage"),
            "file1_source": path1.name,
            "file2_source": path2.name
        }

        if "error" in result:
            entry["error"] = result["error"]

        return entry

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_index = {executor.submit(compare_worker, index): index for index in common_indices}
        with tqdm(total=len(common_indices), desc="Processing", unit="comparison") as pbar:
            for future in as_completed(future_to_index):
                result = future.result()
                with lock:
                    comparison_results.append(result)
                    # Save results in real-time
                    with open(output_file, 'w', encoding='utf-8') as f:
                        json.dump({
                            "compared_at": datetime.now().isoformat(),
                            "file1": str(path1),
                            "file2": str(path2),
                            "total_compared": len(comparison_results),
                            "results": comparison_results
                        }, f, ensure_ascii=False, indent=2)
                pbar.update(1)

    print(f"\n{'='*60}")
    print(f"Comparison completed!")
    print(f"Total comparisons: {len(comparison_results)}")
    print(f"Results saved to: {output_file}")
    print(f"{'='*60}")

if __name__ == "__main__":
    import sys

    if len(sys.argv) > 2:
        file1 = sys.argv[1]
        file2 = sys.argv[2]
        output = sys.argv[3] if len(sys.argv) > 3 else None
        max_workers = int(sys.argv[4]) if len(sys.argv) > 4 else 8
        process_comparison_parallel(file1, file2, output, max_workers)
    else:
        print("Usage: python compare_tables_parallel.py <file1_path> <file2_path> [output_path] [max_workers]")