import os
env_path = ".env"
try:
    with open(env_path, "r", encoding="utf-8") as _f:
        for _line in _f:
            _line = _line.strip()
            if "=" in _line and not _line.startswith("#"):
                _k, _v = _line.split("=", 1)
                os.environ[_k.strip()] = _v.strip().strip("'\"")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "MISSING")
    chat = os.environ.get("TELEGRAM_CHAT_ID", "MISSING")
    print(f"Token: {token[:10]}... Chat: {chat}")
except Exception as e:
    print(f"Error parsing .env: {e}")
