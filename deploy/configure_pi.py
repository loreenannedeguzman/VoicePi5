"""Create independent VoicePi and Hermes settings on the Raspberry Pi."""
from __future__ import annotations

import argparse
import io
import json
import os
import secrets
import shlex
from pathlib import Path


def private_write(path: Path, body: str):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(body, encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(path)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.home() / "voicepi-me4")
    parser.add_argument("--reuse-existing-gemini", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    config = root / "config"
    profile = root / "hermes-profile"
    config.mkdir(parents=True, exist_ok=True, mode=0o700)
    profile.mkdir(parents=True, exist_ok=True, mode=0o700)
    settings = config / "service.env"
    if not settings.exists():
        gemini = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
        if args.reuse_existing_gemini and not gemini:
            source = Path.home() / ".local/share/onit-voice-pi/settings.json"
            if source.is_file():
                gemini = json.loads(source.read_text(encoding="utf-8")).get("gemini_api_key", "").strip()
        if not 15 <= len(gemini) <= 200 or any(ord(character) < 32 or ord(character) > 126 for character in gemini):
            raise SystemExit("Gemini key is unavailable in the selected source")
        pairs = {
            "GEMINI_API_KEY": gemini, "GOOGLE_API_KEY": gemini,
            "VOICEPI_HERMES_KEY": secrets.token_urlsafe(36),
            "VOICEPI_MCP_KEY": secrets.token_urlsafe(36),
            "VOICEPI_HERMES_URL": "http://127.0.0.1:8647",
            "API_SERVER_PORT": "8647", "API_SERVER_HOST": "127.0.0.1",
            "API_SERVER_ENABLED": "true", "VOICEPI_LIVE_MODEL": "gemini-3.8-live",
            "VOICEPI_TTS_MODEL": "gemini-3.8-flash-lite-tts", "VOICEPI_VOICE": "Aoede",
            "VOICEPI_DATA": str(root / "data"), "CRB_DATA": str(root / "benchmark-data"),
            "VOICEPI_VISION": "1", "VOICEPI_SEMANTIC_VERIFY": "1",
            "VOICEPI_EMBED_URL": "http://127.0.0.1:11437",
            "VOICEPI_EMBED_MODEL": "nomic-embed-text:v1.5",
            "VOICEPI_HERMES_RPM": "12",
        }
        private_write(settings, "".join(f"{key}={shlex.quote(value)}\n" for key, value in pairs.items()))
        print("Created private VoicePi provider settings")
    document = {
        "model": {"default": os.getenv("VOICEPI_TASK_MODEL", "gemini-3.5-flash-lite"),
                  "provider": "gemini", "context_length": 131072},
        "agent": {"max_turns": 14, "reasoning_effort": "low", "disabled_toolsets": [
            "terminal", "file", "web", "search", "browser", "code_execution", "computer_use", "memory",
            "skills", "session_search", "cronjob", "delegate", "connections", "vision",
        ]},
        "platform_toolsets": {"api_server": ["mcp-voicepi"]},
        "mcp_servers": {"voicepi": {
            "command": str(root / ".venv/bin/python"), "args": ["-B", "-m", "voicepi.mcp_tools"],
            "env": {"PYTHONPATH": str(root / "current"), "VOICEPI_MCP_KEY": "${VOICEPI_MCP_KEY}",
                    "VOICEPI_MCP_URL": "http://127.0.0.1:8797"}, "timeout": 32,
        }},
        "memory": {"memory_enabled": False, "user_profile_enabled": False},
        "auxiliary": {"title_generation": {"enabled": False}},
        "fallback_providers": [],
    }
    config_path = profile / "config.yaml"
    if config_path.is_file():
        current = config_path.read_text(encoding="utf-8")
        try:
            existing = json.loads(current)
        except ValueError:
            try:
                from ruamel.yaml import YAML
            except ImportError as exc:
                raise SystemExit("Run this configuration update with the private Hermes Python.") from exc
            yaml = YAML()
            existing = yaml.load(current)
        else:
            yaml = None
        titles = existing.setdefault("auxiliary", {}).setdefault("title_generation", {})
        if "enabled" not in titles:
            titles["enabled"] = False
            if yaml:
                buffer = io.StringIO()
                yaml.dump(existing, buffer)
                private_write(config_path, buffer.getvalue())
            else:
                private_write(config_path, json.dumps(existing, indent=2) + "\n")
    else:
        private_write(config_path, json.dumps(document, indent=2) + "\n")
    print("Configured dedicated Hermes profile")


if __name__ == "__main__":
    main()
