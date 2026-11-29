import hashlib
import json

MODEL_NAME = "qwen3:4b"
PROMPT_VERSION = "seniority-v1"

def make_content_hash(title: str, location_raw: str, description_text: str) -> str:
    content = json.dumps([title, location_raw, description_text], ensure_ascii=False)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()