"""Command line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .program.gate import evaluate_gate
from .program.report import gate_report, hara_report, interface_report, traceability_report
from .validation.harness import run_campaign


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="adaskit",
        description="L2 ADAS feature set with ASPICE-style execution artifacts.",
    )
    parser.add_argument(
        "command",
        choices=["validate", "trace", "gate", "hara", "icd", "all", "r157"],
        help="validate: run the SIL campaign | trace: traceability matrix | "
             "gate: production-readiness decision | hara: hazard analysis | icd: interfaces | "
             "r157: official UN R157 scenarios in esmini",
    )
    parser.add_argument("--out", metavar="DIR", help="write reports to this directory")
    parser.add_argument("--cache", metavar="DIR", default=".r157",
                        help="r157: where esmini and the scenarios are kept")
    parser.add_argument("--check", metavar="FILE",
                        help="r157: exit 1 if any verdict differs from this summary file")
    args = parser.parse_args(argv)

    if args.command == "r157":
        return _r157(args)

    if args.command in ("hara", "icd"):
        text = hara_report() if args.command == "hara" else interface_report()
        _emit(text, args.out, f"{args.command}.md")
        return 0

    campaign = run_campaign()
    decision = evaluate_gate(campaign)

    if args.command in ("validate", "all"):
        for result in campaign:
            mark = "PASS" if result.passed else "FAIL"
            print(f"[{mark}] {result.scenario.id} {result.scenario.name}")
            for criterion in result.results:
                sub = "ok " if criterion.passed else "NOK"
                print(f"       {sub} {criterion.requirement}: "
                      f"{criterion.measured} (limit {criterion.limit})")
    if args.command in ("trace", "all"):
        _emit(traceability_report(decision), args.out, "traceability.md")
    if args.command in ("gate", "all"):
        _emit(gate_report(decision, campaign), args.out, "gate.md")
    if args.command == "all":
        _emit(hara_report(), args.out, "hara.md")
        _emit(interface_report(), args.out, "icd.md")

    print(f"\nGate decision: {'GO' if decision.go else 'NO-GO'}")
    return 0 if decision.go else 1


def _r157(args: argparse.Namespace) -> int:
    from .r157.report import markdown, summary
    from .r157.runner import run_all, sweep_cut_in
    from .r157.tools import ensure

    library, package = ensure(Path(args.cache).resolve())
    results, sweep = run_all(library, package), sweep_cut_in(library, package)
    found = summary(results, sweep)
    _emit(markdown(results, sweep), args.out, "r157-report.md")
    if args.out:
        _emit(json.dumps(found, indent=1) + "\n", args.out, "r157-summary.json")
    if args.check:
        expected = json.loads(Path(args.check).read_text(encoding="utf-8"))
        changed = [f"{k} {s}: {expected.get(k, {}).get(s)} -> {found.get(k, {}).get(s)}"
                   for k in sorted(expected | found)
                   for s in sorted(expected.get(k, {}) | found.get(k, {}))
                   if expected.get(k, {}).get(s) != found.get(k, {}).get(s)]
        print("\n".join(changed) or f"all verdicts match {args.check}")
        return 1 if changed else 0
    return 0


def _emit(text: str, out_dir: str | None, filename: str) -> None:
    if out_dir:
        path = Path(out_dir)
        path.mkdir(parents=True, exist_ok=True)
        (path / filename).write_text(text, encoding="utf-8")
        print(f"wrote {path / filename}")
    else:
        print(text)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
