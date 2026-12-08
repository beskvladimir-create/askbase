# Contributing

[Русская версия](CONTRIBUTING.ru.md)

Issues and pull requests are welcome. Write in Russian or English, whichever
is easier for you. Taking part means keeping to the
[code of conduct](CODE_OF_CONDUCT.md), Contributor Covenant 2.1.

One thing to know before you start: this repository is exported from a working
tree rather than developed in place, so a pull request is applied by hand and
credited in the commit message. That is a limitation of how the project is run
today, not a judgement on the contribution, and it is on the list to remove.


## Setup

Two environments, because they exist for different reasons. The first has the
benchmark dependencies, the second has Qt.

```bash
uv venv && uv pip install -e '.[dev]'
cd desktop && uv venv && uv pip install PySide6 sqlglot pytest && cd ..
```

To run the application you also need a model served locally:

```bash
ollama pull hf.co/mradermacher/XiYanSQL-QwenCoder-7B-2504-GGUF:Q4_K_M
cd desktop && .venv/bin/python -m askbase
```


## Checks

```bash
./scripts/test_all.sh          # 804 tests, no model needed
.venv/bin/python -m ruff check .
python scripts/build_site.py --check
```

GitHub Actions runs exactly these three on every push and pull request, on
Python 3.11 and 3.13: [.github/workflows/tests.yml](.github/workflows/tests.yml).
Run them locally first anyway. A red build is a slower way to learn the same
thing, and the matrix starts at 3.11 because that is the version pyproject
promises and the one nobody develops on.

`test_all.sh` runs all three suites on purpose. Running only the first silently
skips every interface test, which is how a window that could not answer a
question reached a packaged build.


## Releasing for macOS

Build, sign, notarise, pack. Run it from an ordinary Terminal: the private key
lives in the login keychain and a process outside the user's session cannot see
it, so codesign answers "no identity found" while the certificate sits there.

```bash
cd desktop
.venv/bin/pyinstaller askbase.spec --noconfirm   # dist/Askbase.app
scripts/sign_mac.sh                              # Developer ID, hardened runtime
scripts/notarize.sh dist/Askbase.app             # Apple's verdict, ticket stapled
python scripts/make_dmg.py                       # the image, signed and notarised
```

The notarytool profile is made once:

```bash
xcrun notarytool store-credentials askbase --apple-id <Apple ID> --team-id 93VF38C6GZ
```

The app-specific password comes from appleid.apple.com. Neither it nor the
certificate goes into the repository. The existing `pii-roundtrip` profile works
too, same developer team: `NOTARY_PROFILE=pii-roundtrip`.

`make_dmg.py` refuses to pack an unsigned application. It used to pack one, with
a single line at the end of the output as the warning, and that is how release
0.1.1 went out as a build macOS opens only after the person allows it by hand.
To check a finished image:

```bash
spctl -a -vvv -t install dist/Askbase-<version>-macos-arm64.dmg
xcrun stapler validate dist/Askbase-<version>-macos-arm64.dmg
```


## Rules for changes

- **A behaviour change comes with a test that fails before the fix.** Release
  0.1.0 did not answer questions at all and 382 tests were green, because none
  of them pressed Ask and waited for a result. A test that cannot fail is
  worse than no test: it reports a property nobody is checking.
- **Numbers on the site are never typed by hand.** A figure from our own
  measurements is written as a reference, `{=model|dataset|metric}`, and
  resolved from `results/` at build time. `scripts/build_site.py` stops the
  build on a reference nothing backs. A figure quoted from somebody else's
  paper is prose and carries its source link inline.
- **A failed run is not a result.** The runner refuses to write a summary when
  more than half the requests failed, and a run withdrawn after the fact moves
  to `results/void/` with a file saying why. Do not delete it quietly.
- **The held-out set is not for development.** Do not tune anything against
  `src/nl2sql_app/holdout/` output, and do not change the generator without
  saying so: it is reproducible byte for byte and that is the point of it.
- **The safety layer only ever gets stricter by accident.** A change to
  `src/nl2sql_app/safety.py` that allows something new needs a test showing
  what it now allows and why that is safe.
- **No real data in issues.** Reproduce a problem with an invented SQLite file.
  If the schema itself is the problem, rename the tables and columns first.
