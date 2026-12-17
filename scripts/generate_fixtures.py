"""Regenerate every synthetic packet from its spec.

    uv run python scripts/generate_fixtures.py            # all cases
    uv run python scripts/generate_fixtures.py case_003   # one case

The output is deterministic; committed files must not change unless a spec or the generator
changed. Synthetic data only.
"""

import sys

from priorauth.synthetic.generate import CASES_DIR, generate_case, load_spec


def main(selected: list[str]) -> None:
    case_dirs = sorted(p for p in CASES_DIR.iterdir() if (p / "spec.yaml").exists())
    for case_dir in case_dirs:
        if selected and case_dir.name not in selected:
            continue
        spec = load_spec(case_dir)
        generate_case(spec, case_dir)
        print(f"{case_dir.name}: {len(spec.documents)} documents, {len(spec.facts)} labelled facts")


if __name__ == "__main__":
    main(sys.argv[1:])
