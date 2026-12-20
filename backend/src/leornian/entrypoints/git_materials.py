"""Import public repository manuals from a fixed commit in a local Git checkout."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from contextlib import nullcontext
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urlsplit
from uuid import UUID

import httpx


def git(root, *args):
    return subprocess.check_output(["git", "--no-optional-locks", "-C", str(root), *args])


def snapshot(root, commit, subdir):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Use the full Git commit hash")
    if not subdir or subdir.startswith(("/", "-")) or ".." in PurePosixPath(subdir).parts:
        raise ValueError("Choose a relative manuals folder")
    tree = git(root, "ls-tree", "-rz", "-l", commit, "--", subdir)
    files = {}
    for record in tree.split(b"\0"):
        if not record:
            continue
        meta, path = record.split(b"\t", 1)
        mode, kind, blob, size = meta.split()
        name = path.decode("utf-8")
        if (
            kind == b"blob"
            and mode in (b"100644", b"100755")
            and PurePosixPath(name).suffix.lower() in {".md", ".mdx", ".markdown"}
        ):
            if int(size) > 2_000_000:
                raise ValueError("Manual exceeds the material limit: " + name)
            files[name] = blob.decode()
    return files


def public_slug(url):
    match = re.fullmatch(
        r"(?:https://github\.com/|git@github\.com:)([\w.-]+/[\w.-]+?)(?:\.git)?/?", url
    )
    if not match:
        raise ValueError("Supply a GitHub checkout with its origin URL")
    return match[1]


def run(args, *, api_client=None):
    repo = Path(args.checkout).resolve()
    slug = public_slug(git(repo, "remote", "get-url", "origin").decode().strip())
    files = snapshot(repo, args.commit, args.folder)
    api = urlsplit(args.api)
    if (
        api.scheme != "http"
        or api.hostname not in {"127.0.0.1", "localhost", "::1"}
        or api.username
        or api.password
    ):
        raise ValueError("Use the local Leornian API")
    session = (
        nullcontext(api_client)
        if api_client is not None
        else httpx.Client(
            base_url=args.api,
            headers={"Authorization": "Bearer " + os.environ["LEORNIAN_STUDY_TOKEN"]},
            trust_env=False,
        )
    )
    with session as client:
        prior = {}
        after = ""
        while True:
            params = {"limit": 100, **({"after": after} if after else {})}
            rows = (
                client.get(f"/v1/goals/{args.goal}/materials", params=params)
                .raise_for_status()
                .json()
            )
            for row in rows:
                match = re.fullmatch(
                    re.escape(f"https://github.com/{slug}/blob/") + r"([0-9a-f]{40})/(.+)",
                    row["source_url"],
                )
                if match:
                    from urllib.parse import unquote

                    path = unquote(match[2])
                    if path in prior:
                        raise ValueError("Multiple material series for " + path)
                    prior[path] = row
            if len(rows) < 100:
                break
            after = rows[-1]["document_id"]
        for path, blob in files.items():
            raw = git(repo, "cat-file", "blob", blob)
            text = raw.decode("utf-8-sig")
            original = prior.get(path)
            digest = hashlib.sha256(text.encode()).hexdigest()
            if original and original["content_digest"] == digest:
                continue
            print("update" if original else "add", path)
            if not args.apply:
                continue
            if original and (
                original["permission"]["status"] != "allowed"
                or not set(args.purpose) <= set(original["permission"]["purposes"])
            ):
                raise ValueError("Check this material's authorization before updating " + path)
            data = {
                "goal_id": str(args.goal),
                "source_url": f"https://github.com/{slug}/blob/{args.commit}/{quote(path)}",
                "title": path[-160:],
                "text": text,
                "format": "markdown",
                "authorized_use": True,
                "purposes": args.purpose,
            }
            if original:
                data.update(
                    document_id=original["document_id"],
                    expected_revision=original["revision"],
                    use_until=original["permission"]["use_until"],
                    retain_until=original["permission"]["retain_until"],
                )
            from leornian.modules.knowledge.material_contracts import TextMaterialImport

            body = TextMaterialImport(**data).model_dump(mode="json")
            key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
            client.post(
                "/v1/material-texts", json=body, headers={"Idempotency-Key": "git-doc:" + key}
            ).raise_for_status()
        prefix = PurePosixPath(args.folder).as_posix().rstrip("/")
        for path in prior.keys() - files.keys():
            if prefix == "." or path.startswith(prefix + "/"):
                print("removed upstream; retained course revision", path)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkout")
    p.add_argument("commit")
    p.add_argument("folder")
    p.add_argument("goal", type=UUID)
    p.add_argument("--api", default="http://127.0.0.1:8088")
    p.add_argument("--apply", action="store_true")
    p.add_argument(
        "--purpose",
        nargs="+",
        choices=["reference", "teaching", "lesson", "indexing", "planning"],
        required=True,
    )
    run(p.parse_args())


if __name__ == "__main__":
    main()
