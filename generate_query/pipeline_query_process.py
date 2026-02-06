"""
Pipeline for question -> intent -> query -> canonicalized query
"""
from generate_query.generate_intent import transform_question_to_intent
from generate_query.generate_query_hybrid import generate_query_from_intent
from generate_query.canonicalize_queries import canonicalize_single_query
from utils.get_hybridqa_data import extract_queries
from generate_query.remove_rank import remove_rank
import argparse
import sys
import json
import os
from datetime import datetime
from tqdm import tqdm

def pipeline_question_to_canonicalized_query(question: str):
    """
    Given a raw question, run through the full pipeline:
    1. transform_question_to_intent: question -> user_intent
    2. generate_query_from_intent: user_intent -> query_instruction
    3. canonicalize_single_query: query_instruction -> canonicalized_query
    Returns a dict with all intermediate results and status.
    """
    # Step 1: question -> user_intent
    print("Step 1: Transforming question to user intent...")
    user_intent, intent_usage, intent_success = transform_question_to_intent(question)
    if not intent_success or not user_intent:
        return {
            "status": "fail_intent",
            "user_intent": user_intent,
            "intent_usage": intent_usage
        }
    # Step 2: user_intent -> query_instruction
    print("Step 2: Generating query from user intent...")
    query_instruction, query_usage, query_success = generate_query_from_intent(user_intent)
    if not query_success or not query_instruction:
        return {
            "status": "fail_query",
            "user_intent": user_intent,
            "intent_usage": intent_usage,
            "query_instruction": query_instruction,
            "query_usage": query_usage
        }
    # Step 3: query_instruction -> canonicalized_query
    print("Step 3: Canonicalizing the query...")
    canonicalized_query, canon_error, canon_usage = canonicalize_single_query(query_instruction)
    if canon_error or not canonicalized_query:
        return {
            "status": "fail_canonicalize",
            "user_intent": user_intent,
            "intent_usage": intent_usage,
            "query_instruction": query_instruction,
            "query_usage": query_usage,
            "canonicalized_query": canonicalized_query,
            "canon_error": canon_error,
            "canon_usage": canon_usage
        }
    # Step 4: remove rank/sorting requirements
    print("Step 4: Removing rank/sorting requirements from query...")
    query_no_rank, rank_error, rank_usage = remove_rank(canonicalized_query)
    return {
        "status": "success",
        "user_intent": user_intent,
        "intent_usage": intent_usage,
        "query_instruction": query_instruction,
        "query_usage": query_usage,
        "canonicalized_query": canonicalized_query,
        "canon_usage": canon_usage,
        "query_no_rank": query_no_rank,
        "rank_error": rank_error,
        "rank_usage": rank_usage
    }


def load_query_from_hybridqa(file_path: str, start: int = 0, end: int = None):
    """Extract questions from a HybridQA JSON dataset using existing extractor.
    Returns a list of question strings (may be empty) or None on error.
    If `end` is None, a default window of start..start+100 is used; otherwise use start..end.
    """
    try:
        # if end is None:
        #     end = start + 100
        questions = extract_queries(file_path, start=start, end=end)
        return questions or []
    except Exception as e:
        print(f"Failed to load from HybridQA file: {e}")
        return None


if __name__ == "__main__":
    # Non-interactive batch run: fixed HybridQA file and fixed range (0..50)
    hybrid_file = "./HybridQA/released_data/train.json"
    start = 50
    end = 100

    questions = load_query_from_hybridqa(hybrid_file, index=start)
    if questions is None:
        print("No questions loaded; exiting.")
        sys.exit(1)

    batch = questions[:max(0, end - start)] if questions else []
    if not batch:
        print("No questions in the requested range; exiting.")
        sys.exit(1)

    out_dir = "./output_pipeline"
    os.makedirs(out_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    fname = f"pipeline_batch_{ts}.json"
    out_path = os.path.join(out_dir, fname)

    results = []
    for idx, q in enumerate(tqdm(batch, desc="Processing questions", unit="q"), start=start):
        tqdm.write(f"\nProcessing question index {idx}: {q}")
        res = pipeline_question_to_canonicalized_query(q)
        results.append({"index": idx, "question": q, "result": res})
        # Incremental save
        try:
            with open(out_path, 'w', encoding='utf-8') as f:
                json.dump(results, f, ensure_ascii=False, indent=2)
            tqdm.write(f"Saved progress to {out_path} (processed {len(results)} items)")
        except Exception as e:
            tqdm.write(f"Warning: failed to save progress after index {idx}: {e}")

    print(f"Batch processing complete. Final results saved to: {out_path}")
    sys.exit(0)
