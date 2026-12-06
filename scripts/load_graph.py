"""Download PrimeKG, keep the clinical slice, and load it into Neo4j."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from time import monotonic, sleep

from neo4j.exceptions import Neo4jError, ServiceUnavailable, SessionExpired

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cdss.config import get_settings
from cdss.graph.load import database_graph_counts, ensure_source_files, expected_graph_counts, filter_primekg, load_into_neo4j


def wait_for_graph(conn, expected, wait_seconds):
    deadline = monotonic() + wait_seconds
    waiting = False
    while True:
        try:
            return database_graph_counts(*conn, expected)
        except (ServiceUnavailable, SessionExpired):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise
            if not waiting:
                print("Waiting for Neo4j Bolt to accept queries…", flush=True)
                waiting = True
            sleep(min(2, remaining))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-slice", action="store_true", help="Import the checked-in clinical JSONL files without downloading PrimeKG.")
    parser.add_argument("--ensure", action="store_true", help="Verify the configured graph and import the slice if any relationship types are incomplete.")
    parser.add_argument("--wait", type=int, default=0, metavar="SECONDS", help="Retry transient Bolt connection failures before importing.")
    args = parser.parse_args()
    if args.wait < 0:
        parser.error("--wait must be non-negative")
    settings = get_settings()
    if not args.from_slice and not (args.ensure and (settings.primekg_dir / "summary.json").exists()):
        nodes, edges = ensure_source_files(settings.primekg_dir)
        summary = filter_primekg(nodes, edges, settings.primekg_dir)
        print(summary)
    if not settings.neo4j_password:
        print("NEO4J_PASSWORD is empty. The clinical slice is on disk. Neo4j was not loaded.")
        return
    expected = expected_graph_counts(settings.primekg_dir)
    conn = (settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
    if args.ensure:
        actual = wait_for_graph(conn, expected, args.wait)
        if all(actual[kind] >= count for kind, count in expected.items()):
            print(f"Neo4j relationships verified: {actual}")
            return
        print(f"Neo4j relationship counts incomplete: {actual}; importing slice.")
    load_into_neo4j(settings.primekg_dir, *conn)
    actual = database_graph_counts(*conn, expected)
    if any(actual[kind] < count for kind, count in expected.items()):
        raise SystemExit(f"Neo4j load incomplete: expected {expected}, found {actual}.")
    print(f"Neo4j relationships verified: {actual}")


if __name__ == "__main__":
    try:
        main()
    except (Neo4jError, ServiceUnavailable, SessionExpired) as exc:
        sys.exit(f"Neo4j check failed ({type(exc).__name__}): {exc}")
