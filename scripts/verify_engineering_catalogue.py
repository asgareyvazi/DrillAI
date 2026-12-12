#!/usr/bin/env python3
"""Generate/check a bounded bilingual engineering inventory, not an independent assurance audit."""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JSON_PATH = ROOT / 'docs/ENGINEERING_CAPABILITY_CATALOGUE.json'
EN_PATH = ROOT / 'docs/ENGINEERING_CAPABILITY_CATALOGUE.en.md'
FA_PATH = ROOT / 'docs/ENGINEERING_CAPABILITY_CATALOGUE.fa.md'
TESTS = {
    'drilling.mse': 'backend/tests/engines/test_mechanics.py',
    'hydraulics.concentric_circulation': 'backend/tests/engines/test_circulation_path.py',
    'hydraulics.laminar': 'backend/tests/engines/test_fluids.py',
    'hydraulics.power_law_pipe': 'backend/tests/engines/test_mission6_power_law.py',
    'integrity.barrier_envelope': 'backend/tests/engines/test_safety_engines.py',
    'offsets.similarity': 'backend/tests/engines/test_planning_engines.py',
    'optimization.pareto': 'backend/tests/engines/test_twin_optimization_engines.py',
    'optimization.sweep': 'backend/tests/engines/test_twin_optimization_engines.py',
    'readiness.assessment': 'backend/tests/engines/test_planning_engines.py',
    'schematic.well_model': 'backend/tests/engines/test_planning_engines.py',
    'torque_drag.soft_string': 'backend/tests/engines/test_mechanics.py',
    'trajectory.geometric_proximity': 'backend/tests/engines/test_proximity.py',
    'trajectory.minimum_curvature': 'backend/tests/engines/test_trajectory.py',
    'tubulars.api_5c3': 'backend/tests/engines/test_safety_engines.py',
    'twin.reconciliation': 'backend/tests/engines/test_twin_optimization_engines.py',
    'well_control.kill_sheet': 'backend/tests/engines/test_safety_engines.py',
    'wellbore.capacity': 'backend/tests/engines/test_fluids.py',
    'wellbore.multi_annulus_capacity': 'backend/tests/engines/test_multi_annulus.py',
}
PLANNED = ['turbulent hydraulics', 'Power Law full-well and annular hydraulics', 'Herschel-Bulkley rheology', 'hole cleaning',
           'cuttings transport', 'uncertainty-based anti-collision', 'advanced torque and drag', 'surge/swab',
           'casing design', 'tubular connection capacity', 'cementing', 'wellbore stability', 'kick tolerance',
           'MAASP', 'managed pressure drilling', 'drillstring design', 'casing-seat planning', 'pressure management',
           'well integrity', 'well economics', 'lifecycle performance', 'advanced optimization']
HISTORY = [
    {'revision': 'bfa066b', 'event': 'Initial repository commit; not current product capability evidence.'},
    {'revision': '09bef03', 'event': 'Early engine pack, including trajectory and fluid calculations.'},
    {'revision': '80aee9f', 'event': 'CP19 analytical software vectors; not field validation.'},
    {'revision': '658c4f0', 'event': 'Survey datum and station-time provenance.'},
    {'revision': 'd7526a1', 'event': 'Governed engineering products and OCR evidence.'},
    {'revision': '11e6cd2', 'event': 'OCR TSV quote and synthetic renderer correction; OCR acceptance remained open.'},
    {'revision': '85396bc', 'event': 'Hydraulics bracketing and bottoms-up geometry safeguards.'},
    {'revision': 'e212fa1', 'event': 'Capacity full-path validation and explicit TVD; incomplete design workflows.'},
    {'revision': '0735fc1', 'event': 'Evidence pagination test setup matches API ordering.'},
]


def build() -> tuple[str, str, str]:
    from drillai.engines.registry import load_default_engines

    engines = []
    for engine in sorted(load_default_engines().all(), key=lambda item: item.spec.key):
        spec = engine.spec.describe()
        source = Path(inspect.getsourcefile(engine._fn)).resolve()
        path = source.relative_to(ROOT).as_posix()
        sha = hashlib.sha256(source.read_bytes().replace(b'\r\n', b'\n')).hexdigest()
        key = spec['key']
        if key not in TESTS or not (ROOT / TESTS[key]).is_file():
            raise ValueError(f'missing reviewed primary test association for {key}')
        engines.append({
            'id': key, 'version': spec['version'], 'source': path, 'source_function': engine._fn.__name__,
            'source_sha256_lf': sha, 'status': ('NEEDS_FIELD_VALIDATION' if key in {'well_control.kill_sheet', 'tubulars.api_5c3'} else 'INDEPENDENT_SOFTWARE_REFERENCE_CHECKED' if key in {'hydraulics.power_law_pipe', 'wellbore.multi_annulus_capacity'} else 'IMPLEMENTED_NOT_INDEPENDENTLY_VALIDATED'),
            'registry_self_declaration': spec['validation_status'], 'summary': spec['summary'],
            'api': '/api/v1/wells/{well_id}/circulation-scenarios and /api/v1/registry/engines/{engine_key}/run' if key == 'hydraulics.concentric_circulation' else '/api/v1/registry/engines/{engine_key}/run', 'persistence': 'backend/src/drillai/db/models/engines.py:EngineRun',
            'ui': 'frontend/src/pages/engineering/IntegratedCirculationWorkspace.tsx (partial)' if key == 'hydraulics.concentric_circulation' else 'frontend/src/pages/engineering/CirculationWorkspace.tsx (partial)' if key in {'wellbore.capacity', 'wellbore.multi_annulus_capacity', 'hydraulics.laminar'} else 'frontend/src/pages/engineering/EngineeringWorkspace.tsx (generic runner)',
            'primary_tests': [TESTS[key], 'backend/tests/api/test_circulation_design_api.py'] if key == 'hydraulics.concentric_circulation' else [TESTS[key]], 'input_schema': spec['input_schema'], 'output_schema': spec['output_schema'],
            'units': spec['unit_contract'], 'assumptions': spec['assumptions'], 'limitations': spec['limitations'],
            'references_as_declared': spec['references'], 'dependencies': spec['consumes'], 'produces': spec['produces'],
            'latest_exact_sha_assurance': 'NOT_MEASURED_FOR_CURRENT_TREE',
            'field_vendor_customer_validation': 'NOT_MEASURED',
        })
    data = {'schema': 'drillai.capability-catalogue.v1', 'scope': 'initial source-linked inventory; independent per-engine audit, full history and product catalogue remain incomplete',
            'history_selected_events': HISTORY, 'engines': engines,
            'product_workflows': [
                {'id': 'wellbore.capacity.workspace', 'status': 'PARTIAL', 'ui': 'frontend/src/pages/engineering/CirculationWorkspace.tsx', 'missing': ['approved complete physical design workflow', 'real tubular and BHA provenance integration', 'independent design qualification', 'complete engineering reports']},
                {'id': 'hydraulics.ecd.workspace', 'status': 'PARTIAL', 'ui': 'frontend/src/pages/engineering/CirculationWorkspace.tsx', 'missing': ['independent verification of survey-linked Newtonian screening', 'non-Newtonian and equipment modeling', 'complete scenario comparison', 'review', 'report']},
                {'id': 'equipment.user_declared', 'status': 'PARTIAL', 'ui': 'frontend/src/pages/engineering/EquipmentCatalogue.tsx', 'api': '/api/v1/wells/{well_id}/circulation-sources', 'missing': ['verified manufacturer specifications and ratings', 'connection and tool restriction validation', 'complete BHA and full-well topology', 'browser and PostgreSQL concurrency evidence', 'downstream approved design integration']},
                {'id': 'equipment.component_bha', 'status': 'PARTIAL', 'api': '/api/v1/wells/{well_id}/circulation-sources', 'ui': 'frontend/src/pages/engineering/BhaDesigner.tsx', 'persistence': 'Artifact and ArtifactVersion; exact product and instance revision snapshots', 'missing': ['organization-wide reusable catalogue', 'authenticated source documents and ratings', 'connection qualification', 'full BHA passage profiles', 'complete governed scheduling and lifecycle propagation', 'field qualification']},
                {'id': 'flow.declared_topology', 'status': 'PARTIAL', 'api': '/api/v1/wells/{well_id}/circulation-sources', 'ui': 'frontend/src/pages/engineering/FlowTopologyEditor.tsx', 'persistence': 'Artifact and ArtifactVersion; exact BHA and architecture hashes', 'missing': ['verified ports and tool internals', 'general bidirectional or looped paths', 'full well and multi-path model', 'pressure losses and flow solver', 'governed schedule and complete rebind workflow', 'PostgreSQL/browser chain qualification', 'engineering validation']},
                {'id': 'program.topology_binding', 'status': 'PARTIAL', 'source': 'backend/src/drillai/engineering/service.py:_topology_snapshot_current', 'api': '/api/v1/engineering-products/{artifact_id}/versions', 'ui': 'frontend/src/pages/engineering/ProgramsProceduresWorkspace.tsx', 'test': 'backend/tests/api/test_circulation_design_api.py:test_explicit_topology_binds_bha_physical_geometry_and_rejects_stale_sources', 'persistence': 'Program immutable payload pins topology artifact, revision and SHA-256; topology pins BHA and architecture', 'missing': ['physical validation and flow solver', 'full Well Design scheduling', 'PostgreSQL concurrency verification of atomic rebind', 'governed complete workflow qualification', 'field/vendor validation']},
                {'id': 'anti_collision', 'status': 'PARTIAL', 'missing': ['uncertainty model', 'survey database integration', 'dedicated UI', 'review', 'report']},
                {'id': 'ocr.persian', 'status': 'PARTIAL', 'missing': ['passing deployed CP135 gate', 'independent holdout']},
            ],
            'future': [{'id': item.replace(' ', '_'), 'name': item, 'status': 'PLANNED', 'required_reference': 'NOT_SELECTED', 'validation': 'NOT_MEASURED'} for item in PLANNED],
            'notes': ['Status is deliberately conservative and does not imply independent, field, vendor or customer validation.',
                      'Registry metadata is self-declared. The source-linked historical examples are not a complete history audit.',
                      'Some planned topics have existing partial implementations; planned entries identify missing advanced scope, not an assertion that all related code is absent.']}
    # Reviewed supplemental product/history evidence is distinct from registry
    # declarations. Generate and check the complete catalogue, including it.
    supplement = json.loads((ROOT / 'docs/mission-reports/mission27-evidence/catalogue-supplement.json').read_text(encoding='utf-8'))
    expected_ids = {item['id'] for item in data['future']}
    if set(supplement['future_fields']) != expected_ids or len(supplement['historical_areas']) != 18:
        raise ValueError('Mission 27 supplement must cover all 22 planned domains and 18 historical areas')
    for item in data['future']:
        extra = supplement['future_fields'][item['id']]
        if set(extra) != {'mission27_gap', 'dependencies', 'acceptance_criteria'} or not all(extra.values()):
            raise ValueError(f"incomplete Mission 27 gap/dependency/acceptance for {item['id']}")
        item.update(extra)
    data['mission27_historical_areas'] = supplement['historical_areas']
    data['mission27_note'] = supplement['note']
    data['mission28_note'] = supplement['mission28_note']
    data['mission29_note'] = supplement['mission29_note']
    data['mission30_note'] = supplement['mission30_note']
    data['mission32_note'] = 'PARTIAL / NOT_ACCEPTED: narrow Newtonian screening only; catalogue, broad rheology, downstream scenario binding, independent software/field validation and deployed OCR acceptance remain open.'
    data['mission33_note'] = 'PARTIAL / NOT_ACCEPTED: user-declared unverified equipment items can be revision-pinned to each ordered straight-bore component; scenario staleness includes those revisions. This is not a verified catalogue, a complete BHA, or qualified full-well hydraulics.'
    data['mission34_note'] = 'PARTIAL / NOT_ACCEPTED: well-scoped declared product-pinned component instances and ordered planned/installed BHA revisions; bounded declared directed topology with exact physical geometry, component and BHA revisions. No authenticated catalogue, verified tool passages, network hydraulics, downstream governed products, or full A–E qualification.'
    data['mission35_note'] = 'PARTIAL / NOT_ACCEPTED: explicit Program revision pins a declared topology, checks its BHA and physical-architecture chain and blocks stale validation/export; Procedure eligibility reuses the Program gate. Historical evidence is not rebound. Full A–E, physics, product provenance and field acceptance remain open.'
    data['mission36_note'] = 'PARTIAL / NOT_ACCEPTED: a Program may explicitly rebind a current architecture, run and matching declared topology in one revision; source impact names are exposed. Equipment products retain optional user-declared segmented profiles, not used for pressure or physical verification. Full qualification, measured multi-model rheology and a new full-well engine remain open.'
    json_text = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + '\n'
    rows = [f"| `{e['id']}` | {e['version']} | `{e['status']}` | `{e['source']}` |" for e in engines]
    en = '\n'.join(['# Engineering capability inventory — preliminary', '',
        'This source-linked inventory is not the requested comprehensive historical/product catalogue or an independent engineering audit. No field, vendor or customer acceptance is implied.', '',
        '| Engine | Version | Status | Source |', '|---|---|---|---|', *rows, '',
        '## Historical milestones (selected, not exhaustive)', *[f"- `{h['revision']}` — {h['event']}" for h in HISTORY], '',
        '## Product workflow status', '- Capacity/circulation: PARTIAL — revisioned concentric physical geometry and persisted segmented multi-annulus runs exist; approved complete design and complete reports do not.',
        '- Hydraulics/ECD: PARTIAL — a declared limited Newtonian screen links exact survey revisions and depth profiles; independent validation, broad rheology, equipment and complete scenario comparison/review/report remain open.',
        '- Anti-collision: PARTIAL — `GEOMETRIC_PROXIMITY_ONLY`; no uncertainty model, integrated survey selection or dedicated workflow.',
        '- Persian OCR: NOT ACCEPTED on the unchanged deployed gate; independent holdout absent.', '',
        '## Future / incomplete advanced scopes', ', '.join(PLANNED) + '.', '',
        'See the JSON catalogue for input/output schemas, units, assumptions, limitations and self-declared references. The source SHA normalizes CRLF to LF.', ''])
    fa = '\n'.join(['# فهرست اولیه قابلیت‌های مهندسی', '',
        'این فهرست متصل به منبع، ممیزی مستقل یا فهرست جامع تاریخی و محصول نیست. اعتبارسنجی میدانی، پذیرش مشتری و تأیید سازنده اثبات نشده‌اند.', '',
        '| موتور | نسخه | وضعیت | منبع |', '|---|---|---|---|', *rows, '',
        '## نقاط تاریخی منتخب', '- `bfa066b`: آغاز مخزن؛ نشانه توانایی فعلی نیست.', '- `09bef03`: بسته اولیه محاسبات مسیر و سیالات.',
        '- `80aee9f`: آزمون‌های تحلیلی نرم‌افزاری؛ نه اعتبارسنجی میدانی.', '- `658c4f0`: منشأ مبنا و زمان برداشت مسیر.',
        '- `d7526a1`: محصولات مهندسی دارای حاکمیت و شواهد OCR.', '- `11e6cd2`: اصلاح OCR بدون احراز معیار پذیرش.',
        '- `85396bc` و `e212fa1`: محافظت عددی و هندسی ظرفیت و هیدرولیک.', '- `0735fc1`: ترتیب قطعی داده آزمون شواهد.', '',
        '## وضعیت گردش‌کار', '- ظرفیت و گردش: ناقص؛ هندسه فیزیکی متحدالمرکز نسخه‌دار و محاسبات چندحلقه‌ای بخش‌بندی‌شده ذخیره می‌شوند؛ طراحی کامل تأییدشده و گزارش جامع وجود ندارد.',
        '- هیدرولیک و ECD: ناقص؛ غربالگری محدود نیوتنی از نسخه دقیق برداشت و پروفیل عمق استفاده می‌کند اما اعتبارسنجی مستقل، رئولوژی گسترده، تجهیزات و مقایسه، بررسی و گزارش کامل وجود ندارد.',
        '- ضدبرخورد: فقط `GEOMETRIC_PROXIMITY_ONLY`؛ بدون عدم‌قطعیت و ضریب جدایش.',
        '- OCR فارسی: پذیرفته نشده؛ آزمون مستقل holdout موجود نیست.', '',
        '## حوزه‌های آینده', 'هیدرولیک آشفته، رئولوژی پیشرفته، پاک‌سازی چاه، عدم‌قطعیت ضدبرخورد، گشتاور و درگ، surge/swab، جداری، سیمان‌کاری، پایداری چاه، کنترل فشار، MPD، اقتصاد چاه و بهینه‌سازی پیشرفته.', '',
        'جزئیات ورودی، خروجی، واحد، فرض‌ها و منابع ادعاشده در JSON آمده است. هش منبع با نرمال‌سازی CRLF به LF محاسبه می‌شود.', ''])
    en += '\n## Mission 33 — checkpoint\nRevisioned user-declared equipment records may be pinned to ordered straight-bore components; changed catalogue sources make saved screening scenarios stale. No vendor verification, ratings, complete BHA or design approval is implied. See Mission 33 report.\n'
    fa += '\n## مأموریت ۳۳ — مرحله میانی\nرکوردهای نسخه‌دار و تأییدنشده تجهیزات اظهاری را می‌توان به اجزای مستقیم و مرتب‌شده پیوند داد؛ تغییر منبع موجب کهنگی سناریوی ذخیره‌شده می‌شود. تأیید سازنده، ظرفیت، BHA کامل یا تصویب طراحی اثبات نشده است.\n'
    en += '\n## Mission 34 — partial checkpoint\nWell-specific declared product-pinned component instances and ordered planned/installed BHA revisions are saved. A bounded directed graph binds exact physical architecture and BHA, checking component intervals, explicit tool areas, nozzle and annulus references; changed upstream sources make the graph stale. This is not a verified passage network or pressure solver and does not propagate into controlled programs or procedures.\n'
    fa += '\n## مأموریت ۳۴ — مرحله میانی ناقص\nنمونه جزء اظهاری مخصوص چاه با نسخه دقیق محصول و BHA برنامه یا نصب‌شده ذخیره می‌شود. نمودار جهت‌دار محدود به نسخه دقیق ساختار و BHA متصل است و بازه اجزا، سطح اظهاری ابزار، نازل و حلقوی را بررسی می‌کند؛ تغییر منبع موجب کهنگی نمودار می‌شود. شبکه تأییدشده، حلگر فشار یا اتصال به برنامه و دستورالعمل کنترل‌شده وجود ندارد.\n'
    en += '\n## Mission 35 — bounded governed dependency\nA wellbore-wide architecture-linked Program can create a new revision pinned to an exact declared topology, BHA and transitive component/product chain. Stale chains block validation and controlled export; linked Procedure eligibility checks its Program. This is not a pressure solver, physical qualification, complete schedule or full A–E verification. See the Mission 35 reports.\n'
    fa += '\n## مأموریت ۳۵ — وابستگی محدود دارای حاکمیت\nنسخه جدید برنامه مرتبط با ساختار می‌تواند به توپولوژی و زنجیره مجموعه و تجهیزات همان چاه سنجاق شود. کهنگی زنجیره اعتبارسنجی و خروجی کنترل‌شده را مسدود می‌کند و صلاحیت دستورالعمل به برنامه وابسته است. حلگر فشار، تأیید فیزیکی، برنامه زمان‌بندی کامل و آزمون کامل A–E اثبات نشده است.\n'
    en += '\n## Mission 36 — partial rebind and declared profiles\nThe revision editor can select a matching topology while refreshing architecture and capacity basis; source changes are listed. Equipment catalogue entries can retain declared cylindrical internal/external segments with source locators; these profiles are not consumed by flow calculations or authenticated. PostgreSQL concurrency, full governed Procedure, measured rheology, full-well hydraulics and field qualification remain open.\n'
    fa += '\n## مأموریت ۳۶ — اتصال مجدد و پروفیل اظهاری ناقص\nویرایشگر می‌تواند هم‌زمان ساختار، اجرای ظرفیت و توپولوژی متناظر را در نسخه جدید انتخاب کند و تغییر منابع را نشان دهد. فهرست تجهیزات بخش‌های استوانه‌ای داخلی و خارجی اظهاری با نشانی منبع را نگه می‌دارد؛ این پروفیل‌ها احراز اصالت نشده و در محاسبه جریان استفاده نمی‌شوند. هم‌زمانی PostgreSQL، زنجیره کامل دستورالعمل، رئولوژی و هیدرولیک تمام‌چاه و تأیید میدانی باقی است.\n'
    return (json_text, en + supplement['en_appendix'] + '\n## Mission 32 — partial\nA limited, explicitly declared Newtonian laminar circulation scenario is persisted with fluid, assembly, architecture and survey revisions. It is not a general BHA/catalogue, field-qualified hydraulics, or Program/Procedure scenario integration. The 17 prior engines, 18 product areas and 22 inherited domains retain their previous statuses and UNKNOWNs.\n', fa + supplement['fa_appendix'] + '\n## مأموریت ۳۲ — ناقص\nسناریوی محدود گردش آرام نیوتنی با نسخه‌های سیال، مجموعه، ساختار و پیمایش ذخیره می‌شود. این قابلیت کاتالوگ عمومی BHA، هیدرولیک تأییدشده میدانی یا اتصال سناریو به برنامه و دستورالعمل نیست. وضعیت ۱۷ موتور قبلی، ۱۸ حوزه محصول و ۲۲ حوزه موروثی و موارد نامعلوم بدون ارتقا باقی است.\n')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    for path, value in zip((JSON_PATH, EN_PATH, FA_PATH), build(), strict=True):
        if args.write:
            path.write_text(value, encoding='utf-8', newline='\n')
        elif not path.exists() or path.read_text(encoding='utf-8') != value:
            print(f'Catalogue drift: {path.relative_to(ROOT)}')
            return 1
    print('Bilingual preliminary catalogue matches runtime declarations and source hashes; this is not engineering validation.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
