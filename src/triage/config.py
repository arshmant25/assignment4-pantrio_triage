"""Paths and configuration loading. No model id appears in code: see config/models.yaml."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
CONFIG = ROOT / "config"
RUNBOOK_DIR = DATA / "runbooks"
CRM_PATH = DATA / "crm" / "records.json"
TICKETS_DIR = DATA / "tickets"
INDEX_DIR = DATA / "index"
REPORTS = ROOT / "reports"
PROMPTS = Path(__file__).resolve().parent / "prompts"

load_dotenv(ROOT / ".env")


@lru_cache
def models() -> dict:
    return yaml.safe_load((CONFIG / "models.yaml").read_text(encoding="utf-8"))


@lru_cache
def policy() -> dict:
    return yaml.safe_load((CONFIG / "policy.yaml").read_text(encoding="utf-8"))


@lru_cache
def taxonomy() -> dict:
    return yaml.safe_load((DATA / "taxonomy.yaml").read_text(encoding="utf-8"))


def api_key() -> str:
    key = os.environ.get("LEHMUS_API_KEY", "").strip()
    if not key or key == "put-your-key-here":
        raise RuntimeError("LEHMUS_API_KEY is not set. Copy .env.example to .env and add your key, "
                           "or run with --mock.")
    return key


def api_base() -> str:
    return os.environ.get("LEHMUS_API_BASE", models()["api_base"]).rstrip("/")


def agent_model(role: str) -> dict:
    return models()["agents"][role]


def model_name(model_id: str) -> str:
    return models().get("names", {}).get(model_id, model_id)


def mock_enabled() -> bool:
    return os.environ.get("TRIAGE_MOCK", "").lower() in ("1", "true", "yes")


def prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
