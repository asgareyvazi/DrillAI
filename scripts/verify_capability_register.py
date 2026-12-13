#!/usr/bin/env python3
"""Check the legacy inventory against the separately checked runtime catalogue.

This verifies declared identity and scope only; it does not certify a formula or product workflow.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ('version', 'source', 'assumptions', 'limitations')


def check(register: list[dict], catalogue: list[dict]) -> list[str]:
    errors = []
    for label, rows in (('register', register), ('catalogue', catalogue)):
        counts = Counter(row.get('id') for row in rows)
        if any(not key or count != 1 for key, count in counts.items()):
            errors.append(f'{label}: missing or duplicate engine id')
    reg = {row['id']: row for row in register if row.get('id')}
    cat = {row['id']: row for row in catalogue if row.get('id')}
    if reg.keys() != cat.keys():
        errors.append(f'engine mismatch: missing={sorted(cat.keys() - reg.keys())} extra={sorted(reg.keys() - cat.keys())}')
    for key in reg.keys() & cat.keys():
        for field in FIELDS:
            if reg[key].get(field) != cat[key].get(field):
                errors.append(f'{key}: {field} differs from catalogue')
        if reg[key].get('field_vendor_customer_validation') != 'NOT_MEASURED':
            errors.append(f'{key}: field/vendor/customer validation claim requires review')
        if reg[key].get('status') not in {'UNKNOWN', 'NEEDS_FIELD_VALIDATION'}:
            errors.append(f'{key}: unreviewed legacy assurance status')
    return errors


def main() -> int:
    register = json.loads((ROOT / 'docs/DRILLAI-ENGINEERING-CAPABILITY-REGISTER.json').read_text(encoding='utf-8'))
    catalogue = json.loads((ROOT / 'docs/ENGINEERING_CAPABILITY_CATALOGUE.json').read_text(encoding='utf-8'))
    errors = check(register['engines'], catalogue['engines'])
    if errors:
        print('\n'.join(errors))
        return 1
    print(f"Legacy register matches {len(register['engines'])} catalogue identities/versions/scope; not engineering validation.")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
