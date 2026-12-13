"""Run the synthetic search cases and write the project's JUnit report."""

import argparse
from pathlib import Path
import xml.etree.ElementTree as xml

import test_search


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", default="results.xml")
    parser.add_argument("--case")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    suite = xml.Element("testsuite")
    failures = 0
    for name in dir(test_search):
        if not name.startswith("test_scenario_") or (args.case and name != args.case):
            continue
        test = getattr(test_search, name)
        case = xml.SubElement(
            suite, "testcase", name=name, file=Path(test.__code__.co_filename).name,
            line=str(test.__code__.co_firstlineno - 1),
        )
        properties = xml.SubElement(case, "properties")

        def property_value(key, value):
            xml.SubElement(properties, "property", name=key, value=value)

        try:
            test(property_value)
        except AssertionError:
            failures += 1
            xml.SubElement(case, "failure")
    xml.ElementTree(suite).write(args.report, encoding="utf-8")
    return int(bool(failures) and not args.report_only)


if __name__ == "__main__":
    raise SystemExit(main())
