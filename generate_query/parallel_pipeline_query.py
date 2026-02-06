import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm
from datetime import datetime
from generate_query.pipeline_query_process import pipeline_question_to_canonicalized_query, load_query_from_hybridqa
import threading

def parallel_pipeline(hybrid_file, output_dir, start, end, max_workers=8):
    """
    Run the pipeline_question_to_canonicalized_query in parallel for a fixed range of questions.

    Args:
        hybrid_file (str): Path to the HybridQA dataset file.
        output_dir (str): Directory to save the results.
        start (int): Start index of questions to process.
        end (int): End index of questions to process.
        max_workers (int): Number of parallel workers.

    Returns:
        None
    """
    os.makedirs(output_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_file = os.path.join(output_dir, f"parallel_pipeline_{timestamp}.json")

    # Load questions from the dataset (use requested start/end range)
    questions = load_query_from_hybridqa(hybrid_file, start=start, end=end)
    if not questions:
        print("No questions loaded; exiting.")
        return

    batch = questions[:max(0, end - start)]
    if not batch:
        print("No questions in the requested range; exiting.")
        return

    results = []
    lock = threading.Lock()

    def worker(question, index):
        try:
            result = pipeline_question_to_canonicalized_query(question)
            return {"index": index, "question": question, "result": result}
        except Exception as e:
            return {"index": index, "question": question, "result": {"status": "error", "error": str(e)}}

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_index = {executor.submit(worker, question, idx): idx for idx, question in enumerate(batch, start=start)}
        with tqdm(total=len(batch), desc="Processing", unit="question") as pbar:
            for future in as_completed(future_to_index):
                try:
                    result = future.result()
                except Exception as e:
                    result = {"index": future_to_index[future], "question": None, "result": {"status": "error", "error": str(e)}}

                with lock:
                    results.append(result)
                    with open(output_file, 'w', encoding='utf-8') as f:
                        json.dump(results, f, ensure_ascii=False, indent=2)

                pbar.update(1)

    print(f"Processing complete. Results saved to {output_file}")

if __name__ == "__main__":
    # Example usage
    hybrid_file = "./HybridQA/released_data/train.json"
    output_directory = "./output_parallel"
    parallel_pipeline(hybrid_file, output_directory, start=50, end=150, max_workers=5)