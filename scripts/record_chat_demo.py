"""Record real Ask answers for the demo questions, so mock mode (CI, the cloud) replays them.

For every seed family and demo question, this runs the same flow as POST /families/{id}/chat
(chat.answer_question) with a real model and writes the answer to
CACHE_DIR/synthetic/chat/<key>__<model>.json. The cloud has no OpenAI key; with the cache
committed, the public demo shows these real answers for these questions and the template
answer for anything else. Nothing is saved to chat_messages.

Without --yes it only prints what it would record and the estimated cost (no paid call).
Needs a database with the seed families processed (make run), and real-model settings:

    set -a; . ./.env; set +a
    MOCK_MODELS=false CHAT_MODEL=gpt-6.1-terra CACHE_DIR=$PWD/data/cache \\
      POSTGRES_HOST=localhost POSTGRES_PORT=$POSTGRES_HOST_PORT \\
      uv run --directory src/api-service --frozen python ../../scripts/record_chat_demo.py [--yes]

The answers depend on the exact question text and the retrieved chunk text. The questions
live in src/frontend/src/tabs/askSuggestions.json, which the Ask tab also shows.
"""

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src" / "api-service"))

import chat  # noqa: E402
from reminisce_common import db  # noqa: E402
from reminisce_common.config import get_settings  # noqa: E402

# The Ask tab shows these as suggested questions; one file, so the two cannot drift apart.
QUESTIONS_FILE = REPO / "src" / "frontend" / "src" / "tabs" / "askSuggestions.json"
DEMO_QUESTIONS = json.loads(QUESTIONS_FILE.read_text())
# shortcut: list prices of gpt-6.1-terra per 1M tokens (checked 2026-12-01) and a rough
# 4 characters per token; update both if CHAT_MODEL changes.
PRICE_IN, PRICE_OUT = 1.00, 5.00
OUTPUT_TOKENS = 800  # answer plus low-effort reasoning, generous


def main(confirmed: bool) -> int:
    """Estimate, then (with --yes) record one answer per demo question not yet cached."""
    settings = get_settings()
    if not chat.external_allowed(True):
        print("Needs MOCK_MODELS=false, PUBLIC_DEMO=false, CHAT_MODEL and OPENAI_API_KEY.")
        return 1
    todo, cost = [], 0.0
    with db.connect(settings) as conn:
        for family, questions in DEMO_QUESTIONS.items():
            for question in questions:
                hits = chat.relevant_memories(conn, family, question)
                key = chat.cache_key(question, hits, settings.chat_model)
                path = chat.cache_path("synthetic", key, settings.chat_model)
                status = "not found" if not hits else "cached" if path.is_file() else "record"
                print(f"{family:11} {status:9} {len(hits)} memories  {question}")
                if status == "record":
                    tokens_in = (len(chat.PROMPT) + len(chat.model_input(question, hits))) / 4
                    cost += (tokens_in * PRICE_IN + OUTPUT_TOKENS * PRICE_OUT) / 1e6
                    todo.append((family, question))
        print(f"\n{len(todo)} calls to {settings.chat_model}, estimated ${cost:.3f}")
        if not confirmed:
            print("Dry run. Re-run with --yes to make the calls.")
            return 0
        for family, question in todo:
            allow = db.fetch_one(
                conn,
                "SELECT allow_external_models FROM families WHERE id = %(family_id)s",
                family_id=family,
            )["allow_external_models"]
            reply = chat.answer_question(conn, family, question, allow)
            print(f"{family:11} {reply['source']:9} grounded={reply['grounded']}  {question}")
    return 0


if __name__ == "__main__":
    sys.exit(main("--yes" in sys.argv[1:]))
