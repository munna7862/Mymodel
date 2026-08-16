"""Unit tests for ContentCleanser, Boilerplate Stripper & TextDensityScorer (Suite 21.2)."""

import pytest

from nova.scraping.cleanser import ContentCleanser, TextDensityScorer
from nova.scraping.schemas import ScrapedDocument


def test_tc_21_2_01_clean_html_headings_paragraphs_lists():
    """TC-21.2.01: Clean rich HTML into structured Markdown preserving hierarchies."""
    html = """
    <html>
      <head><title>Transformer Networks</title></head>
      <body>
        <h1>Deep Learning Architectures</h1>
        <p>Transformers utilize <b>self-attention</b> mechanisms to model dependencies.</p>
        <h2>Key Components</h2>
        <ul>
          <li>Multi-Head Attention</li>
          <li>Feed-Forward Layers</li>
          <li>Layer Normalization</li>
        </ul>
      </body>
    </html>
    """
    doc = ScrapedDocument(url="https://ai.example/transformers", status_code=200, raw_content=html)
    cleanser = ContentCleanser()
    cleaned = cleanser.clean_document(doc)

    assert cleaned.title == "Transformer Networks"
    assert "# Deep Learning Architectures" in cleaned.markdown_content
    assert "## Key Components" in cleaned.markdown_content
    assert "**self-attention**" in cleaned.markdown_content
    assert "* Multi-Head Attention" in cleaned.markdown_content
    assert len(cleaned.extracted_headings) == 2
    assert cleaned.extracted_headings[0].text == "Deep Learning Architectures"
    assert cleaned.extracted_headings[1].text == "Key Components"


def test_tc_21_2_02_strip_boilerplate_nav_scripts_cookie_banners():
    """TC-21.2.02: Strip boilerplate elements (nav, header, footer, script, style, cookie banner)."""
    html = """
    <html>
      <body>
        <nav><a href="/home">Home</a> <a href="/login">Login</a></nav>
        <header><div>Header Brand</div></header>
        <div class="cookie-consent-modal">
          <p>We use cookies to improve your experience. <button>Accept</button></p>
        </div>
        <main>
          <h1>Actual Article Content</h1>
          <p>This is the substantive knowledge text that should be indexed into memory.</p>
        </main>
        <script>console.log("tracker");</script>
        <footer><p>Copyright 2026</p></footer>
      </body>
    </html>
    """
    doc = ScrapedDocument(url="https://news.example/article", status_code=200, raw_content=html)
    cleanser = ContentCleanser()
    cleaned = cleanser.clean_document(doc)

    assert "Actual Article Content" in cleaned.markdown_content
    assert "substantive knowledge text" in cleaned.markdown_content
    # Boilerplate removed
    assert "cookie-consent" not in cleaned.markdown_content
    assert "console.log" not in cleaned.markdown_content
    assert "Header Brand" not in cleaned.markdown_content
    assert "Copyright 2026" not in cleaned.markdown_content


def test_tc_21_2_03_preserve_code_blocks_and_tables():
    """TC-21.2.03: Preserve code blocks and HTML tables in markdown syntax."""
    html = """
    <html>
      <body>
        <h1>Benchmark Results</h1>
        <pre><code>def compute_loss(y_true, y_pred):
    return ((y_true - y_pred) ** 2).mean()</code></pre>
        <table>
          <thead>
            <tr><th>Model</th><th>Accuracy</th><th>Latency (ms)</th></tr>
          </thead>
          <tbody>
            <tr><td>Nova-3B</td><td>94.2%</td><td>12.5</td></tr>
            <tr><td>Baseline</td><td>89.1%</td><td>25.0</td></tr>
          </tbody>
        </table>
      </body>
    </html>
    """
    doc = ScrapedDocument(url="https://eval.example/benchmarks", status_code=200, raw_content=html)
    cleanser = ContentCleanser()
    cleaned = cleanser.clean_document(doc)

    assert "```\ndef compute_loss(y_true, y_pred):" in cleaned.markdown_content
    assert "| Model | Accuracy | Latency (ms) |" in cleaned.markdown_content
    assert "| --- | --- | --- |" in cleaned.markdown_content
    assert "| Nova-3B | 94.2% | 12.5 |" in cleaned.markdown_content


def test_tc_21_2_04_text_density_pruning():
    """TC-21.2.04: Text-density scoring prunes dense link navigation clusters."""
    html = """
    <html>
      <body>
        <div class="sidebar-links">
          <a href="/1">Link 1</a>
          <a href="/2">Link 2</a>
          <a href="/3">Link 3</a>
          <a href="/4">Link 4</a>
          <a href="/5">Link 5</a>
        </div>
        <article>
          <h1>Real Topic</h1>
          <p>Substantial continuous paragraph of text explaining the cognitive architecture in high fidelity.</p>
        </article>
      </body>
    </html>
    """
    doc = ScrapedDocument(url="https://site.org/page", status_code=200, raw_content=html)
    cleanser = ContentCleanser()
    cleaned = cleanser.clean_document(doc)

    assert "Real Topic" in cleaned.markdown_content
    assert "Substantial continuous paragraph" in cleaned.markdown_content
    # Sidebar links pruned
    assert "Link 1" not in cleaned.markdown_content


def test_tc_21_2_05_empty_html_document():
    """TC-21.2.05: Empty HTML document returns empty CleanedContent gracefully."""
    doc = ScrapedDocument(url="https://empty.org", status_code=200, raw_content="")
    cleanser = ContentCleanser()
    cleaned = cleanser.clean_document(doc)

    assert cleaned.markdown_content == ""
    assert cleaned.plain_text == ""
    assert cleaned.raw_char_count == 0


def test_tc_21_2_06_malformed_html_resilience():
    """TC-21.2.06: Malformed HTML with unclosed tags handled gracefully."""
    broken_html = "<div><h1>Broken Header<p>Paragraph without closing tags<b>Bold text"
    doc = ScrapedDocument(url="https://broken.org", status_code=200, raw_content=broken_html)
    cleanser = ContentCleanser()
    cleaned = cleanser.clean_document(doc)

    assert "Broken Header" in cleaned.markdown_content
    assert "Bold text" in cleaned.markdown_content
