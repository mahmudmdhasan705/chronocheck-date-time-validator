
import json
import subprocess
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
PARSER = ROOT / "bin" / "datetime_parser"

st.set_page_config(
    page_title="ChronoCheck | Date & Time Validator",
    page_icon="⏱️",
    layout="wide"
)

st.markdown("""
<style>
.main {
    background-color: #f7f9fc;
}
.block-container {
    max-width: 1050px;
    padding-top: 2rem;
}
.hero {
    padding: 28px;
    border-radius: 18px;
    background: linear-gradient(120deg, #142d4e, #2563a6);
    color: white;
    margin-bottom: 25px;
}
.hero h1 {
    color: white;
    margin-bottom: 5px;
}
.hero p {
    color: #e1eaf5;
}
.result {
    padding: 18px;
    border-radius: 12px;
    background: #eef3f9;
    margin: 12px 0;
}
</style>
""", unsafe_allow_html=True)

st.markdown("""
<div class="hero">
    <h1>⏱️ ChronoCheck</h1>
    <p>Smart Date & Time Validation System</p>
    <p>Powered by Flex, Bison and C Compiler</p>
</div>
""", unsafe_allow_html=True)


@st.cache_resource
def build_parser():
    result = subprocess.run(
        ["make"],
        cwd=ROOT,
        capture_output=True,
        text=True
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr or result.stdout)
    return True


try:
    build_parser()
except Exception as error:
    st.error("Parser compilation failed.")
    st.code(str(error))
    st.stop()


def run_combined(statement):
    completed = subprocess.run(
        [str(PARSER), "--json"],
        input=statement + "\n",
        capture_output=True,
        text=True,
        timeout=5
    )

    if completed.returncode != 0:
        raise RuntimeError(completed.stderr)

    records = []
    for line in completed.stdout.splitlines():
        if line.strip():
            records.append(json.loads(line))

    return records


def show_records(records):
    result = next(
        (r for r in records if r.get("type") == "result"),
        {}
    )

    status = result.get("status", "INVALID")

    if status == "VALID":
        st.success("VALID — Your input is correct!")
    else:
        st.error("INVALID — Please check your input.")

    for record in records:
        kind = record.get("type")

        if kind == "date":
            st.subheader("📅 Date Analysis")
            st.write("**Entered:**", record.get("entered"))
            st.write("**Status:**", record.get("status"))

            if record.get("status") == "VALID":
                st.write("**Month:**", record["month_name"])
                st.write("**Leap Year:**", "Yes" if record["leap_year"] else "No")
                st.write("**Days in Month:**", record["days_in_month"])
                st.write("**Day of Week:**", record["day_of_week"])
                st.write(
                    "**Day of Year:**",
                    f'{record["day_of_year"]} of {record["days_in_year"]}'
                )

            for error in record.get("errors", []):
                st.warning(error.get("message"))

        elif kind == "time":
            st.subheader("🕒 Time Analysis")
            st.write("**Entered:**", record.get("entered"))
            st.write("**Status:**", record.get("status"))

            if record.get("status") == "VALID":
                st.write("**Format:**", record["format"])
                st.write("**Equivalent Time:**", record["equivalent"])

            for error in record.get("errors", []):
                st.warning(error.get("message"))

        elif kind == "error":
            st.warning(record.get("message", "Parser error"))


st.subheader("Choose Validation Mode")

mode = st.radio(
    "Validation type",
    ["Date Validation", "Time Validation", "Combined Validation"],
    horizontal=True
)

if mode == "Date Validation":
    st.info("Format: DD-MM-YYYY or DD/MM/YYYY")

    with st.form("date_form"):
        value = st.text_input(
            "Enter Date",
            placeholder="29-02-2024"
        )
        submitted = st.form_submit_button(
            "Validate Date",
            use_container_width=True
        )

    if submitted:
        try:
            from backend.parser_bridge import validate

            result = validate("date", value)
            show_records([
                {
                    "type": "date",
                    "entered": result["entered"],
                    "status": result["status"],
                    **result["details"],
                    "errors": [
                        {"message": e["message"]}
                        for e in result["errors"]
                    ]
                }
            ])

            with st.expander("Compiler Analysis"):
                st.write("**Lexical:**", result["stages"]["lexical"])
                st.write("**Syntax:**", result["stages"]["syntax"])
                st.write("**Semantic:**", result["stages"]["semantic"])
                st.json(result["tokens"])

        except Exception as error:
            st.error(str(error))


elif mode == "Time Validation":
    st.info("Format: HH:MM, HH:MM:SS or HH:MM AM/PM")

    with st.form("time_form"):
        value = st.text_input(
            "Enter Time",
            placeholder="10:30 PM"
        )
        submitted = st.form_submit_button(
            "Validate Time",
            use_container_width=True
        )

    if submitted:
        try:
            from backend.parser_bridge import validate

            result = validate("time", value)
            show_records([
                {
                    "type": "time",
                    "entered": result["entered"],
                    "status": result["status"],
                    **result["details"],
                    "format": result["details"].get("format"),
                    "equivalent": result["details"].get("equivalent"),
                    "errors": [
                        {"message": e["message"]}
                        for e in result["errors"]
                    ]
                }
            ])

            with st.expander("Compiler Analysis"):
                st.write("**Lexical:**", result["stages"]["lexical"])
                st.write("**Syntax:**", result["stages"]["syntax"])
                st.write("**Semantic:**", result["stages"]["semantic"])
                st.json(result["tokens"])

        except Exception as error:
            st.error(str(error))


else:
    st.info("Example: DATE 29-02-2024 TIME 10:30 PM")

    with st.form("combined_form"):
        value = st.text_input(
            "Enter Date and Time Expression",
            placeholder="DATE 29-02-2024 TIME 10:30 PM"
        )
        submitted = st.form_submit_button(
            "Validate Date & Time",
            use_container_width=True
        )

    if submitted:
        try:
            records = run_combined(value)
            show_records(records)

            with st.expander("Compiler Token Analysis"):
                tokens = [
                    r for r in records
                    if r.get("type") == "token"
                ]
                st.dataframe(tokens, use_container_width=True)

            with st.expander("Complete Parser Output"):
                st.json(records)

        except Exception as error:
            st.error(str(error))


st.divider()
st.caption(
    "ChronoCheck | Compiler Design Project | "
    "Built with Python, Streamlit, Flex, Bison and C"
)
