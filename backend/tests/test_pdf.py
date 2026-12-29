from apps.ingest.pdf_assemble import assemble


def test_drop_caps_rejoin_their_word_and_large_titles_are_not_captions():
    def row(x0, y0, x1, size, text):
        return [x0, y0, x1, y0 + size, size, 72, 523, 0, text, []]

    filler = [row(72, 450 + 20 * i, 523, 13, "the man walked on and then he sat down again.") for i in range(8)]
    lines = [
        row(121, 334, 523, 13, "r. and Mrs. Dursley were proud to say"),
        row(121, 354, 523, 13, "that they were perfectly normal, thank you"),
        row(72, 334, 118, 44, "M"),
        row(72, 375, 523, 13, "very much indeed."),
        *filler,
    ]
    page = {"w": 595, "h": 842, "ocr": False, "conf": 1.0, "figs": [], "lines": lines}
    document = assemble([page], [], {})
    text = " ".join(block.text for block in document.blocks)
    assert "Mr. and Mrs. Dursley were proud to say that they were perfectly normal" in text
