import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from tqdm import tqdm

# Add the current directory to sys.path to allow imports
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from utils.use_gemini import get_gemini_response
from system_prompt.system_prompt_unique_prompt_2018 import system_prompt_unique_prompt

# Pricing for token cost estimation (USD per 1M tokens)
PRICING = {
    "gemini-2.5-pro": {"input": 5.0, "output": 5.0},
    "gemini-3.0-pro": {"input": 5.0, "output": 5.0}
}


def calculate_cost(response, model="gemini-2.5-pro"):
    """Estimate token usage and cost from Gemini response object.
    Returns a dict with input_tokens, output_tokens and costs.
    """
    pricing = PRICING.get(model, PRICING["gemini-2.5-pro"])
    input_tokens = 0
    output_tokens = 0
    thinking_tokens = 0
    total_tokens = 0
    if hasattr(response, 'usage_metadata'):
        um = response.usage_metadata
        input_tokens = getattr(um, 'prompt_token_count', 0) or getattr(um, 'input_tokens', 0)
        output_tokens = getattr(um, 'candidates_token_count', 0) or getattr(um, 'completion_tokens', 0) or getattr(um, 'output_tokens', 0)
        total_tokens = getattr(um, 'total_token_count', 0) or getattr(um, 'total_tokens', 0)
        for name in ['thinking_token_count', 'thinking_tokens', 'thought_token_count', 'thoughts_token_count']:
            val = getattr(um, name, None)
            if val:
                try:
                    thinking_tokens += int(val)
                except Exception:
                    pass
    input_cost = (input_tokens / 1_000_000) * pricing["input"]
    output_cost = (output_tokens / 1_000_000) * pricing["output"]
    thinking_rate = pricing.get('thinking', pricing.get('input', pricing['input']))
    thinking_cost = (thinking_tokens / 1_000_000) * thinking_rate
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "thinking_tokens": thinking_tokens,
        "total_tokens": total_tokens,
        "input_cost_usd": input_cost,
        "output_cost_usd": output_cost,
        "thinking_cost_usd": thinking_cost,
        "total_cost_usd": input_cost + output_cost + thinking_cost
    }

def canonicalize_single_query(original_query, max_retries=6, retry_delay=2, model="gemini-2.5-pro"):
    """
    Canonicalize a single query using Gemini, with retries.
    Returns (modified_query, error, usage_stats) where error is None if success.
    """
    for attempt in range(max_retries):
        try:
            modified_query, response = get_gemini_response(
                user_prompt=original_query,
                system_prompt=system_prompt_unique_prompt,
                model=model
            )
            usage_stats = calculate_cost(response, model=model)
            modified_query = modified_query.strip()
            if modified_query.startswith("```"):
                lines = modified_query.splitlines()
                if lines[0].startswith("```"):
                    lines = lines[1:]
                if lines and lines[-1].startswith("```"):
                    lines = lines[:-1]
                modified_query = "\n".join(lines).strip()
            return modified_query, None, usage_stats
        except Exception as e:
            if attempt < max_retries - 1:
                time.sleep(retry_delay)
                retry_delay *= 2
            else:
                return None, str(e), None

def process_queries(input_file: str, output_dir: str = "output"):
    """
    Reads queries from a JSON file, canonicalizes them using Gemini,
    and saves the results to a new JSON file.
    """
    input_path = Path(input_file)
    if not input_path.exists():
        print(f"Error: Input file '{input_file}' not found.")
        return

    print(f"Reading input file: {input_file}")
    with open(input_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    # Flexible input processing to handle various JSON structures
    queries = []
    raw_list = []

    if isinstance(data, list):
        raw_list = data
    elif isinstance(data, dict):
        # Check for common wrapper keys
        if "results" in data and isinstance(data["results"], list):
            raw_list = data["results"]
        elif "queries" in data and isinstance(data["queries"], list):
            raw_list = data["queries"]
        elif "data" in data and isinstance(data["data"], list):
            raw_list = data["data"]
        else:
            # Treat single dict as one item
            raw_list = [data]
    
    # Extract queries
    for item in raw_list:
        if isinstance(item, dict) and "query" in item:
            queries.append(item)
        elif isinstance(item, str):
            queries.append({"query": item})
            
    if not queries:
        print("Error: No valid queries found. Input should be a list of objects with a 'query' key, or a list of strings.")
        return

    results = []
    print(f"Processing {len(queries)} queries...")

    # Ensure output directory exists and prepare output file BEFORE processing
    output_path = Path(os.path.dirname(os.path.abspath(__file__))) / output_dir
    output_path.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_filename = f"output_query_{timestamp}.json"
    output_file = output_path / output_filename

    print(f"Incremental saving to {output_file}")

    for i, item in tqdm(enumerate(queries), total=len(queries)):
        original_query = item.get("query", "")
        if not original_query:
            continue
        modified_query, error, usage = canonicalize_single_query(original_query)
        if error is None:
            results.append({
                "original_query": original_query,
                "modified_query": modified_query,
                "usage": usage,
                "original_data": item
            })
        else:
            results.append({
                "original_query": original_query,
                "error": error,
                "original_data": item
            })
            print(f"Failed to process query {i}: {error}")

        # Incremental save after each query
        try:
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(results, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Warning: failed to save progress after query {i}: {e}")

    print("Done.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python canonicalize_queries.py <input_json_file>")
    else:
        process_queries(sys.argv[1])
