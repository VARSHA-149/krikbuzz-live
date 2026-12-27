from dotenv import load_dotenv
from gemini_service import generate_gemini_text

load_dotenv()

try:
    response = generate_gemini_text(
        "Reply with exactly: Krikbuzz Live AI connection successful!",
        max_output_tokens=50
    )

    print("\nGEMINI RESPONSE:")
    print(response)

except Exception as error:
    print("\nGEMINI TEST FAILED:")
    print(error)