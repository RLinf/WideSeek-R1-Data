import json
import os
from pathlib import Path
from utils.use_gemini import get_gemini_response
from system_prompt.system_prompt_unique_columns import system_prompt_unique_columns

def generate_unique_columns(input_file: str, output_file: str):
    """
    Process queries from a JSON file and generate unique columns using Gemini API.

    Args:
        input_file (str): Path to the input JSON file.
        output_file (str): Path to save the results.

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

    for item in data:
        index = item.get("index")
        result = item.get("result", {})
        query = result.get("canonicalized_query")

        if not query:
            print(f"[WARNING] Skipping item with index {index}: Missing query.")
            continue

        print(f"[INFO] Processing index {index}: {query[:50]}...")

        retry_attempts = 6
        for attempt in range(1, retry_attempts + 1):
            try:
                # Call Gemini API with the query and system prompt
                result_text, response = get_gemini_response(
                    user_prompt=query,
                    system_prompt=system_prompt_unique_columns
                )

                # Parse the result and append to results
                entry = {
                    "index": index,
                    "query": query,
                    "unique_columns": result_text.strip(),
                    "usage": {
                        "input_tokens": getattr(response.usage_metadata, 'prompt_token_count', 0),
                        "output_tokens": getattr(response.usage_metadata, 'candidates_token_count', 0),
                        "total_tokens": getattr(response.usage_metadata, 'total_token_count', 0)
                    }
                }
                results.append(entry)

                # Save results incrementally
                with open(output_path, 'w', encoding='utf-8') as out_f:
                    json.dump(results, out_f, ensure_ascii=False, indent=2)

                break  # Exit retry loop on success

            except Exception as e:
                print(f"[ERROR] Attempt {attempt} failed for index {index}: {e}")
                if attempt == retry_attempts:
                    entry = {
                        "index": index,
                        "query": query,
                        "error": str(e)
                    }
                    results.append(entry)

                    # Save results incrementally even on final failure
                    with open(output_path, 'w', encoding='utf-8') as out_f:
                        json.dump(results, out_f, ensure_ascii=False, indent=2)

    print(f"Processing complete. Results saved to {output_path}")

if __name__ == "__main__":
    import sys

    if len(sys.argv) > 2:
        input_file = sys.argv[1]
        output_file = sys.argv[2]
        generate_unique_columns(input_file, output_file)
    else:
        print("Usage: python generate_unique_columns.py <input_file> <output_file>")