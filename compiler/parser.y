%{
/*
 * parser.y  -  BISON syntax analyzer
 * ---------------------------------------------------------------
 * Receives tokens from FLEX (lexer.l), checks that they follow the
 * grammar of the date/time language, and runs semantic actions that
 * call the C validation functions in date_time.c.
 *
 * Input language (one expression per line):
 *   DATE dd-mm-yyyy          or   DATE dd/mm/yyyy
 *   TIME hh:mm  [:ss]        (24-hour)
 *   TIME hh:mm  [:ss] AM|PM  (12-hour)
 *   DATE ...  TIME ...       (date-time on one line, either order)
 * ---------------------------------------------------------------
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include "date_time.h"

int  yylex(void);
void yyerror(const char *message);
void report_error(const char *kind, int column, const char *message);

extern FILE *yyin;
extern int   token_start_col;
extern int   statement_line;
extern int   lex_error_reported;
extern int   header_printed;
extern char  line_text[LINE_TEXT_SIZE];

/* Counters for the final summary */
static int total_count   = 0;
static int valid_count   = 0;
static int invalid_count = 0;

/* Syntax and lexical error messages are collected here and printed
 * when the whole line has been read, so the full line can be shown. */
#define ERROR_BUFFER_SIZE 2048
static char error_buffer[ERROR_BUFFER_SIZE] = "";

static void print_line_header(void);
static void record_result(int valid);
%}

/* Put the NumberToken type in parser.tab.h BEFORE the union that uses it */
%code requires {
    #include "date_time.h"
}

/* Give readable names to tokens in syntax error messages */
%define parse.error verbose

/* Types of values that tokens and rules can carry */
%union {
    NumberToken num;    /* value of a NUMBER token                  */
    int         flag;   /* 1/0 validity, or a FORMAT_xxx constant   */
}

/* ----- Tokens (these names are returned by lexer.l) ----- */
%token END 0 "end of input"
%token DATE_KW    "DATE"
%token TIME_KW    "TIME"
%token <num> NUMBER "number"
%token DASH       "dash (-)"
%token SLASH      "slash (/)"
%token COLON      "colon (:)"
%token AM         "AM"
%token PM         "PM"
%token NEWLINE    "end of line"
%token INVALID_CHAR "invalid character"

/* Non-terminals that carry a value */
%type <flag> date_stmt time_stmt meridiem

%%

/* ---------------------------------------------------------------
 *  GRAMMAR RULES
 * --------------------------------------------------------------- */

/* Rule 1: a program is zero or more lines */
program
    : /* empty */
    | program line
    ;

/* Rule 2: a line is empty, a statement, or a line with a syntax error */
line
    : NEWLINE
    | statement NEWLINE
    | error NEWLINE
        {
            /* Syntax error: throw away partial results, show the line
             * and the collected error messages, then go on with the
             * next line. */
            report_clear();
            print_line_header();
            fputs(error_buffer, stdout);
            if (machine_mode) {
                printf("{\"type\":\"result\",\"status\":\"INVALID\"}\n");
            } else {
                printf("  Result: INVALID (syntax error)\n");
            }
            error_buffer[0] = '\0';
            total_count++;
            invalid_count++;
            lex_error_reported = 0;
            yyerrok;
        }
    ;

/* Rule 3: a statement is a date, a time, or a date-time pair */
statement
    : date_stmt
        { record_result($1); }
    | time_stmt
        { record_result($1); }
    | date_stmt time_stmt
        {
            int ok = ($1 && $2);
            report_combined("DATE-TIME", ok);
            record_result(ok);
        }
    | time_stmt date_stmt
        {
            int ok = ($1 && $2);
            report_combined("TIME-DATE", ok);
            record_result(ok);
        }
    ;

/* Rule 4: a date uses '-' or '/' (the same separator twice) */
date_stmt
    : DATE_KW NUMBER DASH NUMBER DASH NUMBER
        { $$ = process_date($2, $4, $6, '-'); }
    | DATE_KW NUMBER SLASH NUMBER SLASH NUMBER
        { $$ = process_date($2, $4, $6, '/'); }
    ;

/* Rule 5: a time has hh:mm or hh:mm:ss, with optional AM/PM */
time_stmt
    : TIME_KW NUMBER COLON NUMBER
        { $$ = process_time($2, $4, 0, make_number(0, 2), FORMAT_24H); }
    | TIME_KW NUMBER COLON NUMBER COLON NUMBER
        { $$ = process_time($2, $4, 1, $6, FORMAT_24H); }
    | TIME_KW NUMBER COLON NUMBER meridiem
        { $$ = process_time($2, $4, 0, make_number(0, 2), $5); }
    | TIME_KW NUMBER COLON NUMBER COLON NUMBER meridiem
        { $$ = process_time($2, $4, 1, $6, $7); }
    ;

/* Rule 6: AM or PM selects the 12-hour format */
meridiem
    : AM { $$ = FORMAT_AM; }
    | PM { $$ = FORMAT_PM; }
    ;

%%

/* ---------------------------------------------------------------
 *  Helper functions
 * --------------------------------------------------------------- */

/* Print "Line N: <text of the line>" once per input line. */
static void print_line_header(void)
{
    char text[LINE_TEXT_SIZE];
    int  length;

    if (header_printed || machine_mode) {
        return;
    }
    header_printed = 1;

    strncpy(text, line_text, sizeof(text) - 1);
    text[sizeof(text) - 1] = '\0';

    /* remove trailing spaces */
    length = (int)strlen(text);
    while (length > 0 && (text[length - 1] == ' ' || text[length - 1] == '\t')) {
        text[--length] = '\0';
    }

    printf("\nLine %d: %s\n", statement_line, text);
}

/* Show the collected report of an accepted statement and count it. */
static void record_result(int valid)
{
    print_line_header();
    report_flush();
    if (machine_mode) {
        printf("{\"type\":\"result\",\"status\":\"%s\"}\n",
               valid ? "VALID" : "INVALID");
    }
    total_count++;
    if (valid) {
        valid_count++;
    } else {
        invalid_count++;
    }
}

/* Remember an error message (used by yyerror and by the lexer).
 * It is printed later, under the line header (or as a JSON line in
 * --json mode). */
void report_error(const char *kind, int column, const char *message)
{
    size_t used = strlen(error_buffer);
    size_t room = ERROR_BUFFER_SIZE - used;
    int written;

    if (machine_mode) {
        char escaped[256];

        json_escape(message, escaped, sizeof(escaped));
        written = snprintf(error_buffer + used, room,
                 "{\"type\":\"error\",\"kind\":\"%s\",\"column\":%d,"
                 "\"message\":\"%s\"}\n",
                 strncmp(kind, "LEX", 3) == 0 ? "LEXICAL" : "SYNTAX",
                 column, escaped);
    } else {
        written = snprintf(error_buffer + used, room,
                 "  %s (column %d): %s\n", kind, column, message);
    }

    /* If the message did not fit completely, drop it entirely so that a
     * half-written (and therefore invalid) line is never printed. */
    if (written < 0 || (size_t)written >= room) {
        error_buffer[used] = '\0';
    }
}

/* BISON calls this function when it finds a syntax error. */
void yyerror(const char *message)
{
    /* If the lexer already reported an unknown character, do not
     * print a second, less helpful message for the same problem. */
    if (lex_error_reported) {
        return;
    }
    report_error("SYNTAX ERROR", token_start_col, message);
}

/* ---------------------------------------------------------------
 *  Program entry point
 * --------------------------------------------------------------- */
int main(int argc, char *argv[])
{
    const char *filename = NULL;
    int i;

    /* Options:  --json  machine-readable output (used by the web backend)
     *           -h      show usage
     * Any other argument is the name of an input file. */
    for (i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--json") == 0) {
            machine_mode = 1;
        } else if (strcmp(argv[i], "-h") == 0 ||
                   strcmp(argv[i], "--help") == 0) {
            printf("Usage: %s [--json] [input_file]\n", argv[0]);
            printf("  Reads one DATE/TIME expression per line from the file,\n");
            printf("  or from standard input if no file is given.\n");
            printf("  --json  print machine-readable JSON lines\n");
            return 0;
        } else {
            filename = argv[i];
        }
    }

    if (filename != NULL) {
        yyin = fopen(filename, "r");
        if (yyin == NULL) {
            perror(filename);
            return 1;
        }
        if (!machine_mode) {
            printf("Reading expressions from file: %s\n", filename);
        }
    } else {
        yyin = stdin;
        if (!machine_mode && isatty(fileno(stdin))) {
            printf("Date and Time Expression Parser\n");
            printf("Type one expression per line, for example:\n");
            printf("  DATE 29-02-2024\n");
            printf("  TIME 10:30 PM\n");
            printf("  DATE 31-12-2025 TIME 23:45\n");
            printf("Press Ctrl+D to finish.\n");
        }
    }

    yyparse();

    if (machine_mode) {
        printf("{\"type\":\"summary\",\"total\":%d,\"valid\":%d,"
               "\"invalid\":%d}\n", total_count, valid_count, invalid_count);
    } else {
        printf("\n==================== SUMMARY ====================\n");
        printf("  Expressions checked : %d\n", total_count);
        printf("  Valid               : %d\n", valid_count);
        printf("  Invalid             : %d\n", invalid_count);
        printf("=================================================\n");
    }

    if (yyin != stdin) {
        fclose(yyin);
    }
    return 0;
}
