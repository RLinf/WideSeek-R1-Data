
import os
from google import genai
from google.genai import types

def get_gemini_response(user_prompt, model="gemini-3-pro-preview", system_prompt=None):
    """
    Send messages to Gemini and get a response.
    
    Args:
        user_prompt: The user's input string.
        model: Model name to use.
        system_prompt: Optional system prompt string.
    """
    print("*** get_gemini_response called ***")

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    
    client = genai.Client(
        api_key=api_key,
        http_options={'timeout': 60000},
    )


    tools = [
        types.Tool(
            google_search=types.GoogleSearch()
        )
    ]

    generate_content_config = types.GenerateContentConfig(
        tools=tools,
        response_mime_type="text/plain",
    )

    if system_prompt:
        generate_content_config.system_instruction = system_prompt

    contents = [
        types.Content(
            role="user",
            parts=[
                types.Part.from_text(text=user_prompt),
            ],
        ),
    ]


    response = client.models.generate_content(
        model=model,
        contents=contents,
        config=generate_content_config,
    )

    result_text = ""
    if response.candidates and response.candidates[0].content.parts:
        for part in response.candidates[0].content.parts:
            if part.text:
                result_text += part.text
            
    return result_text, response

if __name__ == "__main__":
    print("***")
    result_text, response1 = get_gemini_response("What is the highest temperature in Beijing today?", system_prompt="You are a helpful assistant.")
    print("*#")
    print(result_text)
    print("###")


