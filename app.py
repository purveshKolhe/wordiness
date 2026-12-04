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

MAX_WORD_LEN = 16  # A 4x4 grid has 16 cells, so no valid path can exceed 16 letters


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


def is_ascii_alpha(text: str) -> bool:
    return bool(text) and text.isascii() and text.isalpha()


def parse_word_list(req) -> tuple[set[str], dict, str | None]:
    """
    Reads accepted words from an uploaded .txt file or textarea (one word per line).
    Filters out gibberish (numbers/special characters) and words longer than 16 letters.
    Returns (valid_words, stats, error_message).
    """
    raw_text = ""
    uploaded = req.files.get("word_file")
    if uploaded and uploaded.filename:
        raw_bytes = uploaded.read()
        if b"\x00" in raw_bytes:
            return set(), {}, "Uploaded file appears to be binary or corrupted. Please upload a plain .txt file."
        try:
            raw_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return set(), {}, "Uploaded file is not valid UTF-8 text. Please upload a plain .txt file."
    else:
        raw_text = req.form.get("word_text", "")

    if not raw_text.strip():
        return set(), {}, "Please provide an accepted word list (upload a .txt file or type words one per line)."

    words: set[str] = set()
    skipped_invalid = 0
    skipped_too_long = 0

    for line in raw_text.splitlines():
        w = line.strip().upper()
        if not w:
            continue
        if not is_ascii_alpha(w):
            skipped_invalid += 1
            continue
        if len(w) > MAX_WORD_LEN:
            skipped_too_long += 1
            continue
        words.add(w)

    stats = {
        "skipped_invalid": skipped_invalid,
        "skipped_too_long": skipped_too_long,
    }

    if not words:
        reasons = []
        if skipped_invalid:
            reasons.append(f"{skipped_invalid} line(s) contained numbers, spaces, or special characters")
        if skipped_too_long:
            reasons.append(f"{skipped_too_long} word(s) exceeded 16 letters (impossible on a 4×4 board)")
        detail = "; ".join(reasons)
        return set(), stats, f"No valid A–Z words found ({detail})."

    return words, stats, None


def build_notice(stats: dict) -> str | None:
    parts = []
    if stats.get("skipped_invalid"):
        parts.append(f"ignored {stats['skipped_invalid']} non-alphabetic line(s)")
    if stats.get("skipped_too_long"):
        parts.append(f"ignored {stats['skipped_too_long']} word(s) longer than 16 letters")
    if not parts:
        return None
    return "Note: " + " and ".join(parts) + "."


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
    words, stats, err = parse_word_list(request)
    if err:
        return jsonify({"error": err}), 400

    grid_raw = "".join(request.form.get("grid", "").split()).upper()
    if not grid_raw:
        return jsonify({"error": "Please enter all 16 letters for the 4×4 grid."}), 400
    if not is_ascii_alpha(grid_raw):
        return jsonify({"error": "Grid can only contain letters A–Z (no numbers or special characters)."}), 400
    if len(grid_raw) < 16:
        return jsonify({"error": f"Grid is incomplete: expected 16 letters for a 4×4 board, got {len(grid_raw)}."}), 400
    if len(grid_raw) > 16:
        return jsonify({"error": f"Grid exceeds 16 characters: expected 16 letters for a 4×4 board, got {len(grid_raw)}."}), 400

    grid = [list(grid_raw[i : i + 4]) for i in range(0, 16, 4)]
    trie = build_trie(words)
    results = solve_board(grid, trie)
    total_score = sum(item["score"] for item in results)

    return jsonify({
        "grid": grid,
        "words": results,
        "word_count": len(results),
        "total_score": total_score,
        "dictionary_size": len(words),
        "notice": build_notice(stats),
    })


@app.route("/api/generate", methods=["POST"])
def api_generate():
    words, stats, err = parse_word_list(request)
    if err:
        return jsonify({"error": err}), 400

    try:
        min_words = int(request.form.get("min_words", "8"))
        if min_words < 1:
            raise ValueError
    except ValueError:
        return jsonify({"error": "Minimum required words must be a positive integer."}), 400

    # Instant check: avoid running 3,000 doomed attempts if target exceeds dictionary size
    if min_words > len(words):
        return jsonify({
            "error": f"Impossible target: requested at least {min_words} words, "
                     f"but the accepted word list only has {len(words)} valid word(s) (1–16 letters)."
        }), 400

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
                "notice": build_notice(stats),
            })

    return jsonify({
        "error": f"Could not generate a board with at least {min_words} valid words in {max_attempts} attempts. "
                 "Try lowering the minimum word count or supplying a larger word list."
    }), 422


if __name__ == "__main__":
    app.run(debug=True, port=5001)
