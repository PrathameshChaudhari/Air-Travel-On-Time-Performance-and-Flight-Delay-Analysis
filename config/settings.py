from pathlib import Path
import os
from dotenv import load_dotenv

# Base directory
BASE_DIR = Path(__file__).resolve().parents[1]

# Load environment variables from .env if it exists
env_path = BASE_DIR / ".env"
if env_path.exists():
    load_dotenv(env_path)

# PostgreSQL configuration
POSTGRES = {
    "HOST": os.getenv("POSTGRES_HOST", "localhost"),
    "PORT": int(os.getenv("POSTGRES_PORT", 5432)),
    "DB": os.getenv("POSTGRES_DB", "air_analysis_db"),
    "USER": os.getenv("POSTGRES_USER", "air_analysis_user"),
    "PASSWORD": os.getenv("POSTGRES_PASSWORD", "air_analysis_pass"),
}

# MongoDB configuration
MONGO = {
    "HOST": os.getenv("MONGO_HOST", "localhost"),
    "PORT": int(os.getenv("MONGO_PORT", 27017)),
    "DB": os.getenv("MONGO_DB", "air_analysis_raw"),
}

# Application environment
APP_ENV = os.getenv("APP_ENV", "dev")

DATASET_DIR = BASE_DIR / "dataset"
DATASET_DIR.mkdir(parents=True, exist_ok=True)