from app.services.retrieval_fusion import rrf_fuse


def test_rrf_combines_rankings_and_prefers_agreement():
    fused = rrf_fuse([["lexical-only", "both"], ["both", "vector-only"]])
    assert [item for item, _ in fused] == ["both", "lexical-only", "vector-only"]
    assert fused[0][1] > fused[1][1]


def test_rrf_deduplicates_within_a_ranking():
    fused = rrf_fuse([["a", "a", "b"]], k=60)
    assert [item for item, _ in fused] == ["a", "b"]


def test_rrf_weights_and_validation():
    fused = rrf_fuse([["a"], ["b"]], weights=[2.0, 1.0])
    assert [item for item, _ in fused] == ["a", "b"]
    try:
        rrf_fuse([["a"]], k=0)
    except ValueError:
        pass
    else:
        raise AssertionError("k=0 must be rejected")
    try:
        rrf_fuse([["a"]], weights=[1.0, 2.0])
    except ValueError:
        pass
    else:
        raise AssertionError("weight length must be checked")
