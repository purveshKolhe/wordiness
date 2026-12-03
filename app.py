from __future__ import annotations

import random
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

# Weighted English letter frequencies so random boards have realistic vowel/consonant ratios
LETTERS = list("ETAOINSHRDLCUMWFGYPBVKJXQZ")
WEIGHTS = [12, 9, 8, 8, 7, 7, 6, 6, 6, 4, 4, 3, 3, 2, 2, 2, 2, 2, 2, 2, 1, 1, 1, 1, 1, 1]

# All 8 neighbouring directions (horizontal, vertical, diagonal)
DIRECTIONS = [
    (-1, -1), (-1, 0), (-1, 1),
    (0, -1),           (0, 1),
    (1, -1),  (1, 0),  (1, 1),
]


class TrieNode:
    __slots__ = ("children", "is_word")

    def __init__(self) -> None:
        self.children: dict[str, TrieNode] = {}
        self.is_word: bool = False


def build_trie(words: set[str]) -> TrieNode:
    """Builds a prefix tree (Trie) from the accepted word list for fast pruning."""
    root = TrieNode()
    for word in words:
        node = root
        for ch in word:
            if ch not in node.children:
                node.children[ch] = TrieNode()
            node = node.children[ch]
        node.is_word = True
    return root


def parse_word_list(req) -> set[str]:
    """Reads accepted words from an uploaded .txt file or textarea (one word per line)."""
    raw_text = ""
    uploaded = req.files.get("word_file")
    if uploaded and uploaded.filename:
        raw_text = uploaded.read().decode("utf-8", errors="ignore")
    else:
        raw_text = req.form.get("word_text", "")

    words: set[str] = set()
    for line in raw_text.splitlines():
        w = line.strip().upper()
        if w and w.isalpha():
            words.add(w)
    return words


def score_word(word: str) -> int:
    """Scoring formula: len(word) * 100."""
    return len(word) * 100


def solve_board(grid: list[list[str]], trie: TrieNode) -> list[dict]:
    """
    Finds every valid word on a 4x4 grid by moving to neighbouring letters
    without reusing the same cell within a single word.
    """
    found_paths: dict[str, list[list[int]]] = {}
    visited = [[False] * 4 for _ in range(4)]

    def dfs(r: int, c: int, node: TrieNode, chars: list[str], coords: list[list[int]]) -> None:
        ch = grid[r][c]
        if ch not in node.children:
            return

        next_node = node.children[ch]
        visited[r][c] = True
        chars.append(ch)
        coords.append([r, c])

        if next_node.is_word:
            word = "".join(chars)
            if word not in found_paths:
                found_paths[word] = [pair[:] for pair in coords]

        for dr, dc in DIRECTIONS:
            nr, nc = r + dr, c + dc
            if 0 <= nr < 4 and 0 <= nc < 4 and not visited[nr][nc]:
                dfs(nr, nc, next_node, chars, coords)

        coords.pop()
        chars.pop()
        visited[r][c] = False

    for r in range(4):
        for c in range(4):
            dfs(r, c, trie, [], [])

    sorted_words = sorted(found_paths.keys(), key=lambda w: (-len(w), w))
    return [
        {
            "word": w,
            "length": len(w),
            "score": score_word(w),
            "path": found_paths[w],
        }
        for w in sorted_words
    ]


def generate_random_grid() -> list[list[str]]:
    flat = random.choices(LETTERS, weights=WEIGHTS, k=16)
    return [flat[i : i + 4] for i in range(0, 16, 4)]


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/solve", methods=["POST"])
def api_solve():
    words = parse_word_list(request)
    if not words:
        return jsonify({"error": "Please provide an accepted word list (upload a .txt file or type words one per line)."}), 400

    grid_raw = request.form.get("grid", "").strip().upper()
    letters = [ch for ch in grid_raw if ch.isalpha()]
    if len(letters) != 16:
        return jsonify({"error": "Please enter all 16 letters for the 4×4 grid."}), 400

    grid = [letters[i : i + 4] for i in range(0, 16, 4)]
    trie = build_trie(words)
    results = solve_board(grid, trie)
    total_score = sum(item["score"] for item in results)

    return jsonify({
        "grid": grid,
        "words": results,
        "word_count": len(results),
        "total_score": total_score,
        "dictionary_size": len(words),
    })


@app.route("/api/generate", methods=["POST"])
def api_generate():
    words = parse_word_list(request)
    if not words:
        return jsonify({"error": "Please provide an accepted word list (upload a .txt file or type words one per line)."}), 400

    try:
        min_words = int(request.form.get("min_words", "8"))
        if min_words < 1:
            raise ValueError
    except ValueError:
        return jsonify({"error": "Minimum required words must be a positive integer."}), 400

    trie = build_trie(words)
    max_attempts = 3000

    for attempt in range(1, max_attempts + 1):
        grid = generate_random_grid()
        results = solve_board(grid, trie)
        if len(results) >= min_words:
            total_score = sum(item["score"] for item in results)
            return jsonify({
                "grid": grid,
                "words": results,
                "word_count": len(results),
                "total_score": total_score,
                "attempts": attempt,
                "rejected": attempt - 1,
                "dictionary_size": len(words),
            })

    return jsonify({
        "error": f"Could not generate a board with at least {min_words} valid words in {max_attempts} attempts. "
                 "Try lowering the minimum word count or supplying a larger word list."
    }), 422


if __name__ == "__main__":
    app.run(debug=True, port=5000)
