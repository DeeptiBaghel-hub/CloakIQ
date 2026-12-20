"""Turn real PDF / Word / text files into this project's document format, for testing on your own data.

  python -m app.convert handbook.pdf rules.docx --tenant acme --department general --out my_docs
  python -m app.convert salaries.pdf --tenant acme --department hr --roles hr --out my_docs

Writes my_docs/<tenant>/<title>.md with the title/department/roles front matter that ingestion expects.
Then evaluate on them:  python -m evals.run_answers --mode openai --data-dir my_docs --dataset my_questions.json
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from .extract import ExtractionError, extract_text
from .security import DEPARTMENTS, normalize_roles


def convert(path: Path, out_dir: Path, tenant: str, department: str, roles: list[str], title: str | None,
            force: bool = False) -> Path:
    extracted = extract_text(path.name, path.read_bytes())
    title = (title or extracted.title).replace(":", " ").strip()
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "document"
    target = out_dir / tenant / f"{slug}.md"
    if target.exists() and not force:
        raise FileExistsError(f"{target} already exists (use --force to overwrite)")
    target.parent.mkdir(parents=True, exist_ok=True)
    listed = normalize_roles(roles, department)
    front = f"---\ntitle: {title}\ndepartment: {department}\n" + (f"roles: {', '.join(listed)}\n" if listed else "") + "---\n\n"
    target.write_text(front + extracted.text + "\n", encoding="utf-8", newline="\n")
    where = f", {extracted.pages} pages" if extracted.pages else ""
    print(f"{path.name} -> {target}  ({extracted.words:,} words{where})")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--tenant", required=True, choices=["acme", "globex"], help="which demo company owns them")
    parser.add_argument("--department", default="general", choices=sorted(DEPARTMENTS))
    parser.add_argument("--roles", default="", help="optional comma-separated roles allowed to read, e.g. hr,finance")
    parser.add_argument("--title", help="title to use (only when converting a single file)")
    parser.add_argument("--out", type=Path, default=Path("my_docs"))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    if args.title and len(args.files) > 1:
        parser.error("--title can only be used with a single file")
    status = 0
    for path in args.files:
        try:
            convert(path, args.out, args.tenant, args.department, [r for r in args.roles.split(",") if r.strip()],
                    args.title, args.force)
        except (ExtractionError, ValueError, FileExistsError, OSError) as exc:
            print(f"{path.name}: {exc}", file=sys.stderr)
            status = 1
    return status


if __name__ == "__main__":
    raise SystemExit(main())
