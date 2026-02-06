import json
import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm
from utils.use_gemini import get_gemini_response
from system_prompt.system_prompt_unique_columns import system_prompt_unique_columns
import threading

def generate_unique_columns_parallel(input_file: str, output_file: str, max_workers: int = 8):
    """
    Process queries from a JSON file and generate unique columns using Gemini API in parallel.

    Args:
        input_file (str): Path to the input JSON file.
        output_file (str): Path to save the results.
        max_workers (int): Number of parallel workers.

    Returns:
        None
    """
    input_path = Path(input_file)
    output_path = Path(output_file)

    print(f"Reading input file: {input_path.name}")
    with open(input_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError("Input file must contain a list of items!")

    results = []
    lock = threading.Lock()

    def process_item(item):
        index = item.get("index")
        result = item.get("result", {})
        query = result.get("canonicalized_query")

        if not query:
            print(f"[WARNING] Skipping item with index {index}: Missing query.")
            return {"index": index, "query": query, "error": "Missing query"}

        retry_attempts = 6
        for attempt in range(1, retry_attempts + 1):
            try:
                # Call Gemini API with the query and system prompt
                result_text, response = get_gemini_response(
                    user_prompt=query,
                    system_prompt=system_prompt_unique_columns
                )

                # Parse the result
                return {
                    "index": index,
                    "query": query,
                    "unique_columns": result_text.strip(),
                    "usage": {
                        "input_tokens": getattr(response.usage_metadata, 'prompt_token_count', 0) or getattr(response.usage_metadata, 'input_tokens', 0),
                        "output_tokens": getattr(response.usage_metadata, 'candidates_token_count', 0) or getattr(response.usage_metadata, 'completion_tokens', 0) or getattr(response.usage_metadata, 'output_tokens', 0),
                        "thinking_tokens": sum(int(getattr(response.usage_metadata, n, 0) or 0) for n in ['thinking_token_count', 'thinking_tokens', 'thought_token_count', 'thoughts_token_count']),
                        "total_tokens": getattr(response.usage_metadata, 'total_token_count', 0) or getattr(response.usage_metadata, 'total_tokens', 0)
                    }
                }

            except Exception as e:
                print(f"[ERROR] Attempt {attempt} failed for index {index}: {e}")
                if attempt == retry_attempts:
                    return {"index": index, "query": query, "error": str(e)}

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_item = {executor.submit(process_item, item): item for item in data}
        with tqdm(total=len(data), desc="Processing", unit="query") as pbar:
            for future in as_completed(future_to_item):
                result = future.result()
                with lock:
                    results.append(result)
                    # Save results incrementally
                    with open(output_path, 'w', encoding='utf-8') as out_f:
                        json.dump(results, out_f, ensure_ascii=False, indent=2)
                pbar.update(1)

    print(f"Processing complete. Results saved to {output_path}")

if __name__ == "__main__":
    import sys

    if len(sys.argv) > 2:
        input_file = sys.argv[1]
        output_file = sys.argv[2]
        max_workers = int(sys.argv[3]) if len(sys.argv) > 3 else 8
        generate_unique_columns_parallel(input_file, output_file, max_workers)
    else:
        print("Usage: python generate_unique_columns_parallel.py <input_file> <output_file> [max_workers]")