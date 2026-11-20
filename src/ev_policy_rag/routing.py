"""Decide whether a question can be answered: one supported jurisdiction, in scope, specific enough."""
from __future__ import annotations

import re
import unicodedata

VAGUE_QUESTIONS = ('help', 'benefits', 'subsidy', 'incentives', 'tell me more', 'what about it', 'how much',
                   'am i eligible')
CENTRAL_OUT_OF_SCOPE = re.compile(
    r'\b(fame|emps|bus|buses|truck|trucks|ambulance|ambulances|car|cars|4w|four wheelers?|'
    r'charging stations?|charging infrastructure|public charging|charging subsid(?:y|ies))\b')
CURRENT_ENTITLEMENT = (
    re.compile(r'\b(today|right now|current|currently|remaining funds|remaining budget|still available|still open)\b'),
    re.compile(r'\b(can|will|am) i\b.*\b(claim|get|receive|eligible|qualify)\b'),
)


def normalise_jurisdiction_text(text: str) -> str:
    """Lower-case and simplify punctuation so "Tamil-Nadu" matches "tamil nadu"."""
    text = unicodedata.normalize('NFKC', text).casefold()
    return re.sub(r'\s+', ' ', re.sub(r'[-–—_/&()]', ' ', text)).strip()


def canonical_jurisdiction(rules: dict, selection) -> str | None:
    """Map a selection (name or alias such as "UP") to a jurisdiction name."""
    if not isinstance(selection, str):
        return None
    text = normalise_jurisdiction_text(selection)
    if text in ('fame', 'emps'):
        return None
    for jurisdiction, aliases in rules['jurisdiction_aliases'].items():
        if text == jurisdiction.casefold() or text in aliases:
            return jurisdiction
    return rules['uppercase_aliases'].get(selection.strip().upper())


def _alias_pattern(alias: str) -> str:
    return r'(?<!\w)' + re.escape(alias) + r'(?!\w)'


def mentioned_jurisdictions(rules: dict, question: str) -> set[str]:
    """Every jurisdiction named in the question text."""
    text = normalise_jurisdiction_text(question)
    mentioned = set()
    for jurisdiction, aliases in rules['jurisdiction_aliases'].items():
        if any(re.search(_alias_pattern(alias), text) for alias in aliases):
            mentioned.add(jurisdiction)
    # Uppercase only: ordinary words such as "up" must not select Uttar Pradesh.
    for alias, jurisdiction in rules['uppercase_aliases'].items():
        if re.search(_alias_pattern(alias), question):
            mentioned.add(jurisdiction)
    return mentioned


JOINER = re.compile(r'\s*(?:,\s*(?:and\s+|or\s+)?|\band\b|\bor\b|&|/|\bvs\.?|\bversus\b)\s*', re.I)


def focus_question(rules: dict, question: str, target: str) -> str:
    """Rewrite a comparison question for one jurisdiction.

    Each run of named jurisdictions ("Delhi and Maharashtra", "DL, MH or TN") is replaced by the target,
    so "What are the e-2W incentives in Delhi and Karnataka?" becomes "... in Karnataka?" for Karnataka.
    """
    spans = []
    for jurisdiction, aliases in rules['jurisdiction_aliases'].items():
        for name in {jurisdiction.casefold(), *aliases}:
            pattern = _alias_pattern(name).replace(r'\ ', r'[\s\-–—_]+')
            spans += [match.span() for match in re.finditer(pattern, question, re.I)]
    for alias in rules['uppercase_aliases']:
        spans += [match.span() for match in re.finditer(_alias_pattern(alias), question)]
    if not spans:
        return question
    # Keep the longest match at each position, then merge runs joined by "and", "or", commas or "vs".
    spans.sort(key=lambda span: (span[0], -span[1]))
    groups = []
    for start, end in spans:
        if groups and start < groups[-1][1]:
            continue
        if groups and JOINER.fullmatch(question[groups[-1][1]:start]):
            groups[-1][1] = end
        else:
            groups.append([start, end])
    text = question
    for start, end in reversed(groups):
        text = text[:start] + target + text[end:]
    return text


def route_question(rules: dict, choices: list[str], selection, question) -> dict:
    """Return a routing result; status 'ready' means retrieval may start."""
    result = {'status': 'clarification_required', 'jurisdiction': None, 'message': '',
              'context_docs': [], 'seed_chunk_ids': [], 'omitted_spans': [],
              'verification_cutoff': rules['verification_cutoff'], 'current_entitlement_answers_allowed': False}
    jurisdiction = canonical_jurisdiction(rules, selection)
    if not isinstance(question, str) or not question.strip():
        result['message'] = 'Enter an EV policy question.'
        return result
    if jurisdiction not in choices:
        result['status'] = 'unsupported_jurisdiction'
        result['message'] = 'Choose ' + ', '.join(choices) + '; other jurisdictions are not indexed yet.'
        return result
    result['jurisdiction'] = jurisdiction
    mentioned = mentioned_jurisdictions(rules, question)
    if len(mentioned) > 1:
        result['message'] = ('Ask about one state or Central at a time, or use Compare mode for '
                             'a side-by-side answer.')
        return result
    if mentioned and mentioned != {jurisdiction}:
        result['message'] = 'Align the selected jurisdiction and the jurisdiction named in your question.'
        return result
    text = normalise_jurisdiction_text(question)
    # The Central documents cover PM E-DRIVE two- and three-wheeler buyer incentives only.
    if jurisdiction == 'Central' and CENTRAL_OUT_OF_SCOPE.search(text):
        result['status'] = 'unsupported_scope'
        result['message'] = ('The Central documents cover PM E-DRIVE two- and three-wheeler buyer incentives and '
                             'eligibility. Ask about that scope.')
        return result
    result['status'] = 'ready'
    result['message'] = 'Candidate evidence only; source acceptance and current entitlement remain unverified.'
    return result


def screen_question(question: str) -> tuple[str, str, str] | None:
    """General checks before any retrieval. Returns (status, message, reason) to stop, or None to continue."""
    text = normalise_jurisdiction_text(question).strip(' ?.!')
    if text in VAGUE_QUESTIONS:
        return ('clarification_required',
                'Specify the vehicle category and the benefit or policy provision you want explained.', '')
    if any(pattern.search(text) for pattern in CURRENT_ENTITLEMENT):
        return ('not_established',
                'This assistant cannot verify current availability, remaining funds or your personal eligibility. '
                'Ask what the dated policy documents state; source review is still pending.',
                'current_entitlement_unverified')
    return None
