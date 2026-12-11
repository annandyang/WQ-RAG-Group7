"""Restore controlled development evidence from the team's frozen Chroma index."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3


def chunk_id(metadata, text):
    """Use the same canonical identifier as the fixed-evidence export."""
    payload = json.dumps(
        {"metadata": metadata, "text": text},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return sha256(payload.encode("utf-8")).hexdigest()[:24]


def read_evidence(connection, evidence_ref):
    source = evidence_ref["source_id"]
    expected_id = evidence_ref["chunk_id"]
    rows = connection.execute(
        "SELECT id FROM embedding_metadata WHERE key = 'source' AND string_value = ?",
        (source,),
    )
    matches = []
    for (embedding_id,) in rows:
        fields = connection.execute(
            "SELECT key, string_value, int_value, float_value, bool_value "
            "FROM embedding_metadata WHERE id = ?",
            (embedding_id,),
        )
        text = None
        metadata = {}
        for key, string, integer, number, boolean in fields:
            if key == "chroma:document":
                text = string
                continue
            value = next((v for v in (string, integer, number) if v is not None), None)
            if boolean is not None:
                value = bool(boolean)
            if value is not None:
                metadata[key] = str(value)
        if text and metadata.get("source") == source and chunk_id(metadata, text) == expected_id:
            matches.append({"source_id": source, "chunk_id": expected_id, "text": text,
                            "metadata": metadata, "rank": evidence_ref["rank"]})
    if len(matches) != 1:
        raise ValueError(f"Expected one frozen chunk for {source} / {expected_id}; found {len(matches)}")
    return matches[0]


def materialize(recipe_path, index_path):
    """Read the recipe and reconstruct verified evidence without changing the index."""
    pairs = json.loads(Path(recipe_path).read_text(encoding="utf-8"))
    index = Path(index_path)
    if index.is_dir():
        index = index / "chroma.sqlite3"
    database = index.resolve(strict=True)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as connection:
        for pair in pairs:
            reference = pair.get("dev_reference")
            if reference is None:
                continue
            evidence = read_evidence(connection, reference.pop("evidence_ref"))
            rule = reference["rule"]
            if rule["source_id"] != evidence["source_id"] or rule["exact_quote"] not in evidence["text"]:
                raise ValueError(f"Reference rule does not match verified evidence for {pair['pair_id']}")
            reference["evidence"] = evidence
    return pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recipe", type=Path, required=True)
    parser.add_argument("--index", type=Path, required=True, help="Frozen Chroma directory or SQLite file")
    parser.add_argument("--out", type=Path, required=True, help="New spec file; existing files are preserved")
    args = parser.parse_args()
    try:
        result = materialize(args.recipe, args.index)
        content = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        with args.out.open("x", encoding="utf-8", newline="\n") as output:
            output.write(content)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(f"Materialized {len(result)} controlled pairs in {args.out}")


if __name__ == "__main__":
    main()
