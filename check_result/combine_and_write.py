
import os
import json
from datetime import datetime


def load_json(path: str):
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def write_jsonl(records, out_path: str):
    with open(out_path, 'w', encoding='utf-8') as fo:
        for rec in records:
            fo.write(json.dumps(rec, ensure_ascii=False) + '\n')

# Normalize lists: some modules write list of objects; if file contains dict with 'results', use that
def normalize(obj):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        if 'results' in obj and isinstance(obj['results'], list):
            return obj['results']
        # If top-level is a dict mapping index->entry, convert
        # fallback: wrap dict
        return [obj]
    return []


def combine_and_write(ts_dir: str):
    """Load pipeline, ground truth and unique outputs from `ts_dir`, combine by index,
    write a combined JSONL file and return its path.
    """
    print("[run] Loading results and combining...")
    queries_data = []
    ground_data = []
    unique_data = []
    try:
        queries_data = load_json(os.path.join(ts_dir, 'query.json'))
    except Exception as e:
        print(f"[run] Failed to load queries file {os.path.join(ts_dir, 'query.json')}: {e}")
    try:
        g1 = load_json(os.path.join(ts_dir, 'ground_truth_1.json')) if os.path.exists(os.path.join(ts_dir, 'ground_truth_1.json')) else []
        # keep previous behaviour of using only g1
        ground_data = g1
    except Exception as e:
        print(f"[run] Failed to load ground truth files in {ts_dir}: {e}")
    try:
        unique_out = os.path.join(ts_dir, 'unique_column.json')
        unique_data = load_json(unique_out) if os.path.exists(unique_out) else []
    except Exception as e:
        print(f"[run] Failed to load unique columns file {unique_out}: {e}")

    queries_list = normalize(queries_data)
    ground_list = normalize(ground_data)
    unique_list = normalize(unique_data)

    # Build index maps
    idx_map = {}
    def add_to_map(lst, key):
        for item in lst:
            try:
                idx = item.get('index') if isinstance(item, dict) else None
            except Exception:
                idx = None
            if idx is None:
                if isinstance(item, dict) and 'query_id' in item:
                    idx = item['query_id']
            if idx is None:
                continue
            entry = idx_map.setdefault(idx, {})
            entry[key] = item

    add_to_map(queries_list, 'pipeline')
    add_to_map(ground_list, 'ground')
    add_to_map(unique_list, 'unique')

    combined = []
    for idx, parts in sorted(idx_map.items()):
        pipeline = parts.get('pipeline') if isinstance(parts.get('pipeline'), dict) else {}
        canonical = None
        if pipeline:
            res = pipeline.get('result') if isinstance(pipeline.get('result'), (dict, str)) else pipeline.get('result')
            if isinstance(res, dict):
                canonical = res.get('query_no_rank')# or res.get('canonicalized_query') or res.get('canonical_query') or res.get('query')
            elif isinstance(res, str):
                canonical = res
            if canonical is None:
                canonical = pipeline.get('query_no_rank')

        ground = parts.get('ground')
        answer = None
        if isinstance(ground, dict):
            result= ground.get('result') if 'result' in ground else ground
            gr = result.get("generated_table")
            if isinstance(gr, str):
                answer = gr
            elif isinstance(gr, dict):
                answer = gr.get('answer') or gr.get('final_answer') or gr.get('text') or None
                if answer is None:
                    try:
                        answer = json.dumps(gr, ensure_ascii=False)
                    except Exception:
                        answer = str(gr)
            else:
                try:
                    answer = json.dumps(ground, ensure_ascii=False)
                except Exception:
                    answer = str(ground)
        elif isinstance(ground, str):
            answer = ground

        unique = parts.get('unique')
        unique_cols = []
        if isinstance(unique, dict):
            unique_cols = unique.get('unique_columns') or unique.get('columns') or unique.get('result') or unique.get('unique') or []
            if isinstance(unique_cols, str):
                unique_cols = [unique_cols]
            if unique_cols is None:
                unique_cols = []
        elif isinstance(unique, list):
            unique_cols = unique
        elif isinstance(unique, str):
            unique_cols = [unique]

        rec = {
            'instance_id': str(idx),
            'question': canonical or '',
            'answer': answer or '',
            'unique_columns': unique_cols
        }
        combined.append(rec)

    out_name = os.path.join(ts_dir, f'combined_{datetime.now().strftime("%Y%m%d_%H%M%S")}.jsonl')
    write_jsonl(combined, out_name)
    print(f"[run] Combined JSONL written to: {out_name}")
    return out_name
