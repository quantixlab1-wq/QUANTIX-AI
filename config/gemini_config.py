import os
from pathlib import Path
from dotenv import load_dotenv
from google import genai

# Find the main QUANTIX-AI-NEW folder and load its private .env file
PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"
load_dotenv(dotenv_path=ENV_PATH)

# Optional model name from .env (we will fill this in after checking available models)
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip()


def get_api_key() -> str:
    """Safely read GEMINI_API_KEY from .env without printing it."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "your_gemini_api_key_here":
        raise ValueError(
            "GEMINI_API_KEY is missing or still a placeholder in ~/QUANTIX-AI-NEW/.env"
        )
    return api_key


def get_gemini_client() -> genai.Client:
    """Create and return a Google Gemini client."""
    return genai.Client(api_key=get_api_key())
