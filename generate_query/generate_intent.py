"""
Generate HybridQA rewritten query commands
Generate user requirement statement based on original question, then construct query based on requirement
"""
import json
import os
import sys
import time
import logging
from datetime import datetime

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from utils.use_gemini import get_gemini_response
from system_prompt.system_prompt_generating_2018 import system_prompt_user_intent
from utils.get_hybridqa_data import extract_queries

import random

# Configure logging
log_dir = "./logs"
os.makedirs(log_dir, exist_ok=True)
log_filename = f"hybridqa_intent_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
log_path = os.path.join(log_dir, log_filename)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(log_path, encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)

PRICING = {
    "gemini-2.5-pro": {
        "input": 5.0,    # Free tier
        "output": 5.0,   # Free tier
    }
}

def calculate_cost(response, model="gemini-2.5-pro"):
    """Calculate API call cost"""
    pricing = PRICING.get(model, PRICING["gemini-2.5-pro"])
    # Get token usage from response (including best-effort fetch of thinking tokens)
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
    input_cost = (input_tokens / 1_000_000) * pricing['input']
    output_cost = (output_tokens / 1_000_000) * pricing['output']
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

def transform_question_to_intent(question: str, max_retries=5) -> tuple:
    """
    Convert specific question to user requirement statement (with retry mechanism)
    
    Args:
        question: Original specific question
        max_retries: Maximum number of retries, default is 2
        
    Returns:
        tuple: (Converted requirement statement, usage statistics dictionary, success status)
    """
    # Fill question into system prompt placeholder
    user_prompt = system_prompt_user_intent.replace("[USER_QUESTION]", question)
    
    # Retry mechanism

    for attempt in range(max_retries + 1):
        try:
            logging.info(f"Attempting API call ({attempt + 1}/{max_retries + 1})")
            # Call Gemini to generate requirement statement
            result_text, response = get_gemini_response(
                user_prompt=user_prompt,
                system_prompt="You are a professional user needs analysis assistant."
            )
            # Calculate usage and cost
            usage_stats = calculate_cost(response)
            logging.info(f"API call successful")
            intent = result_text.strip()

            row_count = random.randint(10, 30)

            intent = f"{intent} target row count: {row_count}"
            
            return intent, usage_stats, True
        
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


def load_user_queries(file_path: str) -> list:
    """
    Load user queries from saved file
    
    Args:
        file_path: Path to saved JSON file
        
    Returns:
        user_queries: List of user query strings
    """
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        # Extract all successful user_intent
        user_queries = []
        for result in data.get("results", []):
            if result.get("status") == "success" and result.get("user_intent"):
                user_queries.append(result["user_intent"])
        
        logging.info(f"Successfully loaded {len(user_queries)} user queries")
        return user_queries
        
    except FileNotFoundError:
        logging.error(f"File not found: {file_path}")
        return []
    except Exception as e:
        logging.error(f"Failed to load file: {str(e)}")
        return []


def generate_and_save_user_queries(input_path: str, start: int = 10, end: int = 20, 
                                   output_dir: str = None) -> tuple:
    """
    Generate user queries and save to file
    
    Args:
        input_path: Path to HybridQA data file
        start: Start index
        end: End index
        output_dir: Output directory, defaults to None (use default directory)
        
    Returns:
        tuple: (user_queries list, path to saved file)
    """
    logging.info("=" * 80)
    logging.info("Starting HybridQA Intent Generation Task")
    logging.info("=" * 80)
    logging.info(f"Log file: {log_path}")
    logging.info("Loading HybridQA data...")
    
    # Extract questions
    questions = extract_queries(input_path, start=start, end=end)
    
    if not questions:
        logging.error("Failed to extract questions, please check file path and format.")
        return [], None
    
    logging.info(f"Successfully extracted {len(questions)} questions")
    logging.info("=" * 80)
    logging.info("Starting user requirement statement generation")
    logging.info("=" * 80)
    
    # Cumulative usage statistics
    total_stats = {
        "total_input_tokens": 0,
        "total_output_tokens": 0,
        "total_cost_usd": 0.0,
        "num_queries": 0,
        "num_failed": 0
    }
    
    # Save all results
    all_results = []
    user_queries = []
    
    for i, q_data in enumerate(questions, 1):
        logging.info(f"\n{'='*60}")
        logging.info(f"[{i}/{len(questions)}] Question ID: {i}")
        logging.info(f"Original Question: {q_data}")
        
        # Convert to user requirement (with retry mechanism)
        intent, usage_stats, success = transform_question_to_intent(q_data, max_retries=2)
        
        if not success:
            logging.error(f"Question {i} failed, skipping and proceeding to next")
            total_stats["num_failed"] += 1
            
            # Save record even if failed
            result_data = {
                "question_id": i,
                "original_question": q_data,
                "user_intent": None,
                "status": "failed",
                "generated_at": datetime.now().isoformat(),
                "usage": None
            }
            all_results.append(result_data)
            continue
        
        logging.info(f"Generated user requirement statement:")
        logging.info("=" * 50)
        logging.info(intent)
        logging.info("=" * 50)
        
        logging.info(f"📊 Usage: Input {usage_stats['input_tokens']} tokens, Output {usage_stats['output_tokens']} tokens")
        logging.info(f"💰 Cost: ${usage_stats['total_cost_usd']:.6f}")
        
        # Cumulative stats
        total_stats["total_input_tokens"] += usage_stats["input_tokens"]
        total_stats["total_output_tokens"] += usage_stats["output_tokens"]
        total_stats["total_cost_usd"] += usage_stats["total_cost_usd"]
        total_stats["num_queries"] += 1
        
        # Add to user_queries list
        user_queries.append(intent)
        
        # Save results
        result_data = {
            "question_id": i,
            "original_question": q_data,
            "user_intent": intent,
            "status": "success",
            "generated_at": datetime.now().isoformat(),
            "usage": usage_stats
        }
        
        all_results.append(result_data)
    
    # Save all results to a file
    if output_dir is None:
        output_dir = "./output"
    os.makedirs(output_dir, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_filename = f"hybridqa_intents_{timestamp}.json"
    output_path = os.path.join(output_dir, output_filename)
    
    output_data = {
        "results": all_results,
        "summary": total_stats,
        "generated_at": datetime.now().isoformat()
    }
    
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)
    
    logging.info("\n" + "=" * 80)
    logging.info("Total Statistics")
    logging.info("=" * 80)
    logging.info(f"Total questions: {len(questions)}")
    logging.info(f"Successfully processed: {total_stats['num_queries']}")
    logging.info(f"Failed: {total_stats['num_failed']}")
    logging.info(f"Total input tokens: {total_stats['total_input_tokens']}")
    logging.info(f"Total output tokens: {total_stats['total_output_tokens']}")
    logging.info(f"Total cost: ${total_stats['total_cost_usd']:.6f}")
    logging.info(f"\nAll results saved to: {output_path}")
    logging.info(f"Log file: {log_path}")
    logging.info("=" * 80)
    logging.info("Task completed")
    logging.info("=" * 80)
    
    return user_queries, output_path


if __name__ == "__main__":
    input_path = "./HybridQA/released_data/train.json"
    
    # Call function to generate and save user queries
    user_queries, saved_file = generate_and_save_user_queries(
        input_path=input_path, 
        start=10, 
        end=40
    )
    
    # Print returned user_queries list

    print("\n" + "=" * 80)
    print("Returned user_queries array:")
    print("=" * 80)
    for i, query in enumerate(user_queries, 1):
        print(f"{i}. {query}")
    
    print("\n" + "=" * 80)
    print(f"You can use the following code to load from file:")
    print(f"user_queries = load_user_queries('{saved_file}')")
    print("=" * 80)
