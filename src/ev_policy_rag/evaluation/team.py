"""Formal team evaluation: freeze 24 independently written cases, then record two resumable batches.

Unlike the development set, these cases must be written and verified by team members from the
official PDFs, after the source review is recorded. Observations are saved for human grading.
"""
from __future__ import annotations

import json
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from ..config import JURISDICTION_FOLDERS, Settings
from ..hashing import file_hash

CASE_FILE = Path('evaluation/team_cases.json')
FROZEN_FILE = Path('evaluation/frozen_cases.json')
STATES = [state for state in JURISDICTION_FOLDERS if state != 'Central']
STOP_STATUSES = ('rate_limited', 'authentication_error', 'configuration_error', 'model_unavailable')


def validate_cases(data: dict, pages: dict[str, str], sources: list[dict]) -> list[dict]:
    review = data['source_review']
    if review['completed'] is not True or not review['reviewer'] or not review['reviewed_on']:
        raise ValueError('Complete and record the team source review before formal evaluation.')
    if not all(s['accepted_for_ingestion'] and s['team_verified'] for s in sources):
        raise ValueError('The source manifest still has unaccepted sources; finish review and rerun ingestion first.')
    cases = data['cases']
    if len(cases) != 24 or len({c['id'] for c in cases}) != 24:
        raise ValueError('Use 24 unique case IDs.')
    if Counter(c['group'] for c in cases) != Counter({**dict.fromkeys(STATES, 2), 'Central': 4, 'negative': 4}):
        raise ValueError('Use two cases per state, four Central cases and four negative cases.')
    for case in cases:
        for name in ('question', 'selection', 'expected_answer', 'expected_status', 'authored_by', 'verified_by',
                     'verified_on'):
            if not isinstance(case[name], str) or not case[name].strip():
                raise ValueError(f'{case["id"]}: fill {name} independently from official evidence.')
        if datetime.strptime(case['verified_on'], '%Y-%m-%d').date() > datetime.now().date():
            raise ValueError('Verification date cannot be in the future.')
        if not isinstance(case['expected_page_ids'], list) or any(p not in pages for p in case['expected_page_ids']):
            raise ValueError(f'{case["id"]}: unknown physical page reference.')
        if case['group'] != 'negative':
            if case['expected_status'] != 'document_answer' or not case['expected_page_ids']:
                raise ValueError(f'{case["id"]}: a supported case needs a document answer and source pages.')
            if case['selection'] != case['group'] or any(pages[p] != case['group'] for p in case['expected_page_ids']):
                raise ValueError(f'{case["id"]}: selection and source jurisdiction must match.')
        elif case['expected_status'] not in ('not_established', 'clarification_required', 'unsupported_jurisdiction'):
            raise ValueError('Negative cases need an abstention or clarification expectation.')
    return cases


def snapshot(settings: Settings) -> dict[str, str]:
    """Hashes of everything that affects answers; a frozen set is only valid for this exact snapshot."""
    root = settings.root
    paths = [root / 'data/source_manifest.json', root / 'data/retrieval_rules.json', root / 'uv.lock']
    paths += sorted((root / 'src/ev_policy_rag').rglob('*.py'))
    paths += sorted(settings.processed_dir.glob('*/*.jsonl')) + sorted((root / 'data/ocr').glob('*/review.json'))
    return {str(path.relative_to(root)): file_hash(path) for path in paths}


def run(freeze: bool, batch: int | None, settings: Settings | None = None) -> int:
    from ..assistant import PolicyAssistant
    settings = settings or Settings()
    case_file, frozen_file = settings.path(CASE_FILE), settings.path(FROZEN_FILE)
    data = json.loads(case_file.read_text())
    pages = {json.loads(line)['metadata']['page_id']: json.loads(line)['metadata']['state']
             for path in settings.processed_dir.glob('*/pages.jsonl') for line in path.read_text().splitlines()}
    sources = json.loads(settings.manifest_path.read_text())['sources']
    cases = validate_cases(data, pages, sources)
    if freeze:
        frozen = {'frozen_at_utc': datetime.now(UTC).isoformat(), 'team_cases_sha256': file_hash(case_file),
                  'artifacts': snapshot(settings), 'cases': cases}
        with frozen_file.open('x') as handle:
            json.dump(frozen, handle, ensure_ascii=False, indent=2)
        print('Froze 24 independently prepared cases. No model calls made.')
        return 0
    frozen = json.loads(frozen_file.read_text())
    if frozen['team_cases_sha256'] != file_hash(case_file) or frozen['artifacts'] != snapshot(settings):
        raise ValueError('Cases or implementation changed after freezing; keep the old results and freeze a new version.')
    output = settings.path(f'evaluation/batch_{batch}.json')
    report = json.loads(output.read_text()) if output.exists() else {
        'frozen_sha256': file_hash(frozen_file), 'batch': batch,
        'scope': 'Actual responses; retrieval, answer and citation grades require team review.', 'observations': []}
    if report['frozen_sha256'] != file_hash(frozen_file):
        raise ValueError('Existing observations belong to a different frozen set.')
    assistant = PolicyAssistant(settings)
    ready = assistant.start()
    if ready['status'] != 'ready':
        raise RuntimeError(ready['answer'])
    done = {o['case_id'] for o in report['observations']}
    for case in cases[(batch - 1) * 12:batch * 12]:
        if case['id'] in done:
            continue
        if report['observations']:
            time.sleep(60)
        result = assistant.ask(case['selection'], case['question'])
        report['observations'].append({
            'case_id': case['id'], 'observed_at_utc': datetime.now(UTC).isoformat(), 'result': result,
            'status_matches': result['status'] == case['expected_status'],
            'team_grades': {'retrieval_correct': None, 'answer_correct': None, 'citation_correct': None,
                            'reviewer': None, 'notes': ''}})
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + '\n')
        print(case['id'], result['status'], flush=True)
        if result['status'] in STOP_STATUSES:
            print('Stopped after a service failure. Keep this observation before retrying separately.')
            break
    return 0
