"""Offline prerequisite course-condition evaluation; not registration authorization."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from .course_lookup import CourseLookup, normalize_code, normalize_year, DEFAULT_COURSE_YEAR
from .config import CHUNKS_FILE

RULES_FILE = Path(__file__).with_name('prerequisite_rules.json')
MET = 'SATISFIED_ON_SUPPLIED_RECORD'
NOT_MET = 'NOT_SATISFIED_ON_SUPPLIED_RECORD'
UNKNOWN = 'UNDETERMINED'
CONDITIONAL = 'SATISFIED_IF_MINIMUM_GRADE_MET'
NOTICE = ('Course-condition check only, based on the supplied successfully completed Towson-equivalent '
          'course codes and explicitly same-term concurrent courses. Missing listed courses are not '
          'assumed completed. Grades, official equivalencies, placement, class standing, credit '
          'restrictions and registration permissions may require separate verification. '
          'Consult your assigned academic advisor or advising office before making final decisions.')


def validate_rule(node):
    if not isinstance(node, dict):
        raise ValueError('Rule node must be an object')
    keys = set(node)
    if keys == {'course', 'concurrent_allowed'}:
        if normalize_code(node['course']) != node['course'] or type(node['concurrent_allowed']) is not bool:
            raise ValueError('Invalid course rule')
    elif keys in ({'all_of'}, {'any_of'}):
        children = next(iter(node.values()))
        if not isinstance(children, list) or not children:
            raise ValueError('Rule group must have children')
        for child in children:
            validate_rule(child)
    elif keys == {'minimum_grade'}:
        grade = node['minimum_grade']
        if (not isinstance(grade, dict) or set(grade) != {'courses', 'value'} or
            not isinstance(grade['courses'], list) or not grade['courses'] or
            any(not isinstance(c, str) or normalize_code(c) != c for c in grade['courses']) or
            len(set(grade['courses'])) != len(grade['courses']) or
            type(grade['value']) not in (int, float) or not 0 <= grade['value'] <= 4):
            raise ValueError('Invalid minimum grade rule')
    elif keys == {'unknown_condition'}:
        if not isinstance(node['unknown_condition'], str) or not node['unknown_condition'].strip():
            raise ValueError('Invalid unknown condition')
    else:
        raise ValueError('Unrecognized rule node')


def evaluate_rule(node, completed, concurrent, *, assume_minimum_grades=False):
    """Three-valued evaluation; groups preserve alternatives and unknowns."""
    if 'course' in node:
        code = node['course']
        met = code in completed or (node['concurrent_allowed'] and code in concurrent)
        return {**node, 'status': MET if met else NOT_MET,
                'matched_by': 'completed' if code in completed else 'concurrent' if met else None}
    if 'minimum_grade' in node:
        grade = node['minimum_grade']
        matched = [code for code in grade['courses'] if code in completed]
        status = (MET if assume_minimum_grades else UNKNOWN) if matched else NOT_MET
        return {**node, 'status': status, 'qualifying_completed_courses': matched}
    if 'unknown_condition' in node:
        return {**node, 'status': UNKNOWN}
    key = 'all_of' if 'all_of' in node else 'any_of'
    children = [evaluate_rule(child, completed, concurrent, assume_minimum_grades=assume_minimum_grades) for child in node[key]]
    states = [child['status'] for child in children]
    if key == 'all_of':
        status = NOT_MET if NOT_MET in states else UNKNOWN if UNKNOWN in states else MET
    else:
        status = MET if MET in states else UNKNOWN if UNKNOWN in states else NOT_MET
    return {key: children, 'status': status}


def _grade_assumptions(tree):
    """Collect grade conditions on a successful hypothetical path only."""
    if tree['status'] != MET:
        return []
    if 'minimum_grade' in tree:
        return [{'courses': tree['qualifying_completed_courses'],
                 'minimum_grade': tree['minimum_grade']['value']}]
    if 'all_of' in tree:
        return [condition for child in tree['all_of'] for condition in _grade_assumptions(child)]
    if 'any_of' in tree:
        # Choose a satisfied branch with the fewest grade assumptions.
        options = [_grade_assumptions(child) for child in tree['any_of'] if child['status'] == MET]
        return min(options, key=len)
    return []


class PrerequisiteEngine:
    def __init__(self, chunks_path=CHUNKS_FILE, rules_path=RULES_FILE):
        self.lookup_service = CourseLookup(chunks_path)
        data = json.loads(Path(rules_path).read_text(encoding='utf-8'))
        if data['schema_version'] not in (1, 2):
            raise ValueError('Unsupported prerequisite rules version')
        self.year = normalize_year(data['catalog_year'])
        self.rules = data['rules']
        for code, entry in self.rules.items():
            if normalize_code(code) != code:
                raise ValueError('Noncanonical rule code')
            if entry['rule'] is not None:
                validate_rule(entry['rule'])

    def evaluate(self, course_code, *, completed_courses=(), concurrent_courses=(), catalog_year=DEFAULT_COURSE_YEAR):
        code = normalize_code(course_code)
        year = normalize_year(catalog_year)
        completed = {normalize_code(x) for x in completed_courses}
        concurrent = {normalize_code(x) for x in concurrent_courses}
        result = self.lookup_service.lookup(code, catalog_year=year)
        base = {'course_code': code, 'catalog_year': year, 'status': UNKNOWN,
                'rule_status': None, 'evaluation': None, 'notes': [], 'notice': NOTICE,
                'source': result['record'], 'requirement_evidence': result['requirement_evidence']}
        if result['status'] != 'COURSE_FOUND':
            return {**base, 'rule_status': result['status']}
        entry = self.rules.get(code) if year == self.year else None
        if entry is None:
            return {**base, 'rule_status': 'RULE_NOT_AVAILABLE'}
        source = result['record']
        meta = source['metadata']
        if (source['chunk_id'] != entry['source_chunk_id'] or
            hashlib.sha256(source['text'].encode('utf-8')).hexdigest() != entry['source_text_sha256'] or
            meta['source_file'] != entry['source_file'] or meta['catalog_pages'] != entry['catalog_pages']):
            return {**base, 'rule_status': 'SOURCE_MISMATCH'}
        base['notes'] = entry['notes']
        if entry['rule'] is None:
            return {**base, 'rule_status': 'NO_EXPLICIT_LABEL_FOUND'}
        evaluated = evaluate_rule(entry['rule'], completed, concurrent)
        result = {**base, 'rule_status': 'ENCODED_RULE', 'status': evaluated['status'], 'evaluation': evaluated}
        if evaluated['status'] == UNKNOWN:
            hypothetical = evaluate_rule(entry['rule'], completed, concurrent, assume_minimum_grades=True)
            if hypothetical['status'] == MET:
                assumptions = _grade_assumptions(hypothetical)
                if assumptions:
                    result['conditional_status'] = CONDITIONAL
                    result['grade_conditions'] = assumptions
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('course_code')
    parser.add_argument('--completed', nargs='*', default=[])
    parser.add_argument('--concurrent', nargs='*', default=[], help='Courses explicitly planned in the same term as target')
    parser.add_argument('--catalog-year', default=DEFAULT_COURSE_YEAR)
    parser.add_argument('--chunks', type=Path, default=CHUNKS_FILE)
    parser.add_argument('--rules', type=Path, default=RULES_FILE)
    args = parser.parse_args()
    engine = PrerequisiteEngine(args.chunks, args.rules)
    result = engine.evaluate(args.course_code, completed_courses=args.completed,
                             concurrent_courses=args.concurrent, catalog_year=args.catalog_year)
    print(json.dumps(result, indent=2, ensure_ascii=True))

if __name__ == '__main__':
    main()
