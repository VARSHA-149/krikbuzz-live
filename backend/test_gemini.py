import os
from dotenv import load_dotenv
from gemini_service import generate_gemini_text, GEMINI_MODEL

print("\n========== GEMINI API TEST ==========\n")

# Load environment variables
load_dotenv()

# Check API key
api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    print("FAILED: GEMINI_API_KEY is not loaded.")
else:
    print("SUCCESS: Gemini API key is loaded.")
    print("API key detected:", api_key[:5] + "********")

# Check model
print("\nGemini model:", GEMINI_MODEL)

# Test Gemini connection
print("\nTesting Gemini connection...")

try:
    response = generate_gemini_text(
        "Reply with exactly: Gemini connection successful.",
        50
    )

    print("\nSUCCESS: Gemini is responding!")
    print("Gemini response:", response)

except Exception as error:
    print("\nFAILED: Gemini connection test failed.")
    print("Exact error:", str(error))

print("\n========== TEST COMPLETED ==========\n")