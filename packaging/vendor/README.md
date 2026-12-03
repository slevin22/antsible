# Bundled Python packages

Antsible's packages carry these, pinned, so every distribution runs the ansible-core Antsible
is tested with, and so the packages build without a network (Launchpad and COPR build
offline). `install-tree.sh` checks them against `SHA256SUMS` before using them.

| Package | Version | Licence | Form |
|---|---|---|---|
| ansible-core | 2.21.7 | GPL-3.0-or-later | wheel (ansible-test left out) |
| Jinja2 | 3.1.6 | BSD-3-Clause | wheel |
| MarkupSafe | 3.0.3 | BSD-3-Clause | source, pure Python only |
| packaging | 26.4 | Apache-2.0 or BSD-2-Clause | wheel |
| resolvelib | 1.2.1 | ISC | wheel |

PyYAML and cryptography come from the distribution, which keeps them patched.

To move to new versions: download the exact files from PyPI (`pip download --no-deps`, wheels
for all but MarkupSafe, which is `--no-binary`), replace them here, regenerate `SHA256SUMS`
(`sha256sum *.whl *.tar.gz > SHA256SUMS`), and run the tests on every target.
