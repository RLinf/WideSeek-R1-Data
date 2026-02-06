
import os
import json
import time
import random
from pathlib import Path
from datetime import datetime
from system_prompt.system_prompt_table_generation_2018 import system_prompt_table_generation
from utils.use_gemini import get_gemini_response


def generate_table(query: str, max_retries: int = 6) -> dict:
    """
    Generate table using Gemini, including retry mechanism
    
    Args:
        query: The query string to process
        max_retries: Maximum number of retries
    
    Returns:
        dict: Used to generate result and original response dictionary
    """
    last_error = None
    
    for attempt in range(max_retries):
        try:
            print("*#*")
            
            # print(query)
            # print(system_prompt_table_generation)
            result_text, response = get_gemini_response(
                user_prompt=query,
                system_prompt=system_prompt_table_generation
            )
            # result_text, response = get_gemini_response(
            #     user_prompt="Who won the Super Bowl in 2024?", 
            #     system_prompt="You are a helpful assistant."
            # )
            print("***")
            print(result_text)
            print("#*#")
            # Extract token usage information (including best-effort capture for thinking)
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
            
            return {
                "generated_table": result_text,
                "usage": usage_metadata
            }
        
        except Exception as e:
            last_error = e
            print(f"    Attempt {attempt + 1}/{max_retries} failed: {str(e)}")
            if attempt < max_retries - 1:
                # Exponential backoff strategy: 2, 4, 8, 16... seconds + random jitter
                wait_time = (2 ** attempt) * 2 + random.uniform(0, 1)
                print(f"    Retrying in {wait_time:.2f} seconds...")
                time.sleep(wait_time)
    
    return {
        "generated_table": "",
        "error": f"Failed after {max_retries} attempts. Last error: {str(last_error)}",
        "usage": None
    }

def process_input(input_path_str: str, output_file: str = None):
    """
    Read JSON from file or directory, generate table and save result to log
    
    Args:
        input_path_str: Input file or directory path
        output_file: Output file path (optional)
    """
    input_path = Path(input_path_str)
    results = []
    json_files = []
    
    if input_path.is_file():
        json_files = [input_path]
    elif input_path.is_dir():
        json_files = list(input_path.glob("*.json"))
    
    total_files = len(json_files)
    print(f"Found {total_files} JSON files, starting process...\n")

    # Prepare output file (for incremental saving of each generated response)
    if output_file:
        output_path = Path(output_file)
    else:
        logs_dir = Path(__file__).parent / "logs"
        logs_dir.mkdir(exist_ok=True)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_path = logs_dir / f"table_generation_log_{timestamp}.json"

    # Initialize output file (ensure file exists and includes basic structure)
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump({"generated_at": datetime.now().isoformat(), "total_processed": 0, "results": []}, f, ensure_ascii=False, indent=2)
    
    for idx, json_file in enumerate(json_files, 1):
        try:
            # Read JSON file
            with open(json_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # Determine items to process
            items_to_process = []
            if isinstance(data, list):
                items_to_process = data
            elif isinstance(data, dict):
                if "results" in data and isinstance(data["results"], list):
                    items_to_process = data["results"]
                elif "query" in data:
                    items_to_process = [data]
            
            if not items_to_process:
                print(f"[{idx}/{total_files}] {json_file.name}: Skipped (no valid query content)")
                continue

            print(f"[{idx}/{total_files}] Processing: {json_file.name} (contains {len(items_to_process)} queries)")
            
            for item_idx, item in enumerate(items_to_process, 1):
                if not isinstance(item, dict):
                    continue

                # Prioritize using modified_query, if not exists then use query
                query = item.get("modified_query")
                if not query:
                    query = item.get("query", "")
                
                if not query: 
                    continue
                
                print(f"  - Generating table {item_idx}/{len(items_to_process)}...")
                generation_result = generate_table(query)
                
                # Save result
                result_entry = {
                    "file": json_file.name,
                    "topic": item.get("topic", ""),
                    "query": query,
                    "generated_table": generation_result["generated_table"],
                    "usage": generation_result["usage"],
                    "source": item.get("source", ""),
                    "entities": item.get("entities", [])
                }
                
                # Record error information if any
                if "error" in generation_result:
                    result_entry["error"] = generation_result["error"]
                    print(f"    Error: {generation_result['error']}")
                else:
                    print(f"    Generation successful ({len(generation_result['generated_table'])} chars)")

                results.append(result_entry)
                # Incremental save: write to file after generating each response (overwrite, including accumulated results)
                try:
                    output_data = {
                        "generated_at": datetime.now().isoformat(),
                        "total_processed": len(results),
                        "results": results
                    }
                    with open(output_path, 'w', encoding='utf-8') as f:
                        json.dump(output_data, f, ensure_ascii=False, indent=2)
                except Exception as e:
                    print(f"    Cannot save incrementally to {output_path}: {e}")
            print()
            
        except Exception as e:
            print(f"[{idx}/{total_files}] {json_file.name}: Error - {str(e)}\n")
            continue
    
    # Final write to ensure time and stats consistency (file was incrementally written at each step, writing again here to refresh meta info)
    output_data = {
        "generated_at": datetime.now().isoformat(),
        "total_processed": len(results),
        "results": results
    }

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)

    print(f"\n{'='*60}")
    print(f"Processing completed!")
    print(f"Total processed: {output_data['total_processed']}")
    print(f"Log saved to: {output_path}")
    print(f"{'='*60}")

if __name__ == "__main__":
    # Example usage
    import sys
    
    if len(sys.argv) > 1:
        # Command line arguments: python generate_tables.py <input_path> [output_file]
        input_path = sys.argv[1]
        output_file = sys.argv[2] if len(sys.argv) > 2 else None
        process_input(input_path, output_file)
    else:
        # Default process output directory
        current_dir = Path(__file__).parent
        input_path = current_dir / "output"
        process_input(str(input_path))
### python generate_tables.py <input_path> [output_path] ###