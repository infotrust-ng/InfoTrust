from __future__ import annotations

import uuid

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.db.base import Base
from app.db.models import Document, DocumentPassage, Source, User
from app.services.passages import ensure_document_passages, extract_passages


def test_extract_passages_preserves_offsets_and_order():
    text = (
        "Polling units open at 8:30 am.\n\n"
        "Voting closes at 2:30 pm. Results are announced at ward collation centres."
    )
    chunks = extract_passages(text, max_chars=80, overlap_chars=0)

    assert chunks
    assert [chunk.ordinal for chunk in chunks] == list(range(len(chunks)))
    for chunk in chunks:
        assert text[chunk.char_start:chunk.char_end] == chunk.text
        assert chunk.text.startswith(chunk.text.strip()[0])
        assert chunk.text.endswith(chunk.text.strip()[-1])
    assert chunks[0].text.startswith("Polling units open")


def test_extract_passages_splits_long_unpunctuated_text():
    text = " ".join(f"word{i}" for i in range(300))
    chunks = extract_passages(text, max_chars=200, overlap_chars=0)

    assert len(chunks) > 1
    assert all(len(chunk.text) <= 200 for chunk in chunks)
    assert all(text[chunk.char_start:chunk.char_end] == chunk.text for chunk in chunks)
    assert chunks[0].char_start == 0
    assert chunks[-1].char_end == len(text)


def test_extract_passages_empty_text():
    assert extract_passages("") == []
    assert extract_passages(None) == []
    assert extract_passages("   ") == []


def test_passages_are_idempotent_and_version_scoped():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            User.__table__, Source.__table__, Document.__table__, DocumentPassage.__table__,
        ],
    )
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    settings = Settings(
        app_env="test", enable_dev_auth=True, jwt_dev_secret="x",
        passage_max_chars=200, passage_overlap_chars=0,
    )
    with Session() as db:
        user = User(id=uuid.uuid4(), external_subject="passage-test")
        source = Source(
            id=uuid.uuid4(), name="INEC", base_url="https://inecnigeria.org",
            publisher="INEC", source_type="official", allowed_domains=["inecnigeria.org"],
            crawl_method="http", is_enabled=True, approved_at=func.now(),
        )
        document = Document(
            id=uuid.uuid4(), source_id=source.id, canonical_url="https://inecnigeria.org/x",
            title="Calendar", publisher="INEC", retrieved_at=func.now(),
            content_hash="a" * 64, normalisation_version="v1", is_public=True,
            reviewed_at=func.now(), reviewed_by=user.id,
            text_content="First sentence. Second sentence. Third sentence.",
        )
        db.add_all([user, source, document])
        db.flush()
        first = ensure_document_passages(db, document, settings)
        second = ensure_document_passages(db, document, settings)
        db.commit()
        assert first and len(first) == len(second)
        count = db.scalar(select(func.count()).select_from(DocumentPassage))
        assert count == len(first)


def test_chunks_overlap_by_ten_percent_on_whole_words():
    text = " ".join(f"Sentence number {i} explains one step of voting at the polling unit today." for i in range(120))
    chunks = extract_passages(text, max_chars=800, overlap_chars=80)

    assert len(chunks) > 5
    for before, after in zip(chunks, chunks[1:]):
        overlap = before.char_end - after.char_start
        assert 80 <= overlap <= 145  # 10%, extended to the start of a word
        assert text[after.char_start - 1] == " "
        assert after.char_end > before.char_end
    assert all(len(c.text) <= 800 and text[c.char_start:c.char_end] == c.text for c in chunks)
    assert chunks[0].char_start == 0 and chunks[-1].char_end == len(text)


def test_chunking_always_finishes_and_covers_awkward_text():
    for text in ("x" * 5000, "a. " * 2000, ("word " * 150 + "\n") * 9, "y" * 790 + ". " + "z" * 900, "One. " + "b" * 799 + " end."):
        chunks = extract_passages(text, max_chars=800, overlap_chars=80)
        covered = set()
        for c in chunks:
            assert 0 < len(c.text) <= 800 and text[c.char_start:c.char_end] == c.text
            covered.update(range(c.char_start, c.char_end))
        assert all(i in covered or ch.isspace() for i, ch in enumerate(text))
