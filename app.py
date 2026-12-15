import argparse
import json
from pathlib import Path
import re
import sys
import unittest


NPM_GROUPS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
REQUIREMENT = re.compile(r"([A-Za-z0-9](?:[A-Za-z0-9_.-]*[A-Za-z0-9])?)(?=$|[\s\[<>=!~;@(])(.*)")
SOURCES = ("LICENSE", "COPYING", "NOTICE")


def read_object(path, errors):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data
    except (OSError, ValueError) as error:
        errors.append(f"{path.name}: {error}")
        return {}


def npm_dependencies(root, errors):
    package = root / "package.json"
    if not package.is_file():
        return []
    data = read_object(package, errors)
    lock_path = root / "package-lock.json"
    locked_packages = {}
    if lock_path.is_file():
        lock = read_object(lock_path, errors)
        if lock.get("lockfileVersion") in (2, 3):
            if isinstance(lock.get("packages"), dict):
                locked_packages = lock["packages"]
            else:
                errors.append("package-lock.json: packages must be an object")
        elif lock:
            errors.append("package-lock.json: license evidence requires a version 2 or 3 lockfile")

    rows = []
    for group in NPM_GROUPS:
        dependencies = data.get(group, {})
        if not isinstance(dependencies, dict):
            errors.append(f"package.json: {group} must be an object")
            continue
        for name, requested in dependencies.items():
            if not name.strip() or not isinstance(requested, str):
                errors.append(f"package.json: invalid dependency entry in {group}")
                continue
            row = {
                "ecosystem": "npm", "name": name, "requested": requested,
                "group": group, "license": "unknown; inspect installed package/license evidence",
            }
            lock_key = f"node_modules/{name}"
            metadata = locked_packages.get(lock_key)
            if isinstance(metadata, dict) and not metadata.get("link"):
                version = metadata.get("version")
                if isinstance(version, str) and version.strip():
                    row["lockedVersion"] = version
                license_name = metadata.get("license")
                if isinstance(license_name, str) and license_name.strip():
                    row["license"] = license_name.strip()
                    row["licenseEvidence"] = {"path": lock_path.name, "record": lock_key}
            rows.append(row)
    return rows


def python_dependencies(root, errors):
    requirements = root / "requirements.txt"
    if not requirements.is_file():
        return []
    try:
        lines = requirements.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, ValueError) as error:
        errors.append(f"requirements.txt: {error}")
        return []

    rows = []
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("-"):
            errors.append(f"requirements.txt line {number}: unsupported requirements directive")
            continue
        line = re.split(r"\s+#", line, maxsplit=1)[0]
        match = REQUIREMENT.fullmatch(line)
        if match:
            name, requested = match.groups()
            requested = requested.strip()
            if not requested or requested[0] in "[<>=!~;@(":
                rows.append({
                    "ecosystem": "pypi", "name": name, "requested": requested,
                    "group": "requirements", "license": "unknown; inspect distribution metadata",
                })
                continue
        errors.append(f"requirements.txt line {number}: unsupported requirement syntax")
    return rows


def inventory(folder):
    root = Path(folder)
    paths = sorted(root.iterdir())
    errors = []
    rows = npm_dependencies(root, errors)
    rows.extend(python_dependencies(root, errors))
    evidence = []
    for path in paths:
        if path.is_file() and path.name.upper().startswith(SOURCES):
            try:
                with path.open(encoding="utf-8-sig", errors="replace") as source:
                    evidence.append({"path": path.name, "excerpt": source.read(500)})
            except OSError as error:
                errors.append(f"{path.name}: {error}")
    return {
        "dependencies": rows,
        "local_license_evidence": evidence,
        "errors": errors,
        "scope": "direct manifest inventory; no inferred licenses, transitive resolution or legal conclusions",
    }


class Tests(unittest.TestCase):
    def setUp(self):
        import tempfile

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)

    def put(self, file, contents, *, encoding="utf-8"):
        (self.folder / file).write_text(contents, encoding=encoding)

    def test_manifests(self):
        self.put("package.json", '{"dependencies":{"example":"^1.0"}}')
        self.put("requirements.txt", "demo==2.0\n# comment\n-r other.txt")
        self.put("LICENSE", "Synthetic license")
        report = inventory(self.folder)
        self.assertEqual(len(report["dependencies"]), 2)
        self.assertEqual(len(report["errors"]), 1)
        self.assertIn("unknown", report["dependencies"][0]["license"])
        self.assertEqual(report["local_license_evidence"], [{"path": "LICENSE", "excerpt": "Synthetic license"}])

    def test_requirements_have_names(self):
        self.put("requirements.txt", """demo[cli]>=2.0 ; python_version < '3.13' # note
https://example.invalid/sample.whl
../local
git+https://example.invalid/sample
named @ https://example.invalid/named.whl#example
""", encoding="utf-8-sig")
        report = inventory(self.folder)
        rows = report["dependencies"]
        self.assertEqual([row["name"] for row in rows], ["demo", "named"])
        self.assertEqual(rows[0]["requested"], "[cli]>=2.0 ; python_version < '3.13'")
        self.assertTrue(rows[1]["requested"].endswith("#example"))
        self.assertEqual(len(report["errors"]), 3)

    def test_direct_lockfile_evidence(self):
        self.put("package.json", """
{"dependencies":{"untagged":"1"},"devDependencies":null,"optionalDependencies":{"@demo/widget":"^2","linked":"*"}}
""", encoding="utf-8-sig")
        self.put("package-lock.json", """
{"lockfileVersion":3,"packages":{
  "node_modules/@demo/widget":{"version":"2.3.0","license":"MIT"},
  "node_modules/untagged":{"version":"1.0.0"},
  "node_modules/linked":{"link":true,"license":"MIT"},
  "node_modules/untagged/node_modules/nested":{"version":"1.0.0","license":"MIT"}
}}
""")
        report = inventory(self.folder)
        rows = {row["name"]: row for row in report["dependencies"]}
        self.assertEqual(set(rows), {"untagged", "@demo/widget", "linked"})
        widget = rows["@demo/widget"]
        self.assertEqual(widget["lockedVersion"], "2.3.0")
        self.assertEqual(widget["license"], "MIT")
        self.assertEqual(widget["licenseEvidence"], {"path": "package-lock.json", "record": "node_modules/@demo/widget"})
        self.assertEqual(rows["untagged"]["lockedVersion"], "1.0.0")
        self.assertNotIn("licenseEvidence", rows["untagged"])
        self.assertNotIn("licenseEvidence", rows["linked"])
        self.assertEqual(report["errors"], ["package.json: devDependencies must be an object"])

    def test_malformed_lockfile_preserves_inventory(self):
        self.put("package.json", '{"dependencies":{"example":"^1.0"}}')
        self.put("package-lock.json", '{"lockfileVersion":2,"packages":[]}')
        report = inventory(self.folder)
        self.assertIn("unknown", report["dependencies"][0]["license"])
        self.assertTrue(report["errors"])


def main():
    parser = argparse.ArgumentParser(description="Inventory direct dependencies and local license evidence.")
    parser.add_argument("folder", nargs="?", default=".")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        unittest.main(argv=["licenses"])
        return 0
    try:
        report = inventory(args.folder)
    except OSError as error:
        print(f"Cannot read project directory: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
