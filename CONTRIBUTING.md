# Contributing

Describe the editing or comparison problem and the expected frame numbers.
Use generated media in a fresh local directory. Keep footage, logs, absolute
paths, credentials, configuration files and third-party binaries out of changes.

1. Add a regression test covering the expected result and a failure case.
2. Run `python -B -S -m unittest -v` from a writable checkout with FFmpeg and
   ffprobe on PATH. Run the README demo in a new folder.
3. Keep existing outputs intact. Confirm invalid inputs fail without creating an
   export. Review the changed files and both language versions of the README.

Keep the Python runtime dependency-free. Document any changes to the media
profile, JSON fields, comparison thresholds or exit codes. Contributions are
licensed under the project MIT license.

The ignore file lists only the files intended for release. Review additions
one at a time. If a new source file is needed, add its exact path to the list.
