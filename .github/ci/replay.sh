# Run from the repository root inside the credential-free CI wrapper.
set -euo pipefail
[[ ${EVAL_MODE:-} == replay && ${TOOLS_MODE:-} == fixture ]]

fixtures=tests/fixtures/ci-replay
(
    cd "$fixtures"
    sha256sum --check <<'CHECKSUMS'
c3ea60199a645fc6dbb45905e1bb252b8db64ed6dd2d5b3092eafd6ddebd54a8  smoke.zip
ddaf2b748686de699923ae40c7bdf9d414f04e046ea4c433dfbc486af2e5d147  control.json
f48746f6fbc94ab7e6753fd3f6a203ff91854e5bba0aef5511ed3b214f4ad725  reviewer.zip
6eaba9a1fb0874e8aecfb52b903ad55acba3b6ad71f444559c9e3037a3074a19  reviewer-control.json
CHECKSUMS
)
mkdir -p .cache
mkdir .cache/eval-calls
unzip -qn "$fixtures/smoke.zip" -d .cache/eval-calls
unzip -qn "$fixtures/reviewer.zip" -d .cache/eval-calls

find reports -maxdepth 1 -name '*.json' | sort > .cache/before
smoke_status=0
reviewer_status=0
uv run --offline --no-sync --no-env-file python -m eval.run_tasks --split dev --limit 8 --repeat 1 \
    || smoke_status=$?
uv run --offline --no-sync --no-env-file python -m eval.run_reviewer --repeat 1 \
    || reviewer_status=$?
find reports -maxdepth 1 -name '*.json' | sort > .cache/after
mapfile -t smoke < <(comm -13 .cache/before .cache/after | grep -E '_tasks\.json$')
mapfile -t reviewer < <(comm -13 .cache/before .cache/after | grep -E '_reviewer\.json$')
[[ ${#smoke[@]} == 1 && ${#reviewer[@]} == 1 ]]
cp "${smoke[0]}" .cache/ci-smoke.json
cp "${reviewer[0]}" .cache/ci-reviewer.json
printf '%s\n' "$smoke_status" > .cache/ci-smoke-exit.txt

status=0
uv run --offline --no-sync --no-env-file python -m eval.gate_check "$fixtures/control.json" \
    .cache/ci-smoke.json --offline-replay --smoke-exit-code "$smoke_status" \
    --baseline-reviewer "$fixtures/reviewer-control.json" --candidate-reviewer .cache/ci-reviewer.json \
    --test-results .cache/ci-tests.xml --test-revision "$(git rev-parse HEAD)" --json \
    > .cache/ci-gates.json || status=$?
cat .cache/ci-gates.json
if (( reviewer_status != 0 )); then
    exit "$reviewer_status"
fi
exit "$status"
