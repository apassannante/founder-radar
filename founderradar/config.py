"""Configurazione Founder Radar: solo .env (segreti). Stesso pattern di polypulse/config.py."""

import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_PATH = os.path.join(ROOT, ".env")


def load_env():
    """Parser .env minimale (KEY=VALUE, # commenti). Non sovrascrive os.environ."""
    env = {}
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
    env.update({k: v for k, v in os.environ.items()
                if k.startswith(("TELEGRAM_", "ANTHROPIC_"))})
    return env
