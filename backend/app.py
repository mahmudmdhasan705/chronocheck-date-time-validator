"""Flask web application for the Date-Time Validator.

Run from the project folder:   make run
(or)                           python3 backend/app.py

The page is served at http://127.0.0.1:5000 by default.  All date and time
validation is performed by the compiled Flex/Bison/C parser; see
parser_bridge.py.
"""

import os
from pathlib import Path

from flask import Flask, jsonify, render_template, request

from parser_bridge import (
    InvalidRequestError,
    ParserExecutionError,
    ParserUnavailableError,
    validate,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent

app = Flask(
    __name__,
    template_folder=str(PROJECT_ROOT / "frontend" / "templates"),
    static_folder=str(PROJECT_ROOT / "frontend" / "static"),
)
app.config["MAX_CONTENT_LENGTH"] = 4096  # requests are tiny; reject big ones


def _handle_validation(kind, field):
    """Shared handler for the date and time endpoints."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error="Send a JSON body such as {\"%s\": \"...\"}." % field), 400
    try:
        return jsonify(validate(kind, payload.get(field)))
    except InvalidRequestError as error:
        return jsonify(error=str(error)), 400
    except ParserUnavailableError as error:
        return jsonify(error=str(error)), 503
    except ParserExecutionError as error:
        return jsonify(error=str(error)), 500


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/validate-date")
def validate_date():
    return _handle_validation("date", "date")


@app.post("/api/validate-time")
def validate_time():
    return _handle_validation("time", "time")


@app.get("/api/health")
def health():
    """Report whether the compiled parser is available."""
    from parser_bridge import PARSER_PATH

    available = PARSER_PATH.is_file() and os.access(PARSER_PATH, os.X_OK)
    return jsonify(status="ok" if available else "parser-missing"), (200 if available else 503)


@app.errorhandler(413)
def too_large(_error):
    return jsonify(error="The request is too large."), 413


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    print(f"Date-Time Validator running at http://{host}:{port}  (Ctrl+C to stop)")
    app.run(host=host, port=port, debug=False)
