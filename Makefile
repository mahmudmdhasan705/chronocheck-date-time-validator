# Date-Time Validator - Makefile (Linux / Ubuntu)
#
#   make          build the Flex/Bison/C parser  ->  bin/datetime_parser
#   make setup    create a Python virtual environment and install Flask
#   make run      build the parser and start the web application
#   make test     run the command-line tests and the web-backend tests
#   make clean    remove generated build files (parser, lex.yy.c, ...)
#   make distclean   clean + remove the virtual environment
#
# Optional:  make run HOST=0.0.0.0 PORT=8080

CC       = gcc
CFLAGS   = -Wall -Wextra -g -O2
SRC_DIR  = compiler
BUILD_DIR = build
BIN_DIR  = bin
TARGET   = $(BIN_DIR)/datetime_parser

VENV     = .venv
PYTHON   = $(VENV)/bin/python
HOST    ?= 127.0.0.1
PORT    ?= 5000

.PHONY: all setup run test test-cli test-web clean distclean

all: $(TARGET)

# Step 1: BISON turns the grammar (parser.y) into parser.tab.c / parser.tab.h
$(BUILD_DIR)/parser.tab.c $(BUILD_DIR)/parser.tab.h: $(SRC_DIR)/parser.y
	mkdir -p $(BUILD_DIR)
	bison -d -o $(BUILD_DIR)/parser.tab.c $(SRC_DIR)/parser.y

# Step 2: FLEX turns the scanner rules (lexer.l) into lex.yy.c
$(BUILD_DIR)/lex.yy.c: $(SRC_DIR)/lexer.l $(BUILD_DIR)/parser.tab.h
	flex -o $(BUILD_DIR)/lex.yy.c $(SRC_DIR)/lexer.l

# Step 3: GCC compiles the generated files plus date_time.c into one program
$(TARGET): $(BUILD_DIR)/parser.tab.c $(BUILD_DIR)/lex.yy.c \
           $(SRC_DIR)/date_time.c $(SRC_DIR)/date_time.h
	mkdir -p $(BIN_DIR)
	$(CC) $(CFLAGS) -I$(SRC_DIR) -I$(BUILD_DIR) -o $(TARGET) \
	    $(BUILD_DIR)/parser.tab.c $(BUILD_DIR)/lex.yy.c $(SRC_DIR)/date_time.c

# Python virtual environment with Flask
$(VENV)/.installed: requirements.txt
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install --upgrade pip
	$(VENV)/bin/pip install -r requirements.txt
	touch $(VENV)/.installed

setup: $(VENV)/.installed

# Start the web application (builds the parser first if needed)
run: $(TARGET) setup
	HOST=$(HOST) PORT=$(PORT) $(PYTHON) backend/app.py

test: test-cli test-web

test-cli: $(TARGET)
	bash tests/run_cli_tests.sh

test-web: $(TARGET) setup
	$(PYTHON) -m unittest discover -s tests -v

clean:
	rm -rf $(BUILD_DIR) $(BIN_DIR)
	find . -name __pycache__ -type d -prune -exec rm -rf {} +

distclean: clean
	rm -rf $(VENV)
