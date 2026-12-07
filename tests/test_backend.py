"""Tests for the Flask backend.

These tests call the REAL compiled parser (bin/datetime_parser) through the
Flask test client - nothing is mocked.  Build the parser first with 'make'.

Run:  make test-web      (or)   python3 -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import parser_bridge  # noqa: E402
from app import app  # noqa: E402


@unittest.skipUnless(
    parser_bridge.PARSER_PATH.is_file(), "compiled parser missing - run 'make' first"
)
class BackendTestCase(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def date(self, text):
        response = self.client.post("/api/validate-date", json={"date": text})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.get_json()

    def time(self, text):
        response = self.client.post("/api/validate-time", json={"time": text})
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.get_json()


class DateTests(BackendTestCase):
    def test_valid_normal_date(self):
        data = self.date("15-08-2025")
        self.assertTrue(data["valid"])
        self.assertEqual(data["status"], "VALID")
        self.assertEqual(data["entered"], "15-08-2025")
        details = data["details"]
        self.assertFalse(details["leap_year"])
        self.assertEqual(details["month_name"], "August")
        self.assertEqual(details["days_in_month"], 31)
        self.assertEqual(details["day_of_week"], "Friday")
        self.assertEqual(details["day_of_year"], 227)
        self.assertEqual(details["days_in_year"], 365)
        self.assertEqual(data["stages"], {"lexical": "passed", "syntax": "passed", "semantic": "checked"})

    def test_valid_leap_year_date(self):
        data = self.date("29-02-2024")
        self.assertTrue(data["valid"])
        self.assertTrue(data["details"]["leap_year"])
        self.assertEqual(data["details"]["days_in_month"], 29)
        self.assertEqual(data["details"]["day_of_week"], "Thursday")
        self.assertEqual(data["details"]["day_of_year"], 60)
        self.assertEqual(data["details"]["days_in_year"], 366)

    def test_century_leap_rules(self):
        self.assertTrue(self.date("29-02-2000")["valid"])      # divisible by 400
        self.assertFalse(self.date("29-02-1900")["valid"])     # divisible by 100 only

    def test_invalid_leap_year_date(self):
        data = self.date("29-02-2025")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "day")
        self.assertIn("February 2025 has only 28 days", data["errors"][0]["message"])

    def test_invalid_date_31_april(self):
        data = self.date("31-04-2025")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["title"], "Invalid day")
        self.assertIn("April has only 30 days", data["errors"][0]["message"])

    def test_invalid_month(self):
        data = self.date("12-13-2025")
        self.assertFalse(data["valid"])
        self.assertEqual([e["type"] for e in data["errors"]], ["month"])
        self.assertIn("Month 13 is invalid", data["errors"][0]["message"])

    def test_invalid_day_zero(self):
        data = self.date("00-05-2025")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "day")

    def test_slash_separator_accepted(self):
        self.assertTrue(self.date("15/08/2025")["valid"])

    def test_incorrect_format_mixed_separators(self):
        data = self.date("12-05/2025")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "syntax")
        self.assertEqual(data["stages"]["syntax"], "failed")
        self.assertEqual(data["errors"][0]["position"], 6)

    def test_incorrect_format_missing_year(self):
        data = self.date("12-05")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "syntax")
        self.assertIn("incomplete", data["errors"][0]["message"])

    def test_incorrect_format_two_digit_year(self):
        data = self.date("12-05-25")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "format")
        self.assertEqual(data["entered"], "12-05-25")   # echoed exactly as typed

    def test_lexical_error(self):
        data = self.date("12@05@2025")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "lexical")
        self.assertEqual(data["stages"]["lexical"], "failed")
        self.assertIn("'@'", data["errors"][0]["message"])

    def test_text_instead_of_date(self):
        data = self.date("tomorrow")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "lexical")

    def test_quote_character_is_handled(self):
        data = self.date('12"05')
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "lexical")

    def test_non_ascii_character_is_reported_whole(self):
        data = self.date("12\u00e905")
        self.assertFalse(data["valid"])
        self.assertIn("\u00e9", data["errors"][0]["message"])

    def test_tokens_are_reported(self):
        data = self.date("29-02-2024")
        self.assertEqual(
            [t["name"] for t in data["tokens"]],
            ["DATE_KW", "NUMBER", "DASH", "NUMBER", "DASH", "NUMBER"],
        )
        self.assertTrue(data["tokens"][0]["added_by_backend"])

    def test_extra_statement_in_date_box_is_rejected(self):
        data = self.date("12-05-2025 TIME 10:30")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "input")


class TimeTests(BackendTestCase):
    def test_valid_12_hour(self):
        data = self.time("10:30 PM")
        self.assertTrue(data["valid"])
        self.assertEqual(data["details"]["format"], "12-hour")
        self.assertEqual(data["details"]["meridiem"], "PM")
        self.assertEqual(data["details"]["equivalent"], "22:30")
        self.assertEqual(data["entered"], "10:30 PM")

    def test_12_hour_midnight_and_noon(self):
        self.assertEqual(self.time("12:00 AM")["details"]["equivalent"], "00:00")
        self.assertEqual(self.time("12:00 PM")["details"]["equivalent"], "12:00")

    def test_lowercase_meridiem(self):
        self.assertTrue(self.time("9:05 am")["valid"])

    def test_invalid_12_hour(self):
        data = self.time("13:30 PM")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "hour")
        self.assertIn("12-hour", data["errors"][0]["message"])
        self.assertEqual(data["details"]["format"], "12-hour")

    def test_invalid_12_hour_zero(self):
        data = self.time("00:30 AM")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "hour")

    def test_valid_24_hour(self):
        data = self.time("23:45")
        self.assertTrue(data["valid"])
        self.assertEqual(data["details"]["format"], "24-hour")
        self.assertEqual(data["details"]["equivalent"], "11:45 PM")

    def test_valid_24_hour_with_seconds(self):
        data = self.time("08:05:59")
        self.assertTrue(data["valid"])
        self.assertEqual(data["details"]["equivalent"], "08:05:59 AM")

    def test_invalid_24_hour_reports_all_problems(self):
        data = self.time("25:70")
        self.assertFalse(data["valid"])
        self.assertEqual([e["type"] for e in data["errors"]], ["hour", "minute"])

    def test_invalid_seconds(self):
        data = self.time("10:30:60")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "second")

    def test_invalid_format_missing_minutes(self):
        data = self.time("10:")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "syntax")
        self.assertEqual(data["details"], {})

    def test_invalid_format_no_separator(self):
        data = self.time("1030")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "syntax")

    def test_invalid_format_one_digit_minute(self):
        data = self.time("10:5")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "format")

    def test_lexical_error_in_time(self):
        data = self.time("10;30")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "lexical")


class SafetyTests(BackendTestCase):
    def post(self, path, **kwargs):
        return self.client.post(path, **kwargs)

    def test_empty_input_rejected(self):
        response = self.post("/api/validate-date", json={"date": "   "})
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.get_json())

    def test_missing_field_rejected(self):
        self.assertEqual(self.post("/api/validate-date", json={}).status_code, 400)

    def test_non_string_rejected(self):
        self.assertEqual(self.post("/api/validate-time", json={"time": 1030}).status_code, 400)

    def test_non_json_body_rejected(self):
        response = self.post("/api/validate-date", data="29-02-2024", content_type="text/plain")
        self.assertEqual(response.status_code, 400)

    def test_newline_injection_rejected(self):
        response = self.post("/api/validate-date", json={"date": "12-05-2025\nTIME 10:30"})
        self.assertEqual(response.status_code, 400)

    def test_control_character_rejected(self):
        response = self.post("/api/validate-time", json={"time": "10:30\x00"})
        self.assertEqual(response.status_code, 400)

    def test_too_long_input_rejected(self):
        response = self.post("/api/validate-date", json={"date": "1" * 200})
        self.assertEqual(response.status_code, 400)

    def test_oversized_request_rejected(self):
        response = self.post("/api/validate-date", json={"date": "1" * 10000})
        self.assertEqual(response.status_code, 413)

    def test_shell_metacharacters_are_just_invalid_characters(self):
        data = self.date("1; rm -rf /")
        self.assertFalse(data["valid"])

    def test_many_invalid_characters_still_give_valid_answer(self):
        # Regression test: a long run of unknown characters once overflowed the
        # parser's error buffer and produced a half-written JSON line.
        data = self.time("<img src=x onerror=window.__xss=1>")
        self.assertFalse(data["valid"])
        self.assertEqual(data["errors"][0]["type"], "lexical")
        self.assertLessEqual(len(data["errors"]), 5)
        self.assertEqual(data["stages"]["lexical"], "failed")

    def test_huge_numbers_do_not_crash(self):
        data = self.date("99999999999999999999-01-2025")
        self.assertFalse(data["valid"])

    def test_wrong_method_rejected(self):
        self.assertEqual(self.client.get("/api/validate-date").status_code, 405)

    def test_index_page_served(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Date-Time Validator", response.data)

    def test_health_endpoint(self):
        self.assertEqual(self.client.get("/api/health").status_code, 200)


class MissingParserTests(unittest.TestCase):
    def test_missing_executable_gives_503(self):
        original = parser_bridge.PARSER_PATH
        parser_bridge.PARSER_PATH = Path("/nonexistent/datetime_parser")
        try:
            response = app.test_client().post("/api/validate-date", json={"date": "29-02-2024"})
            self.assertEqual(response.status_code, 503)
            self.assertIn("make", response.get_json()["error"])
        finally:
            parser_bridge.PARSER_PATH = original


if __name__ == "__main__":
    unittest.main()
