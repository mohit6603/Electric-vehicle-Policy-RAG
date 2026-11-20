import json
from datetime import UTC, datetime, timedelta

import pytest

from ev_policy_rag.config import JURISDICTION_FOLDERS
from ev_policy_rag.ingest import run_ingestion
from ev_policy_rag.ingest.loader import validate_review_status


def test_ingestion_reproduces_committed_pages_and_chunks(settings, tmp_path):
    summary = run_ingestion(settings, output_dir=tmp_path, verbose=False)
    assert sum(item['chunks'] for item in summary.values()) == 804
    for folder in JURISDICTION_FOLDERS.values():
        for name in ('pages.jsonl', 'chunks.jsonl'):
            assert (tmp_path / folder / name).read_bytes() == (settings.processed_dir / folder / name).read_bytes(), \
                f'{folder}/{name} differs from the committed file'
        report = json.loads((tmp_path / folder / 'ingestion_report.json').read_text())
        assert report['technical_status'] == 'passed'
        assert report['current_benefit_availability'] == 'not_verified'


def test_every_chunk_is_an_exact_slice_of_its_page(corpus):
    for chunk in corpus.chunks:
        page = corpus.pages[chunk.metadata['page_id']]
        start = chunk.metadata['start_index']
        assert page.page_content[start:start + len(chunk.page_content)] == chunk.page_content


@pytest.mark.parametrize('record, message', [
    ({'team_verified': 'yes', 'accepted_for_ingestion': False}, 'booleans'),
    ({'team_verified': False, 'accepted_for_ingestion': True}, 'needs team verification'),
    ({'team_verified': True, 'reviewer': ' ', 'reviewed_on': '2026-01-01'}, 'Missing team reviewer'),
    ({'team_verified': True, 'reviewer': 'A', 'reviewed_on': 'yesterday'}, 'invalid team review date'),
])
def test_review_status_rejects_inconsistent_flags(record, message):
    with pytest.raises(ValueError, match=message):
        validate_review_status(record, 'label')


def test_review_date_cannot_be_in_the_future():
    tomorrow = (datetime.now(UTC).date() + timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match='future'):
        validate_review_status({'team_verified': True, 'reviewer': 'A', 'reviewed_on': tomorrow}, 'label')
