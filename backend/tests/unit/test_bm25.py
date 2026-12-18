from app.services.bm25 import rank_documents

SIZES = {"max_chars": 800, "overlap_chars": 80}


def test_the_best_chunk_ranks_the_document_and_rare_words_count_more():
    filler = "INEC publishes election notices for voters. " * 60
    documents = [
        ("common", "1", filler, "Election notices"),
        ("rare", "2", filler + "Accreditation uses BVAS fingerprint checks. " + filler, "Election notices"),
        ("none", "3", "Weather report.", "Weather"),
    ]
    ranked = rank_documents(documents, ["inec", "bvas"], **SIZES)
    assert [row[0] for row in ranked] == ["rare", "common"]
    assert "BVAS fingerprint" in ranked[0][2] and len(ranked[0][2]) <= 800


def test_a_chunk_is_found_through_its_document_title():
    ranked = rank_documents([("a", "1", "Collect it at the LGA office.", "PVC collection"),
                             ("b", "2", "Collect it at the LGA office.", "Form returns")], ["pvc"], **SIZES)
    assert [row[0] for row in ranked] == ["a"]
    assert ranked[0][2] == "Collect it at the LGA office."
    assert rank_documents([], ["pvc"], **SIZES) == []
