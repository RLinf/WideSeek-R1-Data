"""
Orchestration script to run the three pipelines and produce a combined JSONL output.

It imports and calls (without editing those modules):
- `generate_query.parallel_pipeline_query.parallel_pipeline`
- `generate_table.parallel_pipeline_ground_truth.parallel_pipeline_ground_truth`
- `generate_unique_column.generate_unique_columns_parallel.generate_unique_columns_parallel`

Usage: run as a script or import `run_all` from this file.
"""
import os
import sys
import json
from pathlib import Path
from datetime import datetime
import time
import logging
from generate_query.parallel_pipeline_query import parallel_pipeline
from generate_ground_truth.generate_table.parallel_pipeline_ground_truth import parallel_pipeline_ground_truth
from generate_ground_truth.generate_unique_column.generate_unique_columns_parallel import generate_unique_columns_parallel
from check_result.compare_tables_parallel import process_comparison_parallel
from check_result.post_processing import post_process
from check_result.combine_and_write import combine_and_write

def run_all(hybrid_file: str,
            queries_output_dir: str,
            ground_output_dir: str,
            unique_output_dir: str,
            start: int,
            end: int,
            max_workers: int = 5):
    """Run the three pipelines in sequence and combine outputs into a JSONL file.

    The function will:
    1. Call `parallel_pipeline` to generate canonicalized queries (writes a timestamped file).
    2. Find the most recent `parallel_pipeline_` file in `queries_output_dir`.
    3. Call `parallel_pipeline_ground_truth` with that file (writes fixed-name output in its dir).
    4. Call `generate_unique_columns_parallel` with the queries file to generate unique columns.
    5. Merge the three outputs by `index` and write a JSONL file `combined_<ts>.jsonl` in `queries_output_dir`.
    """
    # Import the pipeline functions lazily so run.py doesn't fail to import if modules are missing

    os.makedirs(queries_output_dir, exist_ok=True)
    os.makedirs(ground_output_dir, exist_ok=True)
    os.makedirs(unique_output_dir, exist_ok=True)

    # create a timestamped subfolder under the provided output dir
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    ts_dir = os.path.join(queries_output_dir, ts)
    os.makedirs(ts_dir, exist_ok=True)
    # set up centralized logging to a file inside the timestamp folder
    def setup_logging(ts_dir: str):
        log_path = os.path.join(ts_dir, 'run.log')
        logger = logging.getLogger()
        logger.setLevel(logging.INFO)
        # remove existing handlers to avoid duplicate logs on repeated calls
        for h in list(logger.handlers):
            logger.removeHandler(h)
        fmt = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
        fh = logging.FileHandler(log_path, encoding='utf-8')
        fh.setFormatter(fmt)
        logger.addHandler(fh)
        # keep console output as well (to original stdout)
        ch = logging.StreamHandler(sys.__stdout__)
        ch.setFormatter(fmt)
        logger.addHandler(ch)

        # redirect print() / stdout / stderr into the logger
        class StdRedirector:
            def __init__(self, level: str):
                self.level = level
            def write(self, msg: str):
                if not msg:
                    return
                text = msg.rstrip('\n')
                if not text:
                    return
                if self.level == 'info':
                    logger.info(text)
                else:
                    logger.error(text)
            def flush(self):
                pass

        sys.stdout = StdRedirector('info')
        sys.stderr = StdRedirector('error')
        logger.info(f"Logging initialized. Log file: {log_path}")
        return log_path

    log_path = setup_logging(ts_dir)

    logging.info("[run] Starting query generation (parallel_pipeline)...")
    parallel_pipeline(hybrid_file, ts_dir, start, end, max_workers=max_workers)

    # give filesystem a moment to settle and locate the produced query file
    time.sleep(0.5)
    queries_file = None
    for f in Path(ts_dir).iterdir():
        if f.is_file() and f.name.startswith('parallel_pipeline_') and f.suffix == '.json':
            queries_file = str(f)
            break
    if not queries_file:
        raise FileNotFoundError(f"Could not find parallel pipeline output in {ts_dir}")
    # normalize name to fixed `query.json`
    query_fixed = os.path.join(ts_dir, 'query.json')
    try:
        os.replace(queries_file, query_fixed)
        queries_file = query_fixed
    except Exception:
        # fallback: keep detected path
        pass
    print(f"[run] Detected queries output: {queries_file}")

    print("[run] Generating ground truth (first pass)...")
    output_file_1 = os.path.join(ts_dir, 'ground_truth_1.json')
    parallel_pipeline_ground_truth(queries_file, output_file_1, max_workers=max_workers)

    print("[run] Generating ground truth (second pass)...")
    output_file_2 = os.path.join(ts_dir, 'ground_truth_2.json')
    parallel_pipeline_ground_truth(queries_file, output_file_2, max_workers=max_workers)

    # unique columns output path (fixed name inside timestamp folder)
    unique_out = os.path.join(ts_dir, 'unique_column.json')
    print("[run] Generating unique columns in parallel...")
    generate_unique_columns_parallel(queries_file, unique_out, max_workers=max_workers)
    print(f"[run] Unique columns output: {unique_out}")

    # Run table comparison between the two ground truth outputs and save comparison JSON

    # Load the three outputs (best-effort)
    print("[run] Loading results and combining...")        
    # Delegate to helper to combine and write outputs
    out_name = combine_and_write(ts_dir)

    try:
        compare_out = os.path.join(ts_dir, 'compare.json')
        print(f"[run] Comparing ground truth files and saving to {compare_out} ...")
        process_comparison_parallel(output_file_1, output_file_2, compare_out, max_workers=max_workers)
        print(f"[run] Comparison finished, saved to: {compare_out}")
    except Exception as e:
        print(f"[run] Comparison step failed: {e}")

    # Post-process: filter combined JSONL by compare results (match_rate > 0.9) and normalize unique_columns
    try:
        filtered_out = os.path.join(ts_dir, 'filtered_by_match_gt0.9.jsonl')
        print(f"[run] Post-processing: filtering combined JSONL by {compare_out} -> {filtered_out}")
        n_written = post_process(compare_out, out_name, filtered_out, threshold=0.9)
        print(f"[run] Post-processing complete: wrote {n_written} records to {filtered_out}")
    except Exception as e:
        print(f"[run] Post-processing step failed: {e}")

    
    return out_name


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Run full pipeline and combine outputs into JSONL')
    # parser.add_argument('--hybrid_file', required=True, help='Path to HybridQA file (train.json)')
    parser.add_argument('--start', type=int, default=50000) 
    parser.add_argument('--end', type=int, default=55000)
    parser.add_argument('--workers', type=int, default=1)
    parser.add_argument('--out_dir', default='./output')
    args = parser.parse_args()
    hybrid_file = "./HybridQA/released_data/train.json"
    run_all(hybrid_file,
            queries_output_dir=args.out_dir,
            ground_output_dir=args.out_dir,
            unique_output_dir=args.out_dir,
            start=args.start,
            end=args.end,
            max_workers=args.workers)

    # none_batch_api_5000
