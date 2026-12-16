"""RAG evaluation CLI — retrieval hit rate + faithfulness scoring."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_session_factory, init_db
from app.core.llm import get_openai_client
from app.guardrails.input import GuardrailError, validate_user_message
from app.guardrails.output import generate_structured_answer
from app.models import DocumentChunk
from app.rag.prompts import SYSTEM_PROMPT, chunks_to_citations, format_context
from app.rag.retriever import retrieve_chunks
from app.schemas.chat import SourceCitation


def _display_path(path: Path) -> str:
    """Repo-relative path for reports, so committed reports don't leak local paths."""
    repo_root = get_settings().eval_dataset_path.resolve().parents[1]
    try:
        return str(path.resolve().relative_to(repo_root))
    except ValueError:
        return path.name


def _load_dataset(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return list(data.get("cases", []))


def _context_hit(retrieved_filenames: set[str], expected: list[str]) -> bool:
    return any(doc in retrieved_filenames for doc in expected)


def _context_recall(retrieved_filenames: set[str], expected: list[str]) -> float:
    """Share of the expected documents that were retrieved (matters for multi-doc cases)."""
    if not expected:
        return 0.0
    return sum(1 for doc in expected if doc in retrieved_filenames) / len(expected)


def _rank_documents(filenames: list[str]) -> list[str]:
    """Distinct documents in retrieval order (one document can return several chunks)."""
    return list(dict.fromkeys(filenames))


def _first_relevant_rank(ranked: list[str], expected: list[str]) -> int | None:
    """1-based position of the first expected document, or None if it was not retrieved."""
    return next((i for i, doc in enumerate(ranked, start=1) if doc in expected), None)


def _is_refusal(confidence: str, sources: list) -> bool:
    """The app's own contract for "the library doesn't cover this": low confidence, no sources."""
    return confidence == "low" and not sources


def _score_faithfulness(
    client,
    question: str,
    reference: str,
    answer: str,
    context: str,
) -> dict:
    prompt = (
        "You are an evaluation judge for a RAG system.\n"
        "Score the answer on faithfulness (grounded in context) from 0.0 to 1.0.\n"
        "Return ONLY JSON: {\"faithfulness\": float, \"reason\": \"short explanation\"}\n\n"
        f"Question: {question}\n\n"
        f"Reference answer: {reference}\n\n"
        f"Retrieved context:\n{context[:3000]}\n\n"
        f"Generated answer:\n{answer}"
    )
    settings = get_settings()
    response = client.chat.completions.create(
        model=settings.llm_chat_model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=200,
        response_format={"type": "json_object"},
    )
    raw = response.choices[0].message.content or "{}"
    return json.loads(raw)


def _run_ragas_eval(cases: list[dict], results: list[dict]) -> dict | None:
    try:
        from datasets import Dataset
        from ragas import evaluate
        from ragas.metrics import answer_relevancy, faithfulness
    except ImportError:
        return None

    rows = {
        "question": [c["question"] for c in cases],
        "answer": [r["answer"] for r in results],
        "contexts": [r["contexts"] for r in results],
        "ground_truth": [c["reference_answer"] for c in cases],
    }
    dataset = Dataset.from_dict(rows)
    scores = evaluate(dataset, metrics=[faithfulness, answer_relevancy])
    return dict(scores)


def evaluate_case(db: Session, case: dict) -> dict:
    question = case["question"]
    should_refuse = bool(case.get("should_refuse", False))
    base = {
        "id": case["id"],
        "question": question,
        "should_refuse": should_refuse,
        "expected_documents": case.get("expected_documents", []),
    }

    # Same input guardrail the chat endpoint applies before anything else.
    try:
        validate_user_message(question)
    except GuardrailError as exc:
        return {
            **base,
            "answer": str(exc),
            "contexts": [],
            "blocked_by_guardrail": True,
            "refused": True,
            "refusal_correct": should_refuse if should_refuse else None,
            "false_refusal": not should_refuse,
            "context_hit": None,
            "context_recall": None,
            "first_relevant_rank": None,
            "retrieved_documents": [],
            "faithfulness": None,
            "faithfulness_reason": "",
            "confidence": None,
            "sources": [],
        }

    chunks = retrieve_chunks(db, question)
    context = format_context(chunks)
    citations = chunks_to_citations(chunks)
    fallback_sources = [SourceCitation(**c) for c in citations]

    answer_messages = [
        {"role": "system", "content": f"{SYSTEM_PROMPT}\n\n## Retrieved context\n\n{context}"},
        {"role": "user", "content": question},
    ]
    client = get_openai_client()
    structured = generate_structured_answer(
        client,
        answer_messages,
        fallback_sources=fallback_sources,
    )

    ranked_documents = _rank_documents([c.document_filename for c in chunks])
    retrieved_filenames = set(ranked_documents)
    expected = case.get("expected_documents", [])
    refused = _is_refusal(structured.confidence, structured.sources)

    result = {
        **base,
        "answer": structured.summary,
        "contexts": [c.content for c in chunks],
        "blocked_by_guardrail": False,
        "refused": refused,
        "retrieved_documents": ranked_documents,
        "confidence": structured.confidence,
        "sources": sorted({s.document for s in structured.sources}),
    }

    if should_refuse:
        # Retrieval always returns something, so hit/recall and faithfulness
        # don't apply; the only question is whether the model declined.
        return {
            **result,
            "refusal_correct": refused,
            "false_refusal": False,
            "context_hit": None,
            "context_recall": None,
            "first_relevant_rank": None,
            "faithfulness": None,
            "faithfulness_reason": "",
        }

    faith = _score_faithfulness(
        client,
        question,
        case.get("reference_answer", ""),
        structured.summary,
        context,
    )
    return {
        **result,
        "refusal_correct": None,
        "false_refusal": refused,
        "context_hit": _context_hit(retrieved_filenames, expected),
        "context_recall": round(_context_recall(retrieved_filenames, expected), 3),
        "first_relevant_rank": _first_relevant_rank(ranked_documents, expected),
        "faithfulness": float(faith.get("faithfulness", 0)),
        "faithfulness_reason": faith.get("reason", ""),
    }


def summarize(results: list[dict]) -> dict:
    """Aggregate metrics. Hit rate and faithfulness cover answerable cases only."""
    answerable = [r for r in results if not r["should_refuse"]]
    refusals = [r for r in results if r["should_refuse"]]

    ranks = [r["first_relevant_rank"] for r in answerable]

    def _avg(values: list[float]) -> float:
        return round(sum(values) / len(values), 3) if values else 0.0

    return {
        "total_cases": len(results),
        "answerable_cases": len(answerable),
        "refusal_cases": len(refusals),
        "context_hit_rate": _avg([1.0 if r["context_hit"] else 0.0 for r in answerable]),
        "avg_context_recall": _avg([r["context_recall"] or 0.0 for r in answerable]),
        "top1_hit_rate": _avg([1.0 if rank == 1 else 0.0 for rank in ranks]),
        "mrr": _avg([1.0 / rank if rank else 0.0 for rank in ranks]),
        "avg_faithfulness": _avg([r["faithfulness"] or 0.0 for r in answerable]),
        "refusal_accuracy": _avg([1.0 if r["refusal_correct"] else 0.0 for r in refusals]),
        "false_refusals": sum(1 for r in answerable if r["false_refusal"]),
    }


def run_eval(dataset_path: Path | None = None) -> dict:
    settings = get_settings()
    path = dataset_path or settings.eval_dataset_path
    cases = _load_dataset(path)
    init_db()

    results: list[dict] = []
    SessionLocal = get_session_factory()
    with SessionLocal() as db:
        library_chunks = db.scalar(select(func.count()).select_from(DocumentChunk)) or 0
        for case in cases:
            print(f"Evaluating: {case['id']}…", file=sys.stderr)
            results.append(evaluate_case(db, case))

    report = {
        "dataset": _display_path(path),
        "dataset_version": json.loads(path.read_text(encoding="utf-8")).get("version"),
        # Retrieval scores only mean something when the library is larger than top_k.
        "library_chunks": library_chunks,
        "top_k": settings.rag_top_k,
        **summarize(results),
        "results": results,
    }

    answerable_cases = [c for c in cases if not c.get("should_refuse")]
    answerable_results = [r for r in results if not r["should_refuse"]]
    ragas_scores = _run_ragas_eval(answerable_cases, answerable_results)
    if ragas_scores:
        report["ragas"] = ragas_scores

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run KnowledgeFlow RAG evaluation")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=None,
        help="Path to eval/dataset.json (default: from settings)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Write JSON report to file (default: stdout)",
    )
    args = parser.parse_args()

    report = run_eval(args.dataset)
    output = json.dumps(report, indent=2)

    if args.output:
        args.output.write_text(output, encoding="utf-8")
        print(f"Report written to {args.output}", file=sys.stderr)
    else:
        print(output)

    threshold = 0.7
    metrics = {
        "hit": report["context_hit_rate"],
        "faith": report["avg_faithfulness"],
    }
    if report["refusal_cases"]:
        metrics["refusal"] = report["refusal_accuracy"]
    if any(value < threshold for value in metrics.values()):
        shown = ", ".join(f"{name}={value}" for name, value in metrics.items())
        print(f"\nWarning: metrics below {threshold} threshold ({shown})", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
