/*
 * date_time.c
 * ---------------------------------------------------------------
 * Calendar and clock validation written in plain C.
 * BISON calls process_date() and process_time() from its
 * semantic actions; those functions use everything below.
 * ---------------------------------------------------------------
 */

#include <stdio.h>
#include <stdlib.h>
#include <stdarg.h>
#include <string.h>
#include "date_time.h"

/* ================================================================
 *  Constant tables
 * ================================================================ */

static const char *MONTH_NAMES[12] = {
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"
};

static const char *DAY_NAMES[7] = {
    "Sunday", "Monday", "Tuesday", "Wednesday",
    "Thursday", "Friday", "Saturday"
};

/* Days in each month of a NON-leap year. */
static const int DAYS_PER_MONTH[12] = {
    31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31
};

/* ================================================================
 *  Report buffer (collects output until the line is accepted)
 * ================================================================ */

#define REPORT_SIZE 8192

/* 1 when started with --json (used by the web backend). */
int machine_mode = 0;

static char   report_buffer[REPORT_SIZE];
static size_t report_length = 0;

/* Append formatted text (a va_list) to the buffer. */
static void report_append(const char *format, va_list args)
{
    int written;

    if (report_length >= REPORT_SIZE - 1) {
        return; /* buffer full: ignore extra text */
    }

    written = vsnprintf(report_buffer + report_length,
                        REPORT_SIZE - report_length, format, args);

    if (written > 0) {
        report_length += (size_t)written;
        if (report_length > REPORT_SIZE - 1) {
            report_length = REPORT_SIZE - 1;
        }
    }
}

/* Add human-readable text (works like printf).
 * Ignored in machine (--json) mode. */
void report_add(const char *format, ...)
{
    va_list args;

    if (machine_mode) {
        return;
    }
    va_start(args, format);
    report_append(format, args);
    va_end(args);
}

/* Add machine-readable text (one JSON object per line).
 * Ignored unless --json was given. */
void machine_add(const char *format, ...)
{
    va_list args;

    if (!machine_mode) {
        return;
    }
    va_start(args, format);
    report_append(format, args);
    va_end(args);
}

/* Throw away everything collected so far. */
void report_clear(void)
{
    report_length = 0;
    report_buffer[0] = '\0';
}

/* Print everything collected so far, then empty the buffer. */
void report_flush(void)
{
    fputs(report_buffer, stdout);
    report_clear();
}

/* Report the result of a combined DATE + TIME statement. */
void report_combined(const char *label, int ok)
{
    report_add("  %s  ->  %s\n", label, ok ? "VALID" : "INVALID");
    machine_add("{\"type\":\"combined\",\"label\":\"%s\",\"status\":\"%s\"}\n",
                label, ok ? "VALID" : "INVALID");
}

/* Copy 'source' into 'dest' as the inside of a JSON string:
 * quotes, backslashes and control characters are escaped. */
void json_escape(const char *source, char *dest, size_t size)
{
    size_t used = 0;

    if (size == 0) {
        return;
    }
    for (; *source != '\0'; source++) {
        unsigned char ch = (unsigned char)*source;

        if (used + 7 >= size) {
            break;                  /* keep room for the longest escape */
        }
        if (ch == '"' || ch == '\\') {
            dest[used++] = '\\';
            dest[used++] = (char)ch;
        } else if (ch < 0x20) {
            used += (size_t)snprintf(dest + used, size - used, "\\u%04x", ch);
        } else {
            dest[used++] = (char)ch;
        }
    }
    dest[used] = '\0';
}

/* ================================================================
 *  Number token helpers (used by the lexer)
 * ================================================================ */

NumberToken make_number(int value, int digits)
{
    NumberToken token;
    token.value  = value;
    token.digits = digits;
    return token;
}

/* Convert the text "0042" into a NumberToken {42, 4}.
 * Very long numbers are capped so they cannot overflow an int. */
NumberToken number_from_text(const char *text)
{
    int digits = (int)strlen(text);
    int value;

    if (digits > 9) {
        value = 999999999;
    } else {
        value = atoi(text);
    }
    return make_number(value, digits);
}

/* ================================================================
 *  Calendar logic
 * ================================================================ */

/* Leap year rule (Gregorian calendar):
 *   divisible by 400                  -> leap year
 *   divisible by 100 (but not by 400) -> NOT a leap year
 *   divisible by 4   (but not by 100) -> leap year
 *   otherwise                         -> NOT a leap year */
int is_leap_year(int year)
{
    if (year % 400 == 0) return 1;
    if (year % 100 == 0) return 0;
    if (year % 4   == 0) return 1;
    return 0;
}

/* Human-readable explanation of the leap year decision. */
const char *leap_year_reason(int year)
{
    if (year % 400 == 0) return "divisible by 400";
    if (year % 100 == 0) return "divisible by 100 but not by 400";
    if (year % 4   == 0) return "divisible by 4 but not by 100";
    return "not divisible by 4";
}

/* Number of days in a month (month must be 1..12). */
int days_in_month(int month, int year)
{
    if (month == 2 && is_leap_year(year)) {
        return 29;
    }
    return DAYS_PER_MONTH[month - 1];
}

/* Day of the week using Sakamoto's method.
 * Returns 0 = Sunday, 1 = Monday, ... 6 = Saturday. */
int day_of_week(int day, int month, int year)
{
    static const int offset[12] = {0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4};

    if (month < 3) {
        year = year - 1;
    }
    return (year + year / 4 - year / 100 + year / 400
            + offset[month - 1] + day) % 7;
}

/* Position of the date inside its year (1 January = 1). */
int day_of_year(int day, int month, int year)
{
    int total = day;
    int m;

    for (m = 1; m < month; m++) {
        total += days_in_month(m, year);
    }
    return total;
}

/* ================================================================
 *  Validation
 * ================================================================ */

/* Check a date. Returns DATE_OK (0) or a combination of
 * DATE_ERR_YEAR, DATE_ERR_MONTH, DATE_ERR_DAY. */
int validate_date(int day, int month, int year)
{
    int errors = DATE_OK;
    int max_day;

    if (year < 1 || year > 9999) {
        errors |= DATE_ERR_YEAR;
    }

    if (month < 1 || month > 12) {
        errors |= DATE_ERR_MONTH;
        max_day = 31;               /* month unknown: use the largest */
    } else {
        max_day = days_in_month(month, year);
    }

    if (day < 1 || day > max_day) {
        errors |= DATE_ERR_DAY;
    }

    return errors;
}

/* Check a time. Returns TIME_OK (0) or a combination of
 * TIME_ERR_HOUR, TIME_ERR_MINUTE, TIME_ERR_SECOND.
 *   FORMAT_24H : hour must be 0..23
 *   FORMAT_AM / FORMAT_PM : hour must be 1..12 */
int validate_time(int hour, int minute, int second, int format)
{
    int errors = TIME_OK;

    if (format == FORMAT_24H) {
        if (hour < 0 || hour > 23) errors |= TIME_ERR_HOUR;
    } else {
        if (hour < 1 || hour > 12) errors |= TIME_ERR_HOUR;
    }

    if (minute < 0 || minute > 59) errors |= TIME_ERR_MINUTE;
    if (second < 0 || second > 59) errors |= TIME_ERR_SECOND;

    return errors;
}

/* ================================================================
 *  12-hour <-> 24-hour conversion
 * ================================================================ */

/* 12-hour clock (with AM/PM) -> 24-hour hour.
 * 12 AM -> 0, 1..11 AM -> same, 12 PM -> 12, 1..11 PM -> +12. */
int to_24_hour(int hour, int format)
{
    int result;

    if (format == FORMAT_24H) {
        return hour;
    }
    result = hour % 12;
    if (format == FORMAT_PM) {
        result += 12;
    }
    return result;
}

/* 24-hour hour -> 12-hour hour (1..12). AM/PM is decided by hour < 12. */
int to_12_hour(int hour24)
{
    int result = hour24 % 12;
    if (result == 0) {
        result = 12;
    }
    return result;
}

/* ================================================================
 *  Semantic processing called from BISON
 * ================================================================ */

/* A list of problems found while validating one date or time.
 * "type" is a short label (day, month, ...), "text" is the message. */
#define MAX_PROBLEMS 6
#define PROBLEM_TEXT_SIZE 256

typedef struct {
    char type[12];
    char text[PROBLEM_TEXT_SIZE];
} Problem;

static void add_problem(Problem *list, int *count, const char *type,
                        const char *format, ...)
{
    va_list args;

    if (*count >= MAX_PROBLEMS) {
        return;
    }
    snprintf(list[*count].type, sizeof(list[*count].type), "%s", type);
    va_start(args, format);
    vsnprintf(list[*count].text, PROBLEM_TEXT_SIZE, format, args);
    va_end(args);
    (*count)++;
}

/* Print the problems as "Error: ..." lines (human mode) and as the
 * closing part of the JSON object (machine mode). */
static void report_problems(const Problem *list, int count)
{
    int i;
    char escaped[PROBLEM_TEXT_SIZE * 2];

    machine_add("\"errors\":[");
    for (i = 0; i < count; i++) {
        report_add("        Error: %s\n", list[i].text);
        json_escape(list[i].text, escaped, sizeof(escaped));
        machine_add("%s{\"type\":\"%s\",\"message\":\"%s\"}",
                    i > 0 ? "," : "", list[i].type, escaped);
    }
    machine_add("]}\n");
}

/* Width used to echo a number exactly as the user typed it
 * (so "05" stays "05" and "5" stays "5"). */
static int echo_width(int digits)
{
    return digits > 12 ? 12 : digits;
}

/* Validate a date, write a report, return 1 (valid) or 0 (invalid). */
int process_date(NumberToken day, NumberToken month, NumberToken year,
                 char separator)
{
    int errors = validate_date(day.value, month.value, year.value);
    int format_ok = (day.digits <= 2 && month.digits <= 2 &&
                     year.digits == 4);
    int valid = (errors == DATE_OK && format_ok);
    Problem problems[MAX_PROBLEMS];
    int problem_count = 0;
    char entered[96];

    snprintf(entered, sizeof(entered), "%0*d%c%0*d%c%0*d",
             echo_width(day.digits), day.value, separator,
             echo_width(month.digits), month.value, separator,
             echo_width(year.digits), year.value);

    report_add("  DATE  %s  ->  %s\n", entered, valid ? "VALID" : "INVALID");
    machine_add("{\"type\":\"date\",\"entered\":\"%s\",\"status\":\"%s\","
                "\"day\":%d,\"month\":%d,\"year\":%d,",
                entered, valid ? "VALID" : "INVALID",
                day.value, month.value, year.value);

    if (valid) {
        int leap = is_leap_year(year.value);
        const char *weekday = DAY_NAMES[day_of_week(day.value, month.value,
                                                    year.value)];

        report_add("        Leap year   : %s (%d is %s)\n",
                   leap ? "YES" : "NO", year.value,
                   leap_year_reason(year.value));
        report_add("        Month       : %s has %d days in %d\n",
                   MONTH_NAMES[month.value - 1],
                   days_in_month(month.value, year.value), year.value);
        report_add("        Day of week : %s\n", weekday);
        report_add("        Day of year : %d of %d\n",
                   day_of_year(day.value, month.value, year.value),
                   leap ? 366 : 365);

        machine_add("\"leap_year\":%s,\"leap_reason\":\"%s\","
                    "\"month_name\":\"%s\",\"days_in_month\":%d,"
                    "\"day_of_week\":\"%s\",\"day_of_year\":%d,"
                    "\"days_in_year\":%d,",
                    leap ? "true" : "false", leap_year_reason(year.value),
                    MONTH_NAMES[month.value - 1],
                    days_in_month(month.value, year.value), weekday,
                    day_of_year(day.value, month.value, year.value),
                    leap ? 366 : 365);
        report_problems(problems, 0);
        return 1;
    }

    /* ---- Explain every problem that was found ---- */
    if (!format_ok) {
        add_problem(problems, &problem_count, "format",
                    "wrong format. Use DD-MM-YYYY or DD/MM/YYYY "
                    "(day and month: 1-2 digits, year: exactly 4 digits; "
                    "found %d, %d and %d digits)",
                    day.digits, month.digits, year.digits);
    }

    if (errors & DATE_ERR_YEAR) {
        add_problem(problems, &problem_count, "year",
                    "year %d is out of range (must be 1 to 9999)",
                    year.value);
    }

    if (errors & DATE_ERR_MONTH) {
        add_problem(problems, &problem_count, "month",
                    "month %d is invalid (must be between 1 and 12)",
                    month.value);
    }

    if (errors & DATE_ERR_DAY) {
        if (errors & DATE_ERR_MONTH) {
            /* Month is unknown, so we can only say the day is impossible. */
            add_problem(problems, &problem_count, "day",
                        "day %d is invalid (no month has fewer "
                        "than 1 or more than 31 days)", day.value);
        } else if (day.value < 1) {
            add_problem(problems, &problem_count, "day",
                        "day %d is invalid (day must be at least 1)",
                        day.value);
        } else if (month.value == 2) {
            add_problem(problems, &problem_count, "day",
                        "day %d is invalid for February %d "
                        "(February %d has only %d days because %d is %s)",
                        day.value, year.value, year.value,
                        days_in_month(2, year.value), year.value,
                        is_leap_year(year.value) ? "a leap year"
                                                 : "not a leap year");
        } else {
            add_problem(problems, &problem_count, "day",
                        "day %d is invalid for %s "
                        "(%s has only %d days)",
                        day.value, MONTH_NAMES[month.value - 1],
                        MONTH_NAMES[month.value - 1],
                        days_in_month(month.value, year.value));
        }
    }

    report_problems(problems, problem_count);
    return 0;
}

/* Validate a time, write a report, return 1 (valid) or 0 (invalid). */
int process_time(NumberToken hour, NumberToken minute, int has_seconds,
                 NumberToken second, int format)
{
    int errors = validate_time(hour.value, minute.value, second.value,
                               format);
    int format_ok = (hour.digits <= 2 && minute.digits == 2 &&
                     (!has_seconds || second.digits == 2));
    int valid = (errors == TIME_OK && format_ok);
    int is_24h = (format == FORMAT_24H);
    Problem problems[MAX_PROBLEMS];
    int problem_count = 0;
    char time_text[64];
    const char *suffix = "";
    const char *meridiem_json = "null";
    int length;

    if (format == FORMAT_AM) { suffix = " AM"; meridiem_json = "\"AM\""; }
    if (format == FORMAT_PM) { suffix = " PM"; meridiem_json = "\"PM\""; }

    /* Rebuild the time as text so we can echo it in the report. */
    length = snprintf(time_text, sizeof(time_text), "%0*d:%0*d",
                      echo_width(hour.digits), hour.value,
                      echo_width(minute.digits), minute.value);
    if (has_seconds && length > 0 && length < (int)sizeof(time_text)) {
        length += snprintf(time_text + length, sizeof(time_text) - length,
                           ":%0*d", echo_width(second.digits), second.value);
    }
    if (length > 0 && length < (int)sizeof(time_text)) {
        snprintf(time_text + length, sizeof(time_text) - length,
                 "%s", suffix);
    }

    report_add("  TIME  %s (%s format)  ->  %s\n", time_text,
               is_24h ? "24-hour" : "12-hour", valid ? "VALID" : "INVALID");
    machine_add("{\"type\":\"time\",\"entered\":\"%s\",\"status\":\"%s\","
                "\"format\":\"%s\",\"hour\":%d,\"minute\":%d,"
                "\"second\":",
                time_text, valid ? "VALID" : "INVALID",
                is_24h ? "24-hour" : "12-hour", hour.value, minute.value);
    if (has_seconds) {
        machine_add("%d,", second.value);
    } else {
        machine_add("null,");
    }
    machine_add("\"meridiem\":%s,", meridiem_json);

    if (valid) {
        char seconds_text[8] = "";
        char equivalent[32];

        if (has_seconds) {
            snprintf(seconds_text, sizeof(seconds_text), ":%02d",
                     second.value);
        }

        if (is_24h) {
            snprintf(equivalent, sizeof(equivalent), "%02d:%02d%s %s",
                     to_12_hour(hour.value), minute.value, seconds_text,
                     hour.value < 12 ? "AM" : "PM");
            report_add("        12-hour equivalent : %s\n", equivalent);
        } else {
            snprintf(equivalent, sizeof(equivalent), "%02d:%02d%s",
                     to_24_hour(hour.value, format), minute.value,
                     seconds_text);
            report_add("        24-hour equivalent : %s\n", equivalent);
        }
        machine_add("\"equivalent\":\"%s\",\"equivalent_format\":\"%s\",",
                    equivalent, is_24h ? "12-hour" : "24-hour");
        report_problems(problems, 0);
        return 1;
    }

    /* ---- Explain every problem that was found ---- */
    if (!format_ok) {
        add_problem(problems, &problem_count, "format",
                    "wrong format. Use HH:MM or HH:MM:SS "
                    "(hour: 1-2 digits, minutes and seconds: exactly 2 "
                    "digits)");
    }

    if (errors & TIME_ERR_HOUR) {
        if (is_24h) {
            add_problem(problems, &problem_count, "hour",
                        "hour %d is invalid for 24-hour "
                        "format (must be 0 to 23)", hour.value);
        } else {
            add_problem(problems, &problem_count, "hour",
                        "hour %d is invalid for 12-hour "
                        "format (must be 1 to 12)", hour.value);
        }
    }

    if (errors & TIME_ERR_MINUTE) {
        add_problem(problems, &problem_count, "minute",
                    "minute %d is invalid (must be 0 to 59)", minute.value);
    }

    if (errors & TIME_ERR_SECOND) {
        add_problem(problems, &problem_count, "second",
                    "second %d is invalid (must be 0 to 59)", second.value);
    }

    report_problems(problems, problem_count);
    return 0;
}
