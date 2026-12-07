#!/usr/bin/env bash
# Command-line tests for the original parser (no web server involved).
#
#   1. runs the parser on tests/test_cases.txt and compares the output with
#      tests/expected_cli_output.txt
#   2. checks the number of valid / invalid lines
#   3. checks that standard input works and that --json output is valid JSON
#
# Run from anywhere:  bash tests/run_cli_tests.sh      (or: make test-cli)

set -u
cd "$(dirname "$0")/.." || exit 1

PARSER=bin/datetime_parser
EXPECTED=tests/expected_cli_output.txt
failures=0

if [ ! -x "$PARSER" ]; then
    echo "Parser not built. Run 'make' first." >&2
    exit 1
fi

check() {   # check "description" command...
    local description=$1; shift
    if "$@" >/dev/null 2>&1; then
        echo "PASS  $description"
    else
        echo "FAIL  $description"
        failures=$((failures + 1))
    fi
}

# 1. Full output comparison
actual=$("$PARSER" tests/test_cases.txt)
if [ "$actual" == "$(cat "$EXPECTED")" ]; then
    echo "PASS  test_cases.txt output matches expected_cli_output.txt"
else
    echo "FAIL  test_cases.txt output differs from expected_cli_output.txt"
    diff <(echo "$actual") "$EXPECTED" | head -20
    failures=$((failures + 1))
fi

# 2. Counters printed in the summary
check "summary: 24 expressions checked" grep -q "Expressions checked : 24" <<<"$actual"
check "summary: 8 valid"                grep -q "Valid               : 8"  <<<"$actual"
check "summary: 16 invalid"             grep -q "Invalid             : 16" <<<"$actual"

# 3. Standard input and JSON mode
check "stdin: DATE 29-02-2024 is VALID" \
    bash -c "echo 'DATE 29-02-2024' | $PARSER | grep -q 'DATE  29-02-2024  ->  VALID'"
check "stdin: DATE 29-02-2025 is INVALID" \
    bash -c "echo 'DATE 29-02-2025' | $PARSER | grep -q 'DATE  29-02-2025  ->  INVALID'"
check "stdin: last line without newline is still parsed" \
    bash -c "printf 'TIME 23:45' | $PARSER | grep -q 'TIME  23:45 (24-hour format)  ->  VALID'"
check "--json: every output line is valid JSON" \
    bash -c "printf 'DATE 31-04-2025\nTIME 10:30 PM\nDATE 1@2\n' | $PARSER --json | python3 -c 'import sys, json; [json.loads(l) for l in sys.stdin]'"
check "--json: many invalid characters still give valid JSON" \
    bash -c "echo 'TIME <img src=x onerror=window.__xss=1>' | $PARSER --json | python3 -c 'import sys, json; [json.loads(l) for l in sys.stdin]'"
check "-h prints usage" bash -c "$PARSER -h | grep -q Usage"

echo
if [ "$failures" -eq 0 ]; then
    echo "All command-line tests passed."
else
    echo "$failures command-line test(s) failed."
    exit 1
fi
