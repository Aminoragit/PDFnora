"""Stage the engines and licenses from the verified release archives for npm pack."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import tarfile


TARGETS = {
    "win-x64": ("win32-x64", "pdfnora_pdfium.dll"),
    "linux-x64": ("linux-x64", "libpdfnora_pdfium.so"),
    "linux-arm64": ("linux-arm64", "libpdfnora_pdfium.so"),
    "mac-x64": ("darwin-x64", "libpdfnora_pdfium.dylib"),
    "mac-arm64": ("darwin-arm64", "libpdfnora_pdfium.dylib"),
}


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def stage(verification_path):
    report = json.loads(verification_path.read_text(encoding="utf-8"))
    if report["passed"] is not True:
        raise ValueError("The engine verification report did not pass.")
    archives = [record for record in report["artifacts"] if record["kind"] == "engine"]
    if len(archives) != len(TARGETS):
        raise ValueError("Expected one verified engine archive for each supported target.")

    contents = {}
    targets = {}
    for record in archives:
        binary, = record["binaries"]
        target, name = TARGETS[binary["target"]]
        if target in targets or record["legacy_hits"] or binary["missing_exports"]:
            raise ValueError(f"Unusable engine record for {target}.")

        archive_path = verification_path.parent / f"pdfnora-engine-{binary['target']}.tar.gz"
        if record["file"] != archive_path.name or file_digest(archive_path) != record["sha256"]:
            raise ValueError(f"Archive hash mismatch for {target}.")

        files = {}
        with tarfile.open(archive_path, "r:gz") as archive:
            for member in archive:
                path = PurePosixPath(member.name)
                wanted = path.parts == (name,) or (len(path.parts) == 2 and path.parts[0] == "licenses")
                if not wanted:
                    continue
                if not member.isfile() or path.name == ".." or "\\" in path.name or ":" in path.name or path in files:
                    raise ValueError(f"Unexpected archive member {member.name}.")
                with archive.extractfile(member) as stream:
                    files[path] = stream.read()

        if hashlib.sha256(files[PurePosixPath(name)]).hexdigest() != binary["sha256"]:
            raise ValueError(f"Unexpected PDFium binary for {target}.")
        if PurePosixPath("licenses/pdfium.txt") not in files:
            raise ValueError(f"Missing PDFium license for {target}.")
        contents[target] = files
        targets[target] = {"binary": name, "sha256": binary["sha256"]}

    package = Path(__file__).resolve().parent
    vendor = package / "vendor"
    for target, files in contents.items():
        for path, data in files.items():
            destination = vendor.joinpath(target, *path.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)

    shutil.copyfile(package.parent / "LICENSE", package / "LICENSE")
    manifest = {
        "pdfiumVersion": "156.0.8076.0",
        "engineCommit": report["commit"],
        "workflowRun": report["workflow_run"],
        "targets": targets,
    }
    (vendor / "engines.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Staged {len(targets)} verified engines and platform licenses.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("verification_report", type=Path)
    stage(parser.parse_args().verification_report)
