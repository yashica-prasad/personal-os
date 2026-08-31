from __future__ import annotations

from personal_os.ingest.metadata import infer_type, parse_html

HTML = """
<html><head>
<title>Fallback Title</title>
<meta property="og:title" content="A Great Paper on Matching Engines">
<meta name="description" content="   How hardware accelerates
   order matching.  ">
</head><body>hi</body></html>
"""


def test_parse_html_prefers_og_title_and_cleans_description():
    meta = parse_html("https://example.com/paper", HTML)
    assert meta.title == "A Great Paper on Matching Engines"
    assert meta.description == "How hardware accelerates order matching."
    assert meta.resource_type == "article"


def test_parse_html_falls_back_to_title_tag():
    meta = parse_html("https://example.com", "<html><head><title>Only Title</title></head></html>")
    assert meta.title == "Only Title"
    assert meta.description is None


def test_infer_type_from_url():
    assert infer_type("https://github.com/torvalds/linux") == "repo"
    assert infer_type("https://www.youtube.com/watch?v=abc") == "video"
    assert infer_type("https://youtu.be/abc") == "video"
    assert infer_type("https://arxiv.org/abs/2401.00001") == "paper"
    assert infer_type("https://example.com/whitepaper.pdf") == "paper"
    assert infer_type("https://blog.example.com/post") == "article"
