import os

USE_LLM = os.getenv("USE_LLM", "false").lower() == "true"
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./supply_chain.db")
MONGO_URL = os.getenv("MONGO_URL", "")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
ALPHA = float(os.getenv("ALPHA", "0.7"))
BETA = float(os.getenv("BETA", "0.3"))
MAX_ACCEPTABLE_DAYS = int(os.getenv("MAX_ACCEPTABLE_DAYS", "21"))
CHECKPOINT_PATH = os.getenv("CHECKPOINT_PATH", "workflow_checkpoints.db")
ALERT_CACHE_PATH = os.getenv("ALERT_CACHE_PATH", "alert_cache.json")
