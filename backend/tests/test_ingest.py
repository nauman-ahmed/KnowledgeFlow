from pathlib import Path

from langchain_core.documents import Document as LCDocument

from app.ingest.chunking import split_documents
from app.ingest.loaders import guess_mime_type, iter_content_files
from app.ingest.pipeline import file_content_hash, title_from_path


def test_title_from_path() -> None:
    assert title_from_path(Path("compound-interest.txt")) == "Compound Interest"


def test_guess_mime_type() -> None:
    assert guess_mime_type(Path("doc.md")) == "text/markdown"


def test_split_documents_produces_chunks() -> None:
    docs = [LCDocument(page_content="word " * 500, metadata={"source": "t.md"})]
    chunks = split_documents(docs)
    assert len(chunks) >= 1
    assert all(c.page_content.strip() for c in chunks)


def test_content_dir_lists_seed_files() -> None:
    from app.core.config import get_settings

    get_settings.cache_clear()
    files = iter_content_files(get_settings().content_dir)
    assert len(files) >= 5


def test_file_content_hash_stable(tmp_path: Path) -> None:
    p = tmp_path / "a.txt"
    p.write_text("hello", encoding="utf-8")
    assert file_content_hash(p) == file_content_hash(p)


def test_editing_a_file_replaces_the_old_version(tmp_path: Path, monkeypatch) -> None:
    """Regression: an edited file became a second document and both stayed searchable."""
    from sqlalchemy import select

    from app.core.database import get_session_factory
    from app.ingest import pipeline
    from app.models import Document, DocumentChunk

    monkeypatch.setattr(pipeline, "embed_texts", lambda texts: [[0.1] * 1536 for _ in texts])
    path = tmp_path / "ingest-edit-test.txt"
    by_name = select(Document).where(Document.filename == path.name)
    with get_session_factory()() as db:
        try:
            for text in ("first version", "second version"):
                path.write_text(text, encoding="utf-8")
                assert pipeline.ingest_file(db, path, changed_only=True).action == "ingested"
            [doc] = db.scalars(by_name).all()
            chunks = db.scalars(
                select(DocumentChunk.content).where(DocumentChunk.document_id == doc.id)
            ).all()
            assert chunks == ["second version"]
        finally:
            for doc in db.scalars(by_name).all():
                db.delete(doc)
            db.commit()
