import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm
from datetime import datetime
from pathlib import Path
from generate_ground_truth.generate_table.generate_tables import generate_table
import threading

def parallel_pipeline_ground_truth(input_file, output_file, max_workers=5):
    """
    Process individual queries within a JSON file in parallel, accounting for nested structure.

    Args:
        input_file (str): Path to the input JSON file.
        output_dir (str): Directory to save the results.
        max_workers (int): Number of parallel workers.

    Returns:
        None
    """
    # os.makedirs(output_dir, exist_ok=True)
    # timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    # output_file = os.path.join(output_dir, f"parallel_pipeline_gemini_100_2.json")

    # Load queries from the input JSON file
    with open(input_file, 'r', encoding='utf-8') as f:
        data = json.load(f)

    # Build a list of (index, query) pairs when possible to preserve original IDs.
    queries_with_index = []
    if isinstance(data, list) and all(isinstance(x, dict) for x in data):
        # If the input is a list of dicts (e.g., output from parallel_pipeline), try to extract the
        # original index and canonicalized query from each item.
        for item in data:
            idx = item.get('index')
            query = None
            result_field = item.get('result') if isinstance(item.get('result'), dict) else None
            if result_field:
                query = result_field.get('canonicalized_query') or result_field.get('query') or result_field.get('canonical_query')
            if not query:
                query = item.get('canonicalized_query') or item.get('query') or item.get('question')
            if query is not None:
                queries_with_index.append((idx if idx is not None else None, query))
    else:
        # Fallback: extract queries from nested structure (returns list of query strings)
        print("[INFO] Starting query extraction...")
        flat_queries = extract_queries(data)
        print(f"[INFO] Total queries extracted: {len(flat_queries)}")
        queries_with_index = [(None, q) for q in flat_queries]

    if not queries_with_index:
        print("[WARNING] No valid queries found in the input file. Please check the JSON structure.")
        return

    results = []
    lock = threading.Lock()

    # Enhanced error handling for worker function
    def worker(pair):
        index, query = pair
        try:
            print(f"[INFO] Processing query at index")
            
            result = generate_table(query)
            print(f"[INFO] Successfully processed query at index {index}")
            return {"index": index, "query": query, "result": result}
        except Exception as e:
            print(f"[ERROR] Failed to process query at index {index}: {e}")
            return {"index": index, "query": query, "result": {"status": "error", "error": str(e)}}

    # Prepare iterable of pairs: if an item has None index, enumerate to assign a stable index
    prepared = []
    next_auto_idx = 0
    for idx, q in queries_with_index:
        if idx is None:
            idx = next_auto_idx
            next_auto_idx += 1
        prepared.append((idx, q))

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(worker, pair): pair[0] for pair in prepared}
        with tqdm(total=len(prepared), desc="Processing queries", unit="query") as pbar:
            for future in as_completed(futures):
                result = future.result()
                with lock:
                    results.append(result)
                    with open(output_file, 'w', encoding='utf-8') as f:
                        json.dump(results, f, ensure_ascii=False, indent=2)
                pbar.update(1)

    print(f"Processing complete. Results saved to {output_file}")

def extract_queries(data, path="root"):
    """
    Recursively extract 'canonicalized_query' values from nested dictionaries.

    Args:
        data (dict or list): The JSON data to search.
        path (str): The current path in the JSON structure (for debugging).

    Returns:
        list: A list of extracted queries.
    """
    queries = []

    if isinstance(data, dict):
        # print(data)
        print("\n")
        print("-----")
        for key, value in data.items():
            current_path = f"{path}.{key}"
            if key == 'canonicalized_query':
                print(f"[DEBUG] Found 'canonicalized_query' at {current_path}: {value}")
                queries.append(value)
            elif isinstance(value, (dict, list)):
                queries.extend(extract_queries(value, current_path))
    elif isinstance(data, list):
        for index, item in enumerate(data):
            current_path = f"{path}[{index}]"
            queries.extend(extract_queries(item, current_path))
    else:
        print(f"[DEBUG] Skipping unsupported data type at {path}: {type(data)}")

    return queries

if __name__ == "__main__":
    # Example usage
    input_file = "./output_parallel/parallel_pipeline_20251218_230302_query.json"
    output_file = "./output_parallel/parallel_pipeline_ground_truth_result.json"
    parallel_pipeline_ground_truth(input_file, output_file, max_workers=10)