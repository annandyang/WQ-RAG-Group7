"""Read a prepared case and print the guarded report."""

import argparse
import json
from pathlib import Path
import sys
from urllib.error import URLError

from wqverify.common import index_cases, load
from wqverify.evaluation import results
from wqverify.protocol import check_lock, local_tags

from .confidence_clarification import generate_local_with_clarification
from .local_explainer import generate_local
from .report import build_report, render_text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--cases", type=Path, help="Prepared case list from wqverify prepare")
    source.add_argument("--seal", type=Path, help="Existing frozen WQ-RAG run inputs")
    parser.add_argument("--kind", choices=("real", "controlled"), default="real")
    parser.add_argument("--case-id", required=True)
    narrative = parser.add_mutually_exclusive_group()
    narrative.add_argument("--run-dir", type=Path, help="Attach a candidate from a verified frozen run")
    narrative.add_argument("--generate-local", action="store_true", help="Generate new narrative with local Ollama")
    parser.add_argument("--clarify-confidence", action="store_true",
                        help="Apply the isolated confidence-wording check during local generation")
    parser.add_argument("--version", choices=("check", "repair"), default="repair")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args()
    if (args.run_dir or args.generate_local) and not args.seal:
        parser.error("--run-dir and --generate-local each require --seal")
    if args.clarify_confidence and not args.generate_local:
        parser.error("--clarify-confidence requires --generate-local")

    cases, run, policy = None, None, None
    if args.run_dir:
        check_lock(args.seal)
        cases, run = results(args.seal, args.kind, args.run_dir)
        policy = load(args.seal / "policy.json")
    elif args.seal:
        check_lock(args.seal)
        cases = load(args.seal / f"{args.kind}.json")
    else:
        cases = load(args.cases)

    case = index_cases(cases).get(args.case_id)
    if case is None:
        parser.error(f"unknown case ID {args.case_id}")
    state = index_cases(run)[args.case_id]["versions"][args.version] if run is not None else None
    report = build_report(case, state, policy=policy)
    if args.generate_local:
        policy = load(args.seal / "policy.json")
        if policy["ollama_url"].rstrip("/") != "http://127.0.0.1:11434":
            parser.error("--generate-local requires the local Ollama endpoint")
        try:
            model = local_tags(policy["ollama_url"], policy["model"])
            if model["digest"] != load(args.seal / "LOCK.json")["model"]["digest"]:
                parser.error("local model digest differs from seal")
            if args.clarify_confidence:
                report, clarified = generate_local_with_clarification(case, policy)
                if clarified:
                    print("Confidence wording clarified from the existing abstention.", file=sys.stderr)
            else:
                report = generate_local(case, policy)
        except (URLError, TimeoutError):
            print("Local inference unavailable. Showing the confirmed input facts.", file=sys.stderr)
    if args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(render_text(report))


if __name__ == "__main__":
    main()
