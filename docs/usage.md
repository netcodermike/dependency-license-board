# Using Dependency License Board

## Quick start

Run `python app.py /path/to/project`. The report inventories direct entries in package.json and named entries in requirements.txt, along with root LICENSE, COPYING, and NOTICE excerpts. Options and nameless Python URLs and paths are reported by line number so they can be checked manually.

When a version 2 or 3 package-lock.json provides a record for a direct npm package, the report adds its lockedVersion if present. A declared license is accompanied by licenseEvidence identifying the lockfile and record. Review those declarations against the distribution when needed. Missing or unreadable metadata leaves the license unknown. All analysis runs locally without installing packages.

## Supported workflow

1. Direct npm/Python requirement inventory.
2. Local license/notice evidence excerpts.
3. Unknown-license and unsupported-directive reporting.

## Validation and troubleshooting

Run the commands in the README. Manifest parsing problems are listed under errors in the JSON report. An unreadable project directory exits with status 2.

## Limitations

Does not resolve transitive dependencies or infer legal license compatibility. Review actual package license evidence before distribution.

Tests use synthetic fixtures. These tests do not certify hardware compatibility, real-world forecast quality, trained-model accuracy, or production suitability for every input.
