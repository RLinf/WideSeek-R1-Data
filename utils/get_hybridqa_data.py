import json
import os

def extract_queries(input_file, start=10, end=20):
    """
    Extract questions in the specified range from a JSON file
    
    Args:
        input_file: path to input JSON file
        start: start index (inclusive), default is 10
        end: end index (exclusive), default is 20
        
    Returns:
        questions: array containing question information
    """
    # Check if input file exists
    if not os.path.exists(input_file):
        print(f"Error: File {input_file} not found.")
        return []

    try:
        with open(input_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        questions = []
        # Extract data between start and end
        for item in data[start:end]:
            if 'question' in item:
                questions.append({
                    "question_id": item.get("question_id"),
                    "original_question": item["question"]
                })
        
        original_questions = [q['original_question'] for q in questions]
        return original_questions

    except json.JSONDecodeError:
        print(f"Error: Failed to decode JSON from {input_file}")
        return []
    except Exception as e:
        print(f"An error occurred: {e}")
        return []

if __name__ == "__main__":
    # Define paths relative to the script location
    input_path = "./HybridQA/released_data/train.json"
    
    # Extract questions from index 10-20 (total 10 items)
    original_questions = extract_queries(input_path, start=10, end=20)
    
    print(f"Successfully extracted {len(original_questions)} questions (from index 10 to 20):\n")
    print(original_questions)
    print("***")
    # Print all extracted questions
    for i, q in enumerate(original_questions, 1):
        print(f"{i}. {q}")
    #     print(f"   Question: {q['original_question']}\n")
