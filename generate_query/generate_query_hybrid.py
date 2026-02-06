"""
Generate test query commands for evaluating the WebSearch model
Generate structured queries based on HybridQA user_intent
"""
import json
import os
import sys
import time
import logging
from datetime import datetime
import argparse
# Add parent directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from utils.use_gemini import get_gemini_response
from system_prompt.system_prompt_generating_2018 import QUERY_PROMPT_ENGLISH_WIKI # as QUERY_PROMPT_ENGLISH
from generate_intent import load_user_queries

# Configure logging
log_dir = "./logs"
os.makedirs(log_dir, exist_ok=True)
log_filename = f"hybridqa_queries_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
log_path = os.path.join(log_dir, log_filename)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(log_path, encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)

# Gemini pricing (USD per 1M tokens)
PRICING = {
    "gemini-2.5-pro": {
        "input": 5.0,
        "output": 5.0,
    }
}

def calculate_cost(response, model="gemini-2.5-pro"):
    """Calculate API call cost"""
    pricing = PRICING.get(model, PRICING["gemini-2.5-pro"])
    # Get token usage from response (including best-effort fetch of thinking/reasoning tokens)
    input_tokens = 0
    output_tokens = 0
    thinking_tokens = 0
    total_tokens = 0

    if hasattr(response, 'usage_metadata'):
        um = response.usage_metadata
        input_tokens = getattr(um, 'prompt_token_count', 0) or getattr(um, 'input_tokens', 0)
        output_tokens = getattr(um, 'candidates_token_count', 0) or getattr(um, 'completion_tokens', 0) or getattr(um, 'output_tokens', 0)
        total_tokens = getattr(um, 'total_token_count', 0) or getattr(um, 'total_tokens', 0)
        # Check for multiple possible thinking field names
        thinking_fields = ['thinking_token_count', 'thinking_tokens', 'thought_token_count', 'thoughts_token_count', 'thought_token_counts']
        for name in thinking_fields:
            val = getattr(um, name, None)
            if val:
                try:
                    thinking_tokens += int(val)
                except Exception:
                    pass

    input_cost = (input_tokens / 1_000_000) * pricing['input']
    output_cost = (output_tokens / 1_000_000) * pricing['output']
    # Use thinking rate if provided in pricing table, else estimate using input rate
    thinking_rate = pricing.get('thinking', pricing.get('input', pricing['input']))
    thinking_cost = (thinking_tokens / 1_000_000) * thinking_rate

    return {
        'input_tokens': input_tokens,
        'output_tokens': output_tokens,
        'thinking_tokens': thinking_tokens,
        'total_tokens': total_tokens,
        'input_cost_usd': input_cost,
        'output_cost_usd': output_cost,
        'thinking_cost_usd': thinking_cost,
        'total_cost_usd': input_cost + output_cost + thinking_cost
    }

def generate_query_from_intent(user_intent: str, max_retries=5) -> tuple:
    """
    Generate structured query commands based on user intent (with retry mechanism)
    
    Args:
        user_intent: User intent/requirement statement
        max_retries: Maximum number of retries, default is 2
        
    Returns:
        tuple: (Generated query command, usage statistics dictionary, success status)
    """
    # Build user prompt
    user_prompt = f"Please generate a structured test query command based on the following user requirement:\n\n{user_intent}"
    
    # Retry mechanism
    for attempt in range(max_retries + 1):
        try:
            logging.info(f"Attempting API call ({attempt + 1}/{max_retries + 1})")
            
            # Call Gemini to generate query command
            result_text, response = get_gemini_response(
                user_prompt=user_prompt,
                system_prompt=QUERY_PROMPT_ENGLISH_WIKI
            )
            
            # Calculate usage and cost
            usage_stats = calculate_cost(response)
            
            logging.info(f"API call successful")
            return result_text.strip(), usage_stats, True
            
        except Exception as e:
            logging.warning(f"API call failed ({attempt + 1}/{max_retries + 1}): {str(e)}")
            
            if attempt < max_retries:
                wait_time = (attempt + 1) * 2  # Exponential backoff: 2s, 4s
                logging.info(f"Waiting {wait_time} seconds before retrying...")
                time.sleep(wait_time)
            else:
                logging.error(f"API call failed, maximum retries reached")
                return None, None, False
    
    return None, None, False

def generate_queries_from_intents(input_file):
    """
    Batch generate structured query commands from HybridQA user_intent and save in real-time.
    Args:
        input_file: Path to user intent JSON file
    Returns:
        output_path: Path to the saved JSON file
    """
    logging.info("=" * 80)
    logging.info("Starting query generation from HybridQA Intent")
    logging.info("=" * 80)
    log_dir = "./logs"
    os.makedirs(log_dir, exist_ok=True)
    log_filename = f"hybridqa_queries_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    log_path = os.path.join(log_dir, log_filename)
    logging.info(f"Log file: {log_path}")

    # Load user_intent from JSON file
    intent_file = input_file
    logging.info(f"Loading user intent file: {intent_file}")
    user_queries = load_user_queries(intent_file)
    if not user_queries:
        logging.error("Failed to load user queries, please check the file path.")
        return None
    logging.info(f"Successfully loaded {len(user_queries)} user intents")
    logging.info("=" * 80)
    logging.info("Starting query generation")
    logging.info("=" * 80)

    # Cumulative usage statistics
    total_stats = {
        "total_input_tokens": 0,
        "total_output_tokens": 0,
        "total_cost_usd": 0.0,
        "num_queries": 0,
        "num_failed": 0
    }
    all_results = []
    # Pre-define save path
    output_dir = "./output30"
    os.makedirs(output_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_filename = f"hybridqa_queries30_{timestamp}.json"
    output_path = os.path.join(output_dir, output_filename)

    for i, user_intent in enumerate(user_queries, 1):
        logging.info(f"\n{'='*60}")
        logging.info(f"[{i}/{len(user_queries)}] User Intent:")
        logging.info(user_intent)
        query, usage_stats, success = generate_query_from_intent(user_intent, max_retries=2)
        if not success:
            logging.error(f"Intent {i} failed, skipping and proceeding to next")
            total_stats["num_failed"] += 1
            result_data = {
                "query_id": i,
                "user_intent": user_intent,
                "query": None,
                "status": "failed",
                "generated_at": datetime.now().isoformat(),
                "usage": None
            }
            all_results.append(result_data)
        else:
            logging.info(f"\nGenerated query command:")
            logging.info("=" * 50)
            logging.info(query)
            logging.info("=" * 50)
            logging.info(f"\n📊 Usage: Input {usage_stats['input_tokens']} tokens, Output {usage_stats['output_tokens']} tokens")
            logging.info(f"💰 Cost: ${usage_stats['total_cost_usd']:.6f}")
            total_stats["total_input_tokens"] += usage_stats["input_tokens"]
            total_stats["total_output_tokens"] += usage_stats["output_tokens"]
            total_stats["total_cost_usd"] += usage_stats["total_cost_usd"]
            total_stats["num_queries"] += 1
            result_data = {
                "query_id": i,
                "user_intent": user_intent,
                "query": query,
                "status": "success",
                "generated_at": datetime.now().isoformat(),
                "usage": usage_stats
            }
            all_results.append(result_data)
        # Save in real-time
        output_data = {
            "results": all_results,
            "summary": total_stats,
            "source_file": intent_file,
            "generated_at": datetime.now().isoformat()
        }
        try:
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(output_data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logging.error(f"Failed to save progress: {e}")
    logging.info("\n" + "=" * 80)
    logging.info("Total Statistics")
    logging.info("=" * 80)
    logging.info(f"Total intents: {len(user_queries)}")
    logging.info(f"Successfully generated: {total_stats['num_queries']}")
    logging.info(f"Failed: {total_stats['num_failed']}")
    logging.info(f"Total input tokens: {total_stats['total_input_tokens']}")
    logging.info(f"Total output tokens: {total_stats['total_output_tokens']}")
    logging.info(f"Total cost: ${total_stats['total_cost_usd']:.6f}")
    logging.info(f"\nAll results saved to: {output_path}")
    logging.info(f"Log file: {log_path}")
    logging.info("=" * 80)
    logging.info("Task completed")
    logging.info("=" * 80)
    return output_path

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate queries from HybridQA intents")
    parser.add_argument("input_file", help="Path to the input intent JSON file")
    args = parser.parse_args()
    generate_queries_from_intents(args.input_file)

