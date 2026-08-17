from __future__ import annotations

import json

import app.main as main


def test_semantic_search_does_not_require_literal_word_overlap(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.db")
    main.initialise_database()

    with main.get_connection() as connection:
        connection.executemany(
            "INSERT INTO chunks (filename, content, embedding) VALUES (?, ?, ?)",
            [
                ("cv.pdf", "Yazılım deneyimi ve eğitim", json.dumps([1.0, 0.0])),
                ("recipe.pdf", "Yemek tarifi", json.dumps([0.0, 1.0])),
            ],
        )

    monkeypatch.setattr(main, "embed_texts", lambda texts: [[0.9, 0.1] for _ in texts])

    rows = main.find_relevant_chunks("Bu özgeçmişin ana fikri nedir?", limit=1)

    assert rows[0]["filename"] == "cv.pdf"
