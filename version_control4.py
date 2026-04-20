import re
import argparse
from pydriller import Repository
from pydriller.metrics.process.change_set import ChangeSet

# ── Configuration ─────────────────────────────────────────────────────────────

ISSUE_IDS = [
    "CAMEL-180",
    "CAMEL-321",
    "CAMEL-1818",
    "CAMEL-3214",
    "CAMEL-18065",
]

# Pre-compile one pattern that matches any of the issue IDs (word-boundary aware
# so "CAMEL-1818" does not accidentally match "CAMEL-18180").
ISSUE_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(i) for i in ISSUE_IDS) + r")\b",
    re.IGNORECASE,
)

# Change types that count as "file touched"
from pydriller.domain.commit import ModificationType

COUNTED_CHANGE_TYPES = {
    ModificationType.ADD,
    ModificationType.MODIFY,
    ModificationType.DELETE,
}

# ── Helpers ───────────────────────────────────────────────────────────────────

def dmm_score(commit) -> float | None:
    """
    Return the average of the three DMM delta scores for a commit.
    PyDriller exposes:
        commit.dmm_unit_size        (float or None)
        commit.dmm_unit_complexity  (float or None)
        commit.dmm_unit_interfacing (float or None)
    Returns None if all three are unavailable (e.g. pure binary commits).
    """
    values = []
    for attr in ("dmm_unit_size", "dmm_unit_complexity", "dmm_unit_interfacing"):
        v = getattr(commit, attr, None)
        if v is not None:
            values.append(v)
    return sum(values) / len(values) if values else None


def file_paths(commit) -> set[str]:
    """
    Return the set of unique file paths touched by a commit
    (only ADD / MODIFY / DELETE — ignores renames counted as copy+delete).
    """
    paths = set()
    for mod in commit.modified_files:
        if mod.change_type in COUNTED_CHANGE_TYPES:
            # Use new_path when available, fall back to old_path for deletions
            path = mod.new_path or mod.old_path
            if path:
                paths.add(path)
    return paths

# ── Main ──────────────────────────────────────────────────────────────────────

def main(repo_path: str) -> None:
    print(f"Scanning repository: {repo_path}")
    print(f"Looking for issues : {', '.join(ISSUE_IDS)}\n")

    seen_hashes: set[str] = set()          # deduplicate commits
    total_unique_files: set[str] = set()   # unique file paths across all commits
    dmm_scores: list[float] = []           # one entry per commit that has a DMM score

    for commit in Repository(repo_path).traverse_commits():
        msg = commit.msg or ""
        if not ISSUE_PATTERN.search(msg):
            continue                        # not related to our issues

        if commit.hash in seen_hashes:
            continue                        # already counted (merge duplicates)
        seen_hashes.add(commit.hash)

        # ── files ──
        paths = file_paths(commit)
        total_unique_files.update(paths)

        # ── DMM ──
        score = dmm_score(commit)
        if score is not None:
            dmm_scores.append(score)

        print(f"  [{commit.hash[:10]}] {msg.splitlines()[0][:80]}")
        print(f"           files={len(paths)}  dmm={score:.4f}" if score is not None
              else f"           files={len(paths)}  dmm=N/A")

    # ── Aggregates ────────────────────────────────────────────────────────────
    total_commits = len(seen_hashes)

    if total_commits == 0:
        print("\nNo matching commits found. "
              "Check the issue IDs and that the repo path is correct.")
        return

    avg_files = len(total_unique_files) / total_commits
    avg_dmm   = sum(dmm_scores) / len(dmm_scores) if dmm_scores else float("nan")

    print("\n" + "=" * 50)
    print(f"Total Commits analysed:        {total_commits}")
    print(f"Average number of files changed: {avg_files:.2f}")
    print(f"Average DMM metrics:             {avg_dmm:.4f}")
    print("=" * 50)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Analyse CAMEL issue commits with PyDriller."
    )
    parser.add_argument(
        "--repo",
        required=True,
        help="Local path to the Apache Camel git repository.",
    )
    args = parser.parse_args()
    main(args.repo)