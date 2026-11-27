"""Connect exact lookup and reviewed course-condition rules to parsed requests."""
from .course_lookup import DEFAULT_COURSE_YEAR, CourseLookup
from .prerequisite_engine import PrerequisiteEngine, CONDITIONAL


def dispatch_prerequisite(request):
    def missing(message):
        return {"status": "INSUFFICIENT_INFORMATION", "message": message}

    targets = request.target_courses
    if not targets:
        return missing("Please specify the Towson course code whose prerequisites you want to check. A course name or a list of completed courses alone is not enough for this exact lookup.")
    if request.comparison_catalog_year:
        return missing("Historical prerequisite comparisons are not supported. The available course descriptions are from 2026-2027 only.")
    year = request.catalog_year or DEFAULT_COURSE_YEAR
    if request.intent == "PREREQUISITE_LOOKUP":
        lookup = CourseLookup()
        records = [lookup.lookup(code, catalog_year=year) for code in targets]
        return {"status": "PREREQUISITE_LOOKUP_RESULT", "catalog_year": year, "courses": records}
    if request.transfer_courses or request.source_courses or request.transfer_institution:
        return missing("Prerequisite checks require successfully completed Towson-equivalent course codes. Transfer coursework is not automatically treated as an official equivalent. Please verify your equivalencies before supplying the course-only record.")
    if not (request.completed_courses or request.concurrent_courses or request.in_progress_courses):
        return missing("Please supply the successfully completed Towson-equivalent course codes for the prerequisite check, using synthetic or approved data. If no courses have been completed, ask for the published prerequisite conditions instead.")
    engine = PrerequisiteEngine()
    records = [engine.evaluate(code, completed_courses=request.completed_courses,
                               concurrent_courses=request.concurrent_courses,
                               catalog_year=year) for code in targets]
    return {"status": "PREREQUISITE_EVALUATION_RESULT", "catalog_year": year, "courses": records}


def format_prerequisite_result(result):
    """Render authoritative condition statuses and source excerpts without an LLM."""
    lookup = result["status"] == "PREREQUISITE_LOOKUP_RESULT"
    lines = []
    for item in result["courses"]:
        code, year = item["course_code"], item["catalog_year"]
        lines.append(f"**{code} — {year} catalog**")
        source = item.get("record") if lookup else item.get("source")
        if not source:
            status = item.get("status") if lookup else item.get("rule_status")
            if status == "NO_CATALOG_COVERAGE":
                lines.append("Course descriptions for this year are unavailable. Only 2026-2027 descriptions are indexed.")
            else:
                lines.append("No exact course description found in the selected catalog.")
            continue
        if not lookup:
            labels = {
                "SATISFIED_ON_SUPPLIED_RECORD": "Encoded conditions satisfied on the supplied record.",
                "NOT_SATISFIED_ON_SUPPLIED_RECORD": "Encoded conditions not satisfied on the supplied record.",
                "UNDETERMINED": "Prerequisite satisfaction cannot be determined from the supplied record and available rules.",
            }
            if item.get("conditional_status") == CONDITIONAL:
                assumptions = []
                for condition in item["grade_conditions"]:
                    courses = condition["courses"]
                    course_text = courses[0] if len(courses) == 1 else "at least one of " + ", ".join(courses)
                    assumptions.append(f"you completed {course_text} with a grade equivalent of {condition['minimum_grade']:.2f} or higher")
                lines.append(f"Assuming {' and '.join(assumptions)}, your supplied coursework meets the encoded prerequisite conditions for {code}. The grade requirement has not been verified; no actual grade is needed for this conditional check.")
            else:
                lines.append(labels[item["status"]])
            if item["rule_status"] == "RULE_NOT_AVAILABLE":
                lines.append("A reviewed executable rule is not available for this course.")
            elif item["rule_status"] == "SOURCE_MISMATCH":
                lines.append("The saved rule does not match the catalog evidence; no eligibility conclusion was made.")
            def tree(node):
                if "course" in node:
                    return node["course"] + (" (concurrent allowed)" if node["concurrent_allowed"] else "") + " — " + {"SATISFIED_ON_SUPPLIED_RECORD":"met", "NOT_SATISFIED_ON_SUPPLIED_RECORD":"not met", "UNDETERMINED":"unknown"}[node["status"]]
                if "minimum_grade" in node:
                    grade = node["minimum_grade"]
                    return "Minimum grade equivalent of " + f"{grade['value']:.2f}" + " or higher in a qualifying course — " + ("not verified" if node["status"] == "UNDETERMINED" else "no qualifying completed course supplied")
                if "unknown_condition" in node:
                    return node["unknown_condition"] + " — unknown"
                key = "all_of" if "all_of" in node else "any_of"
                return "(" + (" AND " if key == "all_of" else " OR ").join(tree(x) for x in node[key]) + ")"
            if item.get("evaluation"):
                lines.append("Evaluated conditions: " + tree(item["evaluation"]))
            lines.extend(item.get("notes", []))
        evidence = item["requirement_evidence"]
        for key in ("prerequisites", "corequisites"):
            for entry in evidence[key]:
                lines.append(f"**{entry['label']}:** {entry['text']}")
        if evidence["status"] != "LABELED_EVIDENCE_FOUND":
            lines.append("No usable explicit prerequisite/corequisite label was found. This does not establish unrestricted enrollment.")
        # Include full description in deterministic output to preserve unlabeled restrictions.
        lines.append("**Catalog course description:**\n\n" + source["text"])
        meta = source["metadata"]
        pages = ", ".join(str(p) for p in meta["catalog_pages"])
        lines.append(f"Source: {meta['source_file']}, catalog page(s) {pages}.")
        if not lookup:
            lines.append(item["notice"])
    return "\n\n".join(lines)
