"""Bridge between the web application and the compiled Flex/Bison/C parser.

The validation itself is done ONLY by the executable ``bin/datetime_parser``
(lexer.l -> parser.y -> date_time.c).  This module:

  1. checks that the text is safe to hand over (one short line, no control
     characters),
  2. starts the executable with ``--json`` (no shell, fixed argument list),
  3. reads the JSON lines that the executable prints, and
  4. turns them into one structured result for the web page.

No date or time rule is implemented here.
"""

import json
import os
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PARSER_PATH = Path(
    os.environ.get("DATETIME_PARSER_BIN", PROJECT_ROOT / "bin" / "datetime_parser")
)
TIMEOUT_SECONDS = 5
MAX_INPUT_LENGTH = 64

# What the grammar expects for each kind of input (used in messages).
KIND_INFO = {
    "date": {
        "keyword": "DATE",
        "format": "DD-MM-YYYY (for example 29-02-2024)",
        "allowed": "digits and the separators - or /",
    },
    "time": {
        "keyword": "TIME",
        "format": "HH:MM, HH:MM:SS, or HH:MM AM/PM (for example 23:45 or 10:30 PM)",
        "allowed": "digits, the separator : and AM or PM",
    },
}

# Short headings for the problems reported by the C semantic checks.
ERROR_TITLES = {
    "format": "Incorrect format",
    "year": "Invalid year",
    "month": "Invalid month",
    "day": "Invalid day",
    "hour": "Invalid hour",
    "minute": "Invalid minute",
    "second": "Invalid second",
    "syntax": "Incorrect format",
    "lexical": "Invalid character",
    "input": "Invalid input",
}


class InvalidRequestError(ValueError):
    """The user's text cannot be sent to the parser (HTTP 400)."""


class ParserUnavailableError(RuntimeError):
    """The compiled parser does not exist or cannot be started (HTTP 503)."""


class ParserExecutionError(RuntimeError):
    """The parser ran but did not behave as expected (HTTP 500)."""


def check_input(value):
    """Return the cleaned input text or raise InvalidRequestError."""
    if not isinstance(value, str):
        raise InvalidRequestError("The input must be text.")
    text = value.strip()
    if not text:
        raise InvalidRequestError("Please enter a value before validating.")
    if len(text) > MAX_INPUT_LENGTH:
        raise InvalidRequestError(
            f"The input is too long (maximum {MAX_INPUT_LENGTH} characters)."
        )
    # A newline would let a user smuggle a second statement into the parser.
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise InvalidRequestError("The input must be a single line of plain text.")
    return text


def run_parser(statement):
    """Run the compiled parser on one statement and return its JSON records."""
    if not PARSER_PATH.is_file() or not os.access(PARSER_PATH, os.X_OK):
        raise ParserUnavailableError(
            "The compiled parser was not found. Run 'make' in the project folder."
        )
    try:
        completed = subprocess.run(
            [str(PARSER_PATH), "--json"],
            input=(statement + "\n").encode("utf-8"),
            capture_output=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise ParserExecutionError("The parser took too long to answer.") from error
    except OSError as error:
        raise ParserUnavailableError(f"The parser could not be started: {error}") from error

    if completed.returncode != 0:
        raise ParserExecutionError(
            f"The parser stopped with exit code {completed.returncode}."
        )

    records = []
    for line in completed.stdout.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as error:
            raise ParserExecutionError("The parser produced unreadable output.") from error
    return records


def _sentence(text):
    """Capitalise the first letter and make sure the text ends with a period."""
    text = text.strip()
    if not text:
        return text
    text = text[0].upper() + text[1:]
    return text if text.endswith((".", "!", "?")) else text + "."


def _stage_summary(tokens, errors):
    """Say how far the input got: lexical -> syntax -> semantic."""
    has_lexical = any(e["kind"] == "LEXICAL" for e in errors)
    has_syntax = any(e["kind"] == "SYNTAX" for e in errors)
    if has_lexical:
        return {"lexical": "failed", "syntax": "skipped", "semantic": "skipped"}
    if has_syntax:
        return {"lexical": "passed", "syntax": "failed", "semantic": "skipped"}
    return {"lexical": "passed", "syntax": "passed", "semantic": "checked"}


def validate(kind, value):
    """Validate one date or time with the real parser; return a result dict."""
    if kind not in KIND_INFO:
        raise InvalidRequestError("Unknown validation type.")
    info = KIND_INFO[kind]
    text = check_input(value)

    prefix = info["keyword"] + " "
    records = run_parser(prefix + text)

    tokens = [r for r in records if r.get("type") == "token"]
    parse_errors = [r for r in records if r.get("type") == "error"]
    statements = [r for r in records if r.get("type") in ("date", "time", "combined")]

    # Show the keyword token the backend added, but mark it as such.
    token_list = []
    for token in tokens:
        column = token["column"] - len(prefix)
        token_list.append(
            {
                "name": token["name"],
                "lexeme": token["lexeme"],
                "position": column if column >= 1 else None,
                "added_by_backend": token["column"] == 1 and token["name"] in ("DATE_KW", "TIME_KW"),
            }
        )

    result = {
        "kind": kind,
        "input": text,
        "parser_input": prefix + text,
        "valid": False,
        "status": "INVALID",
        "entered": text,
        "details": {},
        "errors": [],
        "stages": _stage_summary(tokens, parse_errors),
        "tokens": token_list,
    }

    # --- lexical / syntax errors reported by Flex and Bison ---
    if parse_errors:
        for error in parse_errors[:5]:
            position = error["column"] - len(prefix)
            position = position if position >= 1 else None
            message = error["message"]
            if error["kind"] == "LEXICAL":
                friendly = (
                    f"{_sentence(message)} Only {info['allowed']} are allowed here."
                )
                error_type = "lexical"
            else:
                if "unexpected end of line" in message:
                    friendly = f"The {kind} is incomplete. Expected format: {info['format']}."
                else:
                    friendly = f"The {kind} does not match the expected format: {info['format']}."
                error_type = "syntax"
            result["errors"].append(
                {
                    "type": error_type,
                    "title": ERROR_TITLES[error_type],
                    "message": friendly,
                    "position": position,
                    "parser_message": message,
                }
            )
        return result

    # --- the parser accepted the syntax; use its semantic result ---
    main = [r for r in statements if r["type"] == kind]
    extra = [r for r in statements if r["type"] != kind]
    if len(main) != 1 or extra:
        # e.g. "12-05-2025 TIME 10:30" typed into the date box.
        result["errors"].append(
            {
                "type": "input",
                "title": ERROR_TITLES["input"],
                "message": f"This box accepts a single {kind} only. Remove everything else.",
                "position": None,
                "parser_message": None,
            }
        )
        return result

    record = main[0]
    result["entered"] = record["entered"]
    result["valid"] = record["status"] == "VALID"
    result["status"] = record["status"]
    for problem in record["errors"]:
        result["errors"].append(
            {
                "type": problem["type"],
                "title": ERROR_TITLES.get(problem["type"], "Invalid input"),
                "message": _sentence(problem["message"]),
                "position": None,
                "parser_message": None,
            }
        )

    if kind == "date":
        result["details"] = {
            "day": record["day"],
            "month": record["month"],
            "year": record["year"],
        }
        if result["valid"]:
            result["details"].update(
                {
                    "leap_year": record["leap_year"],
                    "leap_reason": record["leap_reason"],
                    "month_name": record["month_name"],
                    "days_in_month": record["days_in_month"],
                    "day_of_week": record["day_of_week"],
                    "day_of_year": record["day_of_year"],
                    "days_in_year": record["days_in_year"],
                }
            )
    else:
        result["details"] = {
            "format": record["format"],
            "meridiem": record["meridiem"],
        }
        if result["valid"]:
            result["details"]["equivalent"] = record["equivalent"]
            result["details"]["equivalent_format"] = record["equivalent_format"]
    return result
