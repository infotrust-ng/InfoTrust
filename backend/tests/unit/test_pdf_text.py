import pytest

from app.services import fetcher, pdf_text
from app.services.pdf_text import PdfRejected, extract_pdf_text, pdf_title
from pdf_fixtures import line, make_pdf, text_at

COLUMNS = (40, 100, 220, 420, 480)


def ruled(*ys):
    return [line(40, y, 480, y) for y in ys] + [line(x, ys[0], x, ys[-1]) for x in COLUMNS]


HEADER = [text_at(x, 705, word) for x, word in zip((45, 105, 225, 425), ("PARTY", "POSITION", "NAME", "AGE"))]


def test_wrapped_name_stays_with_its_own_person_in_a_stacked_cell():
    page = [*ruled(720, 700, 640), *HEADER, text_at(45, 688, "XYZ"),
            text_at(105, 688, "President"), line(105, 682, 215, 682), text_at(105, 670, "Vice-"), text_at(105, 656, "President"),
            # The first name wraps, so its second line is level with the next person's other cells.
            text_at(225, 688, "FIRST PERSON"), text_at(225, 670, "LONGNAME"), line(225, 664, 415, 664), text_at(225, 650, "SECOND PERSON"),
            text_at(425, 688, "66"), line(425, 682, 475, 682), text_at(425, 670, "37"),
            "q 0.8 0.6 -0.6 0.8 100 300 cm " + text_at(0, 0, "WATERMARK", 90) + " Q",
            text_at(45, 600, "Signed")]
    assert extract_pdf_text(make_pdf(page)).split("\n") == [
        "PARTY | POSITION | NAME | AGE",
        "XYZ | President | FIRST PERSON LONGNAME | 66",
        "XYZ | Vice-President | SECOND PERSON | 37",
        "Signed",
    ]


def test_unequal_stacks_are_never_paired_by_guessing():
    page = [*ruled(720, 700, 640), *HEADER, text_at(45, 688, "XYZ"), text_at(105, 688, "Member"),
            text_at(225, 688, "ONE"), line(225, 682, 415, 682), text_at(225, 670, "TWO"), line(225, 664, 415, 664), text_at(225, 650, "THREE"),
            text_at(425, 688, "41"), line(425, 682, 475, 682), text_at(425, 670, "52")]
    assert extract_pdf_text(make_pdf(page)).split("\n")[1] == "XYZ | Member | ONE / TWO / THREE | 41 / 52"


def test_letter_pair_tightening_is_not_a_space():
    page = [*ruled(720, 700, 640), *HEADER, "BT /F1 10 Tf 225 688 Td [(Y) 300 (ABO)] TJ ET"]
    assert "YABO" in extract_pdf_text(make_pdf(page))


def test_page_without_text_is_marked_and_a_scan_yields_nothing():
    assert extract_pdf_text(make_pdf([text_at(40, 700, "Notice")], [])) == "Notice\n[Page 2: no readable text]"
    assert extract_pdf_text(make_pdf([], [])) == ""


@pytest.mark.parametrize("limit,value", [("MAX_PAGES", 1), ("MAX_TEXT_CHARS", 5), ("MAX_SECONDS", -1)])
def test_over_limit_documents_are_rejected_whole(monkeypatch, limit, value):
    monkeypatch.setattr(pdf_text, limit, value)
    with pytest.raises(PdfRejected) as rejected:
        extract_pdf_text(make_pdf([text_at(40, 700, "Notice one")], [text_at(40, 700, "Notice two")]))
    assert rejected.value.code == "PDF_TOO_LONG"


def test_title_prefers_a_descriptive_file_name():
    name = "9b209609-1e9e-428c-ae67-26b2b7973cec-final-list-lagos-senatorial-districts.pdf"
    assert pdf_title(f"https://h/{name}", "HEADING\nrow") == "Final List Lagos Senatorial Districts"
    assert pdf_title("https://h/doc1.pdf", "HEADING\nrow") == "HEADING"


@pytest.mark.parametrize("fetch,size,outcome", [
    (fetcher.fetch_url, 10, "UNSUPPORTED_CONTENT"),
    (fetcher.fetch_source_url, 3 * 1024 * 1024, None),
    (fetcher.fetch_source_url, fetcher.MAX_PDF_BYTES + 1, "TOO_LARGE"),
])
def test_only_source_fetches_accept_pdfs_within_the_size_limit(monkeypatch, fetch, size, outcome):
    class Response:
        status = 200

        def getheader(self, name):
            return "application/pdf" if name == "Content-Type" else None

        def read(self, limit):
            return b"x" * min(size, limit)

    class Connection:
        def __init__(self, *args): ...
        def request(self, *args, **kwargs): ...
        def getresponse(self): return Response()
        def close(self): ...

    monkeypatch.setattr(fetcher, "_PinnedHTTPSConnection", Connection)
    options = dict(allowed_domains=["h.example"], resolver=lambda *_: [(None, None, None, None, ("8.8.8.8", 443))])
    if outcome is None:
        assert len(fetch("https://h.example/a.pdf", **options).body) == size
    else:
        with pytest.raises(fetcher.FetchError) as error:
            fetch("https://h.example/a.pdf", **options)
        assert error.value.code == outcome


@pytest.mark.parametrize("text,expected", [
    ("SN | NAME OF CANDIDATE | PWD | AGE", True),
    ("Full Name      Phone Number", True),
    ("Name of activity | Start date | End date", False),
    ("Voters aged 18 and above may register. Bring your name and address.", False),
])
def test_lists_people_spots_personal_tables_only(text, expected):
    assert pdf_text.lists_people(text) is expected
