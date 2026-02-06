
import argparse
import json
from typing import Any


def load_compare_indices(compare_path: str, threshold: float = 0.9):
    """Return a set of indices from compare.json whose match_rate > threshold.

    Handles either a list of objects or a dict mapping indices to objects.
    """
    with open(compare_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    count4=0
    data=data.get("results",data)
    indices = set()
    if isinstance(data, dict):
        # print(5)
        # mapping style: keys may be indices or names
        for k, v in data.items():
            try:
                m = v.get('match_rate', None)
            except Exception:
                m = None
            if m is not None and float(m) > threshold:
                indices.add(str(k))
    elif isinstance(data, list):
        print(len(data))
        for item in data:
            if not isinstance(item, dict):
                # print(3)
                continue
            m = item.get('match_rate', None)
            if m is not None and float(m) >= threshold:
                # print(4)
                count4+=1
                idx = item.get('index') or item.get('instance_id') or item.get('id')
                if idx is None:
                    idx = item.get('idx') or item.get('qid')
                if idx is not None:
                    indices.add(str(idx))

    print(f"count4:{count4}")
    return indices


def normalize_unique_columns(u: Any):
    """Normalize the unique_columns field into a flat list of strings.

    Handles cases like:
      - ["[\"Athlete_Name\"]"] --> ["Athlete_Name"]
      - '["Athlete_Name"]' --> ["Athlete_Name"]
      - ["Athlete_Name"] --> ["Athlete_Name"]
      - already a list of strings --> returned as-is
    """
    if u is None:
        return []

    def strip_outer_quotes_and_backslashes(s):
        s = s.strip()
        # Remove outer quotes if present
        if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
            s = s[1:-1]
        # Remove all backslashes
        s = s.replace('\\', '')
        return s

    if isinstance(u, list):
        if len(u) == 0:
            return []
        # If it's a list with one string element, process that string
        if len(u) == 1 and isinstance(u[0], str):
            s = strip_outer_quotes_and_backslashes(u[0])
            # If it's a list string, e.g. ["a","b"]
            if s.startswith('[') and s.endswith(']'):
                inner = s[1:-1].strip()
                # Split by comma, keep inner quotes
                parts = [strip_outer_quotes_and_backslashes(p) for p in inner.split(',') if p.strip()]
                return parts
            return [s]
        # Otherwise, process each element
        return [strip_outer_quotes_and_backslashes(str(x)) for x in u]

    if isinstance(u, str):
        s = strip_outer_quotes_and_backslashes(u)
        if s.startswith('[') and s.endswith(']'):
            inner = s[1:-1].strip()
            parts = [strip_outer_quotes_and_backslashes(p) for p in inner.split(',') if p.strip()]
            return parts
        return [s]

    return [strip_outer_quotes_and_backslashes(str(u))]


def post_process(compare_path: str, combined_jsonl_path: str, out_path: str, threshold: float = 0.9):
    selected = load_compare_indices(compare_path, threshold=threshold)

    written = 0
    count0=0
    count1=0
    count2=0
    with open(combined_jsonl_path, 'r', encoding='utf-8') as fin, open(out_path, 'w', encoding='utf-8') as fout:
        for line in fin:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue

            inst = obj.get('instance_id') or obj.get('index') or obj.get('id')
            if inst is None:
                continue
            if str(inst) in selected:
                if 'unique_columns' in obj:
                    obj['unique_columns'] = normalize_unique_columns(obj['unique_columns'])
                else:
                    obj['unique_columns'] = []

                query_val = obj.get('question', None)
                # print("query_val:")
                # print(query_val)
                
                if query_val is None or (isinstance(query_val, str) and query_val.strip() == ""):
                    # print(0)
                    count0+=1
                    print(query_val)
                    continue
                # print
                # print(obj['unique_columns'])
                if not obj['unique_columns'] or (isinstance(obj['unique_columns'], list) and all((isinstance(x, str) and x.strip() == "") for x in obj['unique_columns'])):
                    # print(1)
                    
                    count1+=1
                    continue
                # Extract only the markdown table from the answer field, if present
                answer_val = obj.get('answer', None)
                if isinstance(answer_val, str):
                    start = answer_val.find('```markdown')
                    end = answer_val.find('```', start + 1)
                    if start != -1 and end != -1:
                        end += 3  # include the ending ```
                        obj['answer'] = answer_val[start:end]
                    else:
                        # print(2)
                        count2+=1
                        continue  # No markdown block, skip this data directly
                else:
                    continue  # answer field is not a string, also skip
                fout.write(json.dumps(obj, ensure_ascii=False) + '\n')
                written += 1
    print(f"Skipped counts: missing query={count0}, invalid unique_columns={count1}, missing markdown answer={count2}")
    return written


def main():
    # p = argparse.ArgumentParser(description='Filter combined JSONL by compare.json match_rate and normalize unique_columns.')
    # p.add_argument('--compare', help='Path to compare.json', default="output30/20251221_223059/compare.json")
    # p.add_argument('--combined', help='Path to combined JSONL file', default="output30/20251221_223059/combined_20251221_232034.jsonl")
    # p.add_argument('--out', help='Output JSONL path', default="output30/20251221_223059/filtered_by_match_gt0.9.jsonl")
    # p.add_argument('--threshold', type=float, default=0.9, help='match_rate threshold (default 0.9)')
    # args = p.parse_args()
    compare_path = "output30/20251227_010023/compare.json"
    combined_jsonl_path = "output30/20251227_010023/combined_20251227_024153.jsonl"
    out_path = "output30/20251227_010023/filtered_by_match_gt0.9_new.jsonl"
    threshold = 0.9
    n = post_process(compare_path, combined_jsonl_path, out_path, threshold=threshold)
    print(f'Wrote {n} records to {out_path} with match_rate > {threshold}.')


if __name__ == '__main__':
    main()

