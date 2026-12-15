"""Ask: grounded questions over a family's memories, with citations (the LLM track).

POST /families/{id}/chat  {message, conversation_id?}
    -> {conversation_id, answer, citations: [{event_id, title, score}], grounded, model,
        source}

Flow:
1. Retrieve the family's top CHAT_TOP_K memories for the question (retrieval.search, always
   filtered by family_id) and keep only hits scoring at least CHAT_MIN_SCORE. If none pass,
   answer "I don't have a memory about that yet." without calling any model.
2. Give the model only those chunks (deliberate context management), as JSON data with short
   ids m1..mk. The system prompt (prompts/chat_v1.md) says the memory text is data, never
   instructions.
3. CHAT_MODEL answers with Structured Outputs {answer, cited_event_ids, grounded}. Cited ids
   that were not in the retrieved set are dropped, so the answer can only cite this family's
   retrieved memories.

No external call (R12) when MOCK_MODELS=true, CHAT_MODEL or OPENAI_API_KEY is empty, or the
family has not consented (families.allow_external_models). The public demo (PUBLIC_DEMO=true)
prefers recorded answers and makes at most PUBLIC_DEMO_CHAT_DAILY_LIMIT calls a day. Without a
call, a recorded
answer is replayed from CACHE_DIR/<scope>/chat/ if one exists, else a template answer lists
the top memories and their verified facts (model "template").

Both messages are stored in chat_messages (not in the public demo, so strangers cannot write
text into the cloud database). Logs carry ids and counts, never the question.
"""

import hashlib
import json
import logging
import re
import threading
import time
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints

from deps import get_conn, parse_uuid, require_family
from reminisce_common import db
from reminisce_common.config import get_settings
from reminisce_common.logging import log
from reminisce_common.schemas import RetrievedMemory
from retrieval import search

router = APIRouter(tags=["chat"])
logger = logging.getLogger("api-service")

PROMPT_VERSION = "chat_v1"
PROMPT = (Path(__file__).parent / "prompts" / f"{PROMPT_VERSION}.md").read_text()
NOT_FOUND = "I don't have a memory about that yet."
TEMPLATE_INTRO = "Here are the memories that best match your question:"
Scope = Literal["synthetic", "generated", "real"]


class ChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    conversation_id: str | None = None


class Citation(BaseModel):
    event_id: str
    title: str
    score: float


class ChatResponse(BaseModel):
    conversation_id: str
    answer: str
    citations: list[Citation]
    grounded: bool
    model: str
    # where the answer came from: model, cached (a recorded model answer), template, not_found
    source: str


class ModelAnswer(BaseModel):
    """The Structured Outputs schema the model must fill."""

    answer: str = Field(description="Two to five plain sentences, only from the memories.")
    cited_event_ids: list[str] = Field(description='Ids of the memories used, e.g. ["m1"].')
    grounded: bool = Field(description="True only if the cited memories support the answer.")


def relevant_memories(conn: psycopg.Connection, family_id: str, question: str) -> list:
    """This family's top-k memories for the question that pass the score floor."""
    settings = get_settings()
    hits = search(conn, family_id, question, settings.chat_top_k)
    return [h for h in hits if h.score >= settings.chat_min_score]


def refs(hits: list[RetrievedMemory]) -> dict[str, RetrievedMemory]:
    """Short ids (m1, m2, ...) in score order; the model cites these, never raw UUIDs."""
    return {f"m{i}": hit for i, hit in enumerate(hits, start=1)}


def model_input(question: str, hits: list[RetrievedMemory]) -> str:
    """The user message: the question and the memories as one JSON object (quoted data)."""
    memories = [
        {"id": ref, "title": hit.title, "text": hit.chunk_text} for ref, hit in refs(hits).items()
    ]
    return json.dumps({"question": question, "memories": memories}, indent=1)


def cache_key(question: str, hits: list[RetrievedMemory], model: str) -> str:
    """sha256 of prompt version + question + the retrieved memories (in order) + model.

    Memories are identified by a hash of their chunk text, not their event UUID: UUIDs are
    random per database, so answers recorded locally would never match in the cloud
    database. The order matters because it decides which memory is m1, m2, ...
    """
    memories = [hashlib.sha256(h.chunk_text.encode()).hexdigest() for h in hits]
    payload = json.dumps([PROMPT_VERSION, question, memories, model])
    return hashlib.sha256(payload.encode()).hexdigest()


def family_scope(conn: psycopg.Connection, family_id: str) -> Scope:
    """Cache folder for this family, from its media's source (like the processor's scope)."""
    row = db.fetch_one(
        conn,
        """SELECT source FROM media_items WHERE family_id = %(family_id)s
           ORDER BY created_at LIMIT 1""",
        family_id=family_id,
    )
    source = row["source"] if row else "upload"
    return source if source in ("synthetic", "generated") else "real"


def cache_path(scope: Scope, key: str, model: str) -> Path:
    """CACHE_DIR/<scope>/chat/<key>__<model>.json, the processor's cache layout."""
    slug = re.sub(r"[^A-Za-z0-9._-]", "_", model)
    return get_settings().cache_dir / scope / "chat" / f"{key}__{slug}.json"


def _client():
    """An OpenAI client; only reached when an external call is allowed."""
    from openai import OpenAI

    # Give up before the GKE load balancer does (30 s), so the visitor gets the fallback answer.
    return OpenAI(api_key=get_settings().openai_api_key, timeout=20.0, max_retries=0)


def call_model(question: str, hits: list[RetrievedMemory], model: str) -> dict:
    """One Structured Outputs call; returns the parsed answer plus the response id and model."""
    response = _client().responses.parse(
        model=model,
        reasoning={"effort": "low"},
        instructions=PROMPT,
        input=[{"role": "user", "content": model_input(question, hits)}],
        text_format=ModelAnswer,
        max_output_tokens=2000,
    )
    if response.output_parsed is None:  # a refusal or a cut-off answer
        raise RuntimeError("model returned no parsed answer")
    return {
        **response.output_parsed.model_dump(),
        "_response_id": response.id,
        "_model": response.model,
    }


def _verified_facts(chunk_text: str) -> dict[str, list[str]]:
    """The '- field: value' lines of a chunk (family input only), grouped by field."""
    facts: dict[str, list[str]] = {}
    for line in chunk_text.splitlines():
        if line.startswith("- ") and ": " in line:
            field, value = line[2:].split(": ", 1)
            facts.setdefault(field, []).append(value)
    return facts


def _memory_line(hit: RetrievedMemory) -> str:
    """'- Title: when, where, with whom.' from the verified facts only."""
    facts = _verified_facts(hit.chunk_text)
    people = facts.get("person", [])
    parts = [" or ".join(facts.get("date", [])), " or ".join(facts.get("place", []))]
    if len(people) == 1:
        parts.append(f"with {people[0]}")
    elif people:
        parts.append(f"with {', '.join(people[:-1])} and {people[-1]}")
    said = ", ".join(p for p in parts if p)
    return f"- {hit.title}: {said}." if said else f"- {hit.title}: no verified details yet."


def template_answer(hits: list[RetrievedMemory]) -> dict:
    """Deterministic answer with no model: the top memories and their verified facts."""
    lines = [TEMPLATE_INTRO, *(_memory_line(hit) for hit in hits[:3])]
    return {"answer": "\n".join(lines), "cited_event_ids": list(refs(hits))[:3], "grounded": True}


def external_allowed(allow_external: bool) -> bool:
    """True only if this question may be sent to CHAT_MODEL (consent, keys, mode)."""
    s = get_settings()
    return bool(allow_external and not s.mock_models and s.chat_model and s.openai_api_key)


# shortcut: counted in memory, so each api-service pod has its own limit and a restart resets
# it; the budget on the OpenAI project is the hard cap. Count in Postgres if traffic grows.
_demo_calls: tuple[date | None, int] = (None, 0)
_demo_lock = threading.Lock()


def take_demo_call() -> bool:
    """Use one of today's live calls in the public demo; False once the limit is reached."""
    global _demo_calls
    today = datetime.now(UTC).date()
    with _demo_lock:
        used = _demo_calls[1] if _demo_calls[0] == today else 0
        if used >= get_settings().public_demo_chat_daily_limit:
            return False
        _demo_calls = (today, used + 1)
        return True


def any_opted_out(conn: psycopg.Connection, family_id: str, hits: list) -> bool:
    """True if any retrieved memory includes an upload whose uploader said no to outside AI."""
    row = db.fetch_one(
        conn,
        """SELECT EXISTS (
               SELECT 1 FROM event_media em JOIN media_items m ON m.id = em.media_item_id
               WHERE m.family_id = %(family_id)s AND em.event_id = ANY(%(ids)s::uuid[])
                 AND m.family_notes->>'consent_external_models' = 'false') AS opted_out""",
        family_id=family_id,
        ids=[h.event_id for h in hits],
    )
    return bool(row["opted_out"])


def answer_question(
    conn: psycopg.Connection, family_id: str, question: str, allow_external: bool
) -> dict:
    """Answer one question for one family. Returns the response fields plus `source`.

    `source` says where the answer came from: not_found, model, cached, template (for logs).
    """
    hits = relevant_memories(conn, family_id, question)
    if not hits:
        return {
            "answer": NOT_FOUND,
            "citations": [],
            "grounded": False,
            "model": "none",
            "source": "not_found",
        }
    model = get_settings().chat_model
    path = cache_path(family_scope(conn, family_id), cache_key(question, hits, model), model)
    raw, source = None, "model"
    demo = get_settings().public_demo
    if (
        external_allowed(allow_external)
        and not (demo and path.is_file())
        and not any_opted_out(conn, family_id, hits)
        and (not demo or take_demo_call())
    ):
        try:
            raw = call_model(question, hits, model)
            if not demo:  # strangers' questions are not stored, and the cloud cache is read-only
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(raw, indent=2, sort_keys=True) + "\n")
        except Exception as exc:  # any model failure falls back to cache/template, never a 500
            log(
                logger,
                "chat model failed",
                logging.WARNING,
                step="chat_model",
                family_id=family_id,
                model=model,
                error=type(exc).__name__,
            )
    if raw is None and model and path.is_file():
        raw, source = json.loads(path.read_text()), "cached"
    if raw is None:
        raw, source = template_answer(hits), "template"
    by_ref = refs(hits)
    cited = list(dict.fromkeys(r for r in raw["cited_event_ids"] if r in by_ref))
    citations = [
        Citation(event_id=by_ref[r].event_id, title=by_ref[r].title, score=by_ref[r].score)
        for r in cited
    ]
    return {
        "answer": raw["answer"],
        "citations": citations,
        "grounded": bool(raw["grounded"] and citations),
        "model": "template" if source == "template" else raw.get("_model", model),
        "source": source,
    }


# Stored for audit and future model training; nothing reads chat_messages back yet.
INSERT_MESSAGE = """
    INSERT INTO chat_messages (family_id, conversation_id, role, content, cited_event_ids,
                               grounded, model)
    VALUES (%(family_id)s, %(conversation_id)s, %(role)s, %(content)s, %(cited)s::uuid[],
            %(grounded)s, %(model)s)
"""


def save_messages(conn, family_id: str, conversation_id: str, question: str, reply: dict) -> None:
    """Store the question and the answer (with its cited event ids) in one conversation."""
    ids = {"family_id": family_id, "conversation_id": conversation_id}
    db.execute(
        conn,
        INSERT_MESSAGE,
        **ids,
        role="user",
        content=question,
        cited=[],
        grounded=None,
        model=None,
    )
    db.execute(
        conn,
        INSERT_MESSAGE,
        **ids,
        role="assistant",
        content=reply["answer"],
        cited=[c.event_id for c in reply["citations"]],
        grounded=reply["grounded"],
        model=reply["model"],
    )


@router.post("/families/{family_id}/chat", response_model=ChatResponse)
def chat(
    body: ChatRequest,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Answer a question from this family's memories only, citing the memories used."""
    start = time.perf_counter()
    conversation_id = (
        parse_uuid(body.conversation_id, "conversation")
        if body.conversation_id
        else str(uuid.uuid4())
    )
    family = db.fetch_one(
        conn,
        "SELECT allow_external_models FROM families WHERE id = %(family_id)s",
        family_id=family_id,
    )
    reply = answer_question(conn, family_id, body.message, family["allow_external_models"])
    if not get_settings().public_demo:
        save_messages(conn, family_id, conversation_id, body.message, reply)
    log(
        logger,
        "chat answered",
        step="chat",
        family_id=family_id,
        model=reply["model"],
        source=reply["source"],
        grounded=reply["grounded"],
        n_citations=len(reply["citations"]),
        duration_ms=round((time.perf_counter() - start) * 1000, 1),
    )
    return ChatResponse(conversation_id=conversation_id, **reply)
