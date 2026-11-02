import os
from dotenv import load_dotenv
from google import genai

model = "gemini-3.6-flash"

# Load variables from the .env file
load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise ValueError("GEMINI_API_KEY was not found in the .env file.")

# Connect to Gemini
client = genai.Client(api_key=api_key)

# Send a simple test request
response = client.models.generate_content(
    model=model,
    contents="Reply with exactly: TigerTrack API test successful."
)

print("Model used: " + model)
print(response.text)