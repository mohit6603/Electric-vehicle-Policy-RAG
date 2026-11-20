"""Per-jurisdiction evidence links and key-phrase checks used during ingestion.

Every jurisdiction goes through the same load -> link -> split -> check -> save pipeline
(see pipeline.py). Only the page-linking rules and the phrases that must survive chunking
differ, and they live here. Links tell retrieval which pages must be read together, for
example a table that continues onto the next page or a later amendment that replaces a clause.
"""
import json


# -----------------------------------------------------------------------------
# Small helpers used by the linking rules
# -----------------------------------------------------------------------------
def page_ids(source_id, numbers):
    """Build page IDs such as 'delhi_policy_2026-06-30:p13' for several pages."""
    return [f'{source_id}:p{number}' for number in numbers]


def neighbours(metadata, page_by_id):
    """Previous and next page of the same PDF (only if that page was loaded).
    Stored as a JSON string because the vector store only accepts plain values."""
    page, source_id = metadata['pdf_page'], metadata['source_id']
    return json.dumps([f'{source_id}:p{near}' for near in (page - 1, page + 1)
                       if f'{source_id}:p{near}' in page_by_id])


def start_links(doc, page_by_id):
    """Default linking: every page is answerable and linked to its neighbours."""
    doc.metadata['include_in_draft_chunks'] = True
    doc.metadata['related_page_ids'] = neighbours(doc.metadata, page_by_id)


def compact(text):
    """Remove all whitespace so PDF line breaks and spacing do not break text comparisons."""
    return ''.join(text.split())


# =============================================================================
# PER-JURISDICTION RULES
# Each jurisdiction has:
#   link_<name>(pages, page_by_id, manifest) -> adds evidence links to page metadata
#   <NAME>_PHRASES                  -> key facts that must survive chunking
#   check_<name>(page_by_id)        -> optional extra metadata checks
# =============================================================================

# --- Maharashtra -------------------------------------------------------------
MH_POLICY = 'maharashtra_policy_2025-05-23'
MH_JUNE = 'maharashtra_operational_guidelines_2025-06-19'
MH_JULY = 'maharashtra_operational_guidelines_2025-07-28'
MH_CORRIGENDUM = 'maharashtra_corrigendum_2025-08-29'


def link_maharashtra(pages, page_by_id, manifest):
    related = {page_id: [] for page_id in page_by_id}
    # Page pairs where a table or sentence continues onto the next page.
    page_pairs = [(MH_POLICY, 17, 18), (MH_POLICY, 18, 19), (MH_POLICY, 19, 20), (MH_POLICY, 21, 22),
                  (MH_POLICY, 22, 23), (MH_POLICY, 23, 24), (MH_POLICY, 24, 25), (MH_JUNE, 2, 3)]
    for source_id, first, second in page_pairs:
        related[f'{source_id}:p{first}'].append(f'{source_id}:p{second}')
        related[f'{source_id}:p{second}'].append(f'{source_id}:p{first}')
    # The August corrigendum (page 2) replaces section 4.2(1) on policy page 19.
    replacement = f'{MH_CORRIGENDUM}:p2'
    related[f'{MH_POLICY}:p19'].append(replacement)
    related[replacement].append(f'{MH_POLICY}:p19')
    page_by_id[f'{MH_POLICY}:p18'].metadata['conditions_page_id'] = f'{MH_POLICY}:p19'
    page_by_id[f'{MH_POLICY}:p19'].metadata.update({'amended_section': '4.2(1)', 'replacement_page_id': replacement})
    page_by_id[f'{MH_CORRIGENDUM}:p1'].metadata['replacement_page_id'] = replacement
    page_by_id[replacement].metadata['replaces_page_id'] = f'{MH_CORRIGENDUM}:p1'
    for doc in pages:
        doc.metadata['related_page_ids'] = json.dumps(related[doc.metadata['page_id']])
        # Old wording and distribution lists stay in the page audit but are not answer text.
        doc.metadata['include_in_draft_chunks'] = doc.metadata['page_role'] not in (
            'old_wording_and_amendment_scope', 'distribution_list_only')


MH_PHRASES = {
    # Table 2 (demand incentives): all 10 rows must sit in one chunk.
    f'{MH_POLICY}:p18': [(
        '1 e-2W (L1 & L2) 10% 1,00,000 10,000', '2 e-3W (L5M) 10% 15,000 30,000',
        '3 e-3W goods carrier (L5N) 15% 10,000 30,000',
        '4 e-4W cars (M1) (Non-Transport vehicle) 10% 10,000 1,50,000',
        '5 e-4W cars (M1) (Transport vehicle) 15% 25,000 2,00,000',
        '6 e-4W Light Goods Carrier (N1) 15% 10,000 1,00,000',
        '7 e-buses (M3, M4) (STU) 10% 1,500 20,00,000', '8 e-buses (M3, M4) (non-STU) 10% 1,500 20,00,000',
        '9 e-4W goods carrier (N2, N3) 15% 1,000 20,00,000',
        '10 e-Agricultural Tractors and combined harvesters (A) 15% 1,000 1,50,000')],
    f'{MH_POLICY}:p19': ['Note- Demand incentives'],
    # Table 3 (charging infrastructure) rows, units and the land-cost exclusion.
    f'{MH_POLICY}:p20': [(
        'minimum 4 charging points installed', 'DC 50 kW to 250 kW', 'Up to 15% INR 5.00 Lakhs 1,000',
        'minimum 2 charging points installed', '(250 to > 500 kW)', 'Up to 15% INR 10.00 Lakhs 500',
        'does not include land and any ancillary cost')],
    # Replacement wording from the August corrigendum.
    f'{MH_CORRIGENDUM}:p2': [('याऐवजी', 'संबंधित विभाग /', 'प्राधिकरणास')],
}


def check_maharashtra(page_by_id):
    expected_pages = {MH_POLICY: set(range(16, 26)), MH_JUNE: {1, 2, 3, 4}, MH_JULY: {1}, MH_CORRIGENDUM: {1, 2, 3}}
    for source_id, numbers in expected_pages.items():
        assert {doc.metadata['pdf_page'] for doc in page_by_id.values() if doc.metadata['source_id'] == source_id} == numbers
    replacement = page_by_id[f'{MH_CORRIGENDUM}:p2'].metadata
    assert replacement['page_role'] == 'replacement_wording_and_authority'
    assert replacement['amends_source_id'] == MH_POLICY
    assert page_by_id[f'{MH_JULY}:p1'].metadata['clarifies_source_id'] == MH_JUNE
    assert f'{MH_JUNE}:p3' in json.loads(page_by_id[f'{MH_JUNE}:p2'].metadata['related_page_ids'])


# --- Tamil Nadu --------------------------------------------------------------
TN_POLICY = 'tamil_nadu_policy_2023'
TN_TAX = 'tamil_nadu_motor_vehicle_tax_2025-12-29'


def link_tamil_nadu(pages, page_by_id, manifest):
    related = {page_id: [] for page_id in page_by_id}
    # Every policy page (6–27) is linked to the next one for cross-page context.
    for page in range(6, 27):
        first, second = f'{TN_POLICY}:p{page}', f'{TN_POLICY}:p{page + 1}'
        related[first].append(second)
        related[second].append(first)
    # The 2025 tax order updates only the motor-vehicle-tax part of page 16.
    tax_page = f'{TN_TAX}:p1'
    related[f'{TN_POLICY}:p16'].append(tax_page)
    related[tax_page].append(f'{TN_POLICY}:p16')
    for doc in pages:
        metadata, page_id = doc.metadata, doc.metadata['page_id']
        metadata['related_page_ids'] = json.dumps(related[page_id])
        metadata['include_in_draft_chunks'] = True
        if metadata['source_id'] == TN_POLICY:
            metadata['policy_period_page_id'] = f'{TN_POLICY}:p27'
        if page_id in (f'{TN_POLICY}:p16', f'{TN_POLICY}:p17'):
            # The printed end date is kept; the tax order does NOT extend purchase incentives.
            metadata['demand_incentive_end_as_printed'] = '2025-12-31'
            metadata['demand_incentive_extension_status'] = 'not_established'
        if page_id == f'{TN_POLICY}:p16':
            metadata['road_tax_update_page_id'] = tax_page
            metadata['updated_section'] = '4.2.3.1(A) motor vehicle tax only'
        if page_id == f'{TN_POLICY}:p17':
            metadata['conditions_page_id'] = page_id
            metadata['incentive_period_page_id'] = f'{TN_POLICY}:p16'
        if page_id in (f'{TN_POLICY}:p19', f'{TN_POLICY}:p20'):
            metadata['conditions_page_id'] = f'{TN_POLICY}:p19'


TN_PHRASES = {
    # Demand incentive table: all five rows in one chunk, plus its conditions.
    f'{TN_POLICY}:p17': [
        ('Private e-Cycles* - 20% of cost up to 5,000 6,000', 'Commercial e-2Wheelers 10,000/ kWh 30,000 6,000',
         'Commercial e-3Wheelers (autos/ Light Goods Carriers) 10,000/ kWh 40,000 15,000',
         'Commercial e-4Wheelers (Cabs/Goods Vehicles) 10,000/ kWh 1,50,000 3,000',
         'Commercial e-Buses 20,000/ kWh 10,00,000 300'),
        'manufactured, sold and registered in the State complying with FAME II',
        'Only e-cycles procured for initiatives under Government programmes',
        'Direct Benefit Transfer (DBT)', 'less than 0.25 kW', 'less than 25 km/h'],
    f'{TN_POLICY}:p16': ['following incentives till 31.12.2025'],
    # Public and private charging have separate caps and counts.
    f'{TN_POLICY}:p19': [
        ('5.2.1', '25% subsidy', 'Fast Charging Station Up to Rs 10,00,000 200',
         'Slow Charging Station Up to Rs 1,00,000 500'),
        ('The first 50 private', '25%', 'Fast Charging Station Up to Rs 10,00,000 50'),
        'cost of land (purchase/lease cost)', 'at least 75%'],
    f'{TN_POLICY}:p20': [('first 200', '25%', 'Rs. 2 lakh per station')],
    f'{TN_TAX}:p1': [('both Transport and Non-Transport', '1st January 2026', '31st December 2027')],
    f'{TN_POLICY}:p27': ['5 years from the date of the policy notification'],
}


def check_tamil_nadu(page_by_id):
    pages = list(page_by_id.values())
    assert {d.metadata['pdf_page'] for d in pages if d.metadata['source_id'] == TN_POLICY} == set(range(6, 28))
    assert {d.metadata['pdf_page'] for d in pages if d.metadata['source_id'] == TN_TAX} == {1}
    assert all(d.metadata['policy_year'] == 2023 and d.metadata['official_url'].startswith('https://') for d in pages)
    tax = page_by_id[f'{TN_TAX}:p1'].metadata
    assert tax['benefit_scope'] == 'motor_vehicle_tax_only' and tax['supplements_source_id'] == TN_POLICY
    assert (tax['effective_from'], tax['effective_to']) == ('2026-01-01', '2027-12-31')
    assert page_by_id[f'{TN_POLICY}:p17'].metadata['demand_incentive_extension_status'] == 'not_established'


# --- Central PM E-DRIVE ------------------------------------------------------
CENTRAL_BASE = 'central_pm_edrive_notification_2024-09-29'
CENTRAL_GUIDELINES = 'central_pm_edrive_guidelines_2024-09-30'
CENTRAL_MARCH = 'central_pm_edrive_extension_2026-03-27:p3'
CENTRAL_AUGUST = 'central_pm_edrive_extension_2026-08-10:p3'
CENTRAL_CLOSURE = 'central_pm_edrive_l5_closure_2025-12-23:p1'


def link_central(pages, page_by_id, manifest):
    sources = {s['source_id']: s for s in manifest['sources'] if s['state'] == 'Central'}
    base_conditions = json.dumps([f'{CENTRAL_BASE}:p23', f'{CENTRAL_GUIDELINES}:p2', f'{CENTRAL_GUIDELINES}:p3'])
    for doc in pages:
        metadata = doc.metadata
        metadata['scheme'] = 'PM E-DRIVE'
        metadata['coverage_scope'] = 'e2w_e3w_buyer_incentives'
        # Only pages listed as answer candidates in the manifest are chunked; the rest are audit-only.
        metadata['include_in_draft_chunks'] = metadata['pdf_page'] in sources[metadata['source_id']]['answer_candidate_pdf_pages']
        metadata['related_page_ids'] = neighbours(metadata, page_by_id)
        # Every page must be read together with the March and August 2026 updates.
        metadata['required_update_page_ids'] = json.dumps(
            [page for page in (CENTRAL_MARCH, CENTRAL_AUGUST) if page != metadata['page_id']])
        metadata['document_role'] = 'base_or_prior_version_requires_updates'
        if metadata['page_id'] == CENTRAL_AUGUST:
            metadata['document_role'] = 'latest_e2w_and_scheme_update_in_packet'
            metadata['conditions_page_ids'] = base_conditions
        if metadata['page_id'] == CENTRAL_MARCH:
            metadata['document_role'] = 'erickshaw_update_with_superseded_e2w_clause'
            metadata['superseded_sections'] = 'Para 46 and Annexure 4 row 1: see August 2026 update'
            metadata['conditions_page_ids'] = base_conditions
        if metadata['page_id'] == CENTRAL_CLOSURE:
            metadata['document_role'] = 'l5_closure_notice'
        if not metadata['include_in_draft_chunks']:
            metadata['document_role'] = 'audit_only_historical_or_outside_buyer_scope'


CENTRAL_PHRASES = {
    # Latest e-2W table (August 2026): period, quantity, rate cap and price ceiling together.
    CENTRAL_AUGUST: [
        ('01.04.2025 to 31.03.2028', '45,79,120', '₹2,500/kWh, capped at ₹5,000 per vehicle', '₹1.5 lakh', '2,767'),
        '15% of ex-factory price of e-2W/ e-3W, whichever is lower', '₹11,900 crore',
        'no further claims will be entertained',
        'last date for submission of any claim to MHI/PMA for any scheme component shall be 31st December 2027',
        'closed on 26th December 2025'],
    # e-rickshaw row from the March 2026 update.
    CENTRAL_MARCH: [('39,034', '₹12,500 per vehicle', '₹2.5 lakh', '2027-28')],
    CENTRAL_CLOSURE: ['registered after 26.12.2025 shall not be eligible for demand incentive', '2,88,809'],
    f'{CENTRAL_GUIDELINES}:p6': ['upfront reduced purchase price', 'not more than one EV of a particular category'],
    f'{CENTRAL_GUIDELINES}:p15': ['dealer can claim incentives for sale of e-2W to private individuals'],
    f'{CENTRAL_GUIDELINES}:p14': ['vehicle will be registered and insured as transport vehicle'],
    f'{CENTRAL_GUIDELINES}:p16': ['e-Voucher signed by both the customer and the dealer'],
    f'{CENTRAL_GUIDELINES}:p3': ['must be manufactured and registered within the'],
    f'{CENTRAL_BASE}:p23': ['each of their EV models will need to be approved by MHI'],
}


def check_central(page_by_id):
    pages = list(page_by_id.values())
    assert len({d.metadata['source_id'] for d in pages}) == 10
    assert sum(d.metadata['include_in_draft_chunks'] for d in pages) == 35
    assert all(d.metadata['scheme'] == 'PM E-DRIVE' and d.metadata['policy_year'] == 2024 for d in pages)
    march = page_by_id[CENTRAL_MARCH].metadata
    assert CENTRAL_AUGUST in json.loads(march['required_update_page_ids'])
    assert 'superseded_e2w' in march['document_role']


# --- Uttar Pradesh -----------------------------------------------------------
UP_BASE = 'uttar_pradesh_policy_2022'
UP_SCHEME = 'uttar_pradesh_purchase_scheme_2023-07-14'
UP_AMENDMENT = 'uttar_pradesh_purchase_amendment_2024-07-15'
UP_OPERATORS = 'uttar_pradesh_operator_guidelines_2025-08-18'
UP_FEE = 'uttar_pradesh_registration_fee_2025-11-05:p3'
UP_TAX = 'uttar_pradesh_road_tax_2025-11-05:p3'


def link_uttar_pradesh(pages, page_by_id, manifest):
    # Later purchase amendment plus the 2025 fee and tax notifications.
    updates = json.dumps(page_ids(UP_AMENDMENT, range(1, 5)) + [UP_FEE, UP_TAX])
    for doc in pages:
        start_links(doc, page_by_id)
        metadata, page, source_id = doc.metadata, doc.metadata['pdf_page'], doc.metadata['source_id']
        if source_id == UP_BASE:
            metadata['policy_period_page_id'] = f'{UP_BASE}:p29'
            if 13 <= page <= 16:
                metadata['conditions_page_ids'] = json.dumps(page_ids(UP_BASE, (14, 15, 16)))
            if 17 <= page <= 19:
                metadata['required_update_page_ids'] = updates
                metadata['conditions_page_ids'] = json.dumps(page_ids(UP_BASE, (17, 18, 19)))
        else:
            metadata['required_update_page_ids'] = updates
        if source_id in (UP_SCHEME, UP_AMENDMENT, UP_OPERATORS):
            metadata['conditions_page_ids'] = json.dumps([f'{UP_SCHEME}:p2', *page_ids(UP_OPERATORS, (6, 7, 8)),
                                                          f'{UP_BASE}:p19'])


UP_PHRASES = {
    f'{UP_AMENDMENT}:p1': ['five years', '403.97 crore', 'whichever is earlier', '15% of ex-factory cost',
                           'Rs 5,000 per vehicle', 'Rs 100 crore', '2 lakh electric vehicles'],
    f'{UP_AMENDMENT}:p2': ['cancelled (निरस्त)', 'Rs 1 lakh per vehicle', '25,000 electric vehicles',
                           'Rs 20 lakh per vehicle', '400 e-buses', '1,000 e-goods carriers'],
    f'{UP_AMENDMENT}:p3': ['at most ten', 'at most five', 'only once', 'without a battery', '50%'],
    f'{UP_SCHEME}:p2': ['Applying alone does not establish eligibility'],
    f'{UP_OPERATORS}:p7': ['at least 10 two-wheelers or four-wheelers, or 5 e-buses'],
    f'{UP_OPERATORS}:p8': ['Mandatory documents', 'Indicative eligibility-document checklist'],
    UP_FEE: ['registration fee', '100%', '13.10.2027', 'Pure', '14.10.2025', 'purchased and registered'],
    UP_TAX: ['road tax', '100%', '13.10.2027', 'Pure', '14.10.2025', 'purchased and registered'],
    f'{UP_BASE}:p15': ['maximum INR 10 lakh', 'max INR 5 lakh'],
}


# --- Delhi -------------------------------------------------------------------
DELHI_POLICY = 'delhi_policy_2026-06-30'
DELHI_GUIDE = 'delhi_operating_guidelines_2026-07-02'


def link_delhi(pages, page_by_id, manifest):
    # Pages that together describe the purchase incentive.
    purchase_pages = page_ids(DELHI_POLICY, (13, 14)) + page_ids(DELHI_GUIDE, (2, 7, 8, 9))
    for doc in pages:
        start_links(doc, page_by_id)
        metadata, page = doc.metadata, doc.metadata['pdf_page']
        metadata['policy_period_page_id'] = f'{DELHI_POLICY}:p18'
        required = []
        if metadata['source_id'] == DELHI_POLICY:
            if page in (13, 14):
                required = purchase_pages.copy()
            elif page == 15:
                required = page_ids(DELHI_GUIDE, (7, 10, 11))
            elif page in (16, 17):
                required = page_ids(DELHI_POLICY, (16, 17))
        else:
            if page in (7, 8, 9) or 34 <= page <= 44:
                required = purchase_pages.copy()
            if 34 <= page <= 35:
                required += page_ids(DELHI_GUIDE, (34, 35))
            if 36 <= page <= 38:
                required += page_ids(DELHI_GUIDE, range(36, 39))
            if 39 <= page <= 41:
                required += page_ids(DELHI_GUIDE, range(39, 42))
            if page in (10, 11):
                required = [f'{DELHI_POLICY}:p15'] + page_ids(DELHI_GUIDE, (10, 11))
            if 14 <= page <= 19 or 23 <= page <= 27:
                required = page_ids(DELHI_GUIDE, (3, 4, 14, 15, 16, 17, 18, 19))
        metadata['conditions_page_ids'] = json.dumps(list(dict.fromkeys(required)))  # drop duplicates, keep order


DELHI_PHRASES = {
    f'{DELHI_POLICY}:p12': ['01.07.2026', '30th June, 2026'],
    f'{DELHI_POLICY}:p13': ['2.25 lakh', '10,000', '30,000', '6,600', '20,000', '3,300', '50,000', '40,000',
                            'generation of the Registration Certificate', 'three years'],
    f'{DELHI_POLICY}:p14': ['4kWh', '1.75', '1,00,000', '37,500', '25,000', 'BS-IV and below',
                            'six (6) months', '30 lakh', '31 March 2030'],
    f'{DELHI_POLICY}:p15': ['1,000', 'three (3) months', '10 years'],
    f'{DELHI_POLICY}:p18': ['31 March 2030', 'unless extended or modified'],
    f'{DELHI_GUIDE}:p2': ['Policy, 2026 shall prevail'],
    f'{DELHI_GUIDE}:p7': ['generation of the Registration Certificate', 'registered office'],
    f'{DELHI_GUIDE}:p8': ['sixty (60)', 'subject to verification'],
    f'{DELHI_GUIDE}:p9': ['six (6) months', 'only to the owner'],
    f'{DELHI_GUIDE}:p11': ['whichever is earlier', 'one thousand (1,000)'],
    f'{DELHI_GUIDE}:p42': ['days of registration'],
}


# --- Gujarat -----------------------------------------------------------------
GJ_POLICY = 'gujarat_policy_2021-06-23'
GJ_TAX = 'gujarat_motor_vehicle_tax_2025-04-17'
GJ_EXTENSION = 'gujarat_motor_vehicle_tax_extension_2026-03-30'


def link_gujarat(pages, page_by_id, manifest):
    for doc in pages:
        start_links(doc, page_by_id)
        metadata = doc.metadata
        if metadata['source_id'] == GJ_POLICY:
            metadata['policy_period_page_id'] = f'{GJ_POLICY}:p3'
            metadata['conditions_page_ids'] = json.dumps(page_ids(GJ_POLICY, (4, 5, 6)))
        else:
            # The 2026 extension moves the tax deadline; it does not renew purchase incentives.
            metadata['conditions_page_ids'] = json.dumps(page_ids(GJ_TAX, (1, 2, 3)))
            metadata['required_update_page_ids'] = json.dumps(page_ids(GJ_EXTENSION, (4, 5)))


GUJARAT_PHRASES = {
    f'{GJ_POLICY}:p3': ['four years commencing from 1st July 2021'],
    f'{GJ_POLICY}:p4': ['1,10,000', '70,000', '20,000', '200,000'],
    f'{GJ_POLICY}:p5': ['2 wheeler 2 Rs. 10,000/‐ per kWh Rs. 1.5 lakhs', '3 wheeler 5 Rs. 10,000/‐ per kWh Rs. 5 lakhs',
                        '4‐Wheeler 15 Rs. 10,000/‐ per kWh Rs.15 lakhs', 'taken subsidy', 'FAME II',
                        'over and above', 'one time subsidy', 'column (2)'],
    f'{GJ_POLICY}:p6': ['25 %', 'Rs. 10 lakhs per station', 'first 250', 'not availed subsidies',
                        'except from agriculture connection', '31.03.2018'],
    f'{GJ_TAX}:p1': ['PT/2017/6/MVD/2017/699/KH', 'powered exclusively', 'battery installed in the vehicle',
                     '31st Match, 2026'],  # 'Match' is the typo printed in the source
    f'{GJ_TAX}:p2': ['2.5 per cent.', '1.5 per cent.', '1 per cent.', '7500 KG.'],
    f'{GJ_TAX}:p3': ['3.5 per cent.', '2.5 per cent.', 'students or staff', 'carriage of goods'],
    f'{GJ_EXTENSION}:p4': ['30th March, 2026', 'PT/2017/6/MVD/2017/699/KH'],
    f'{GJ_EXTENSION}:p5': ['"31st March, 2026"', '"31st March, 2027" shall be substituted.'],
}


# --- Telangana ---------------------------------------------------------------
TG_POLICY = 'telangana_policy_2020'
TG_TAX = 'telangana_tax_fee_2024-11-16'


def link_telangana(pages, page_by_id, manifest):
    for doc in pages:
        start_links(doc, page_by_id)
        doc.metadata['policy_period_page_id'] = f'{TG_POLICY}:p9'
        # The 2024 tax/fee notification replaces the old quota passages.
        doc.metadata['required_update_page_ids'] = json.dumps([f'{TG_TAX}:p1'])


TELANGANA_PHRASES = {
    f'{TG_POLICY}:p9': ['10 years', 'date of notification'],
    f'{TG_POLICY}:p10': ['15%', 'Rs. 15,000 per vehicle', 'first 5,000 retrofit'],
    f'{TG_POLICY}:p11': ['50 km', 'encouraged', '1000+ families'],
    f'{TG_POLICY}:p13': ['Electronics Policy 2016', 'Rs.200 crores', 'or providing', 'more than 1000 persons',
                         '20%', '30 Cr.', '5 Cr. per year', '25 Cr.', '7 years'],
    f'{TG_TAX}:p1': ['100% exemption from Road', 'Tax and Registration fees', 'Private Cars',
                     'purchased and registered in Telangana State', '31.12.2026',
                     'irrespective of the number of vehicles registered', 'Corporation only',
                     'own employees exclusively', 'not used for commercial'],
}


def check_telangana(page_by_id):
    tax = page_by_id[f'{TG_TAX}:p1'].metadata
    assert tax['text_status'] == 'ai_proposal' and 'text_derivation' in tax  # OCR origin is recorded


# --- Karnataka ---------------------------------------------------------------
KA_POLICY = 'karnataka_policy_2025-02-11'
KA_TAX = 'karnataka_tax_amendment_2026-04-10'
KA_FEE = 'karnataka_registration_fee_2021-08-02'


def link_karnataka(pages, page_by_id, manifest):
    for doc in pages:
        start_links(doc, page_by_id)
        metadata, page, source_id = doc.metadata, doc.metadata['pdf_page'], doc.metadata['source_id']
        metadata['policy_period_page_id'] = f'{KA_POLICY}:p26'
        if source_id == KA_POLICY:
            conditions = [2, 27, 28, 29]          # order date, transition and general conditions
            if page in (13, 14, 15):
                conditions += [13, 14, 15]        # MSME incentive table
            if page in (16, 17):
                conditions += [16, 17]            # manufacturing land incentives
            if page >= 30:
                conditions += list(range(30, 37))  # district/taluk zone list
            metadata['conditions_page_ids'] = json.dumps(page_ids(KA_POLICY, conditions))
            if page == 12:
                metadata['required_update_page_ids'] = json.dumps(page_ids(KA_TAX, (2, 6, 7, 9, 10)))
        elif source_id == KA_TAX:
            metadata['conditions_page_ids'] = json.dumps(page_ids(KA_TAX, (2, 6, 7, 9, 10, 12, 13)))


KARNATAKA_PHRASES = {
    f'{KA_POLICY}:p2': ['11.02.2025'],
    f'{KA_POLICY}:p26': ['five years', 'till a new policy', 'sanctioned'],
    f'{KA_POLICY}:p13': ['30% of VFA, maximum INR 30 Lakh', '35% of VFA, maximum INR 35 Lakh', '2 installments'],
    f'{KA_POLICY}:p15': ['100% for 7 years', '100% for 8 years', 'maximum INR 50 Lakh', 'maximum INR 60 Lakh'],
    f'{KA_POLICY}:p16': ['25% of VFA', '20% of VFA', '50 acres', '5 equal annual'],
    f'{KA_POLICY}:p22': ['25%', '10,00,000', '500', 'No incentives for slow', '3,00,000', '5,00,000', '200'],
    f'{KA_POLICY}:p23': ['25%', '1Cr', '25'],
    f'{KA_POLICY}:p28': ['minimum 70%', '100% employment', 'Group D'],
    f'{KA_POLICY}:p29': ['enabling orders', 'stands withdrawn', 'only differential amount'],
    f'{KA_POLICY}:p30': ['Bengaluru (U) | Zone 3', 'Bengaluru (R) | Zone 3'],
    f'{KA_POLICY}:p35': ['Ballari (continued) | Zone 2 | Taluks: Kurugodu'],
    f'{KA_TAX}:p2': ['10th', 'April, 2026', 'by notification in the official Gazette'],
    f'{KA_TAX}:p6': ['PART A5(a)', '5 %', '8 %', '10 %', '93%', '87%', '81%'],
    f'{KA_TAX}:p9': ['PART A8(a)', 'out- side the State', 'sub-section (9)', '5%', '8%', '10%'],
    f'{KA_TAX}:p12': ['PART C4(a)', 'Within a year', '93%', 'After 15 years', 'Nil'],
    f'{KA_FEE}:p3': ['Serial number 4', 'issue or renewal of registration certificate and assignment of new registration mark'],
}


def check_karnataka(page_by_id):
    ocr_pages = [d.metadata for d in page_by_id.values() if d.metadata['text_status'] == 'ai_proposal']
    assert len(ocr_pages) == 9  # nine labelled table readings
    assert all('pending team review' in m['text_derivation'] for m in ocr_pages if not m['team_verified'])


# --- Madhya Pradesh ----------------------------------------------------------
MP_POLICY = 'madhya_pradesh_policy_2025'
MP_GUIDE = 'madhya_pradesh_guidelines_2025-09-15'


def link_madhya_pradesh(pages, page_by_id, manifest):
    for doc in pages:
        start_links(doc, page_by_id)
        doc.metadata['policy_period_page_id'] = f'{MP_POLICY}:p13'


MP_PHRASES = {
    f'{MP_POLICY}:p13': ['five years', 'date of notification'],
    f'{MP_GUIDE}:p1': ['27 March 2025', '15 September 2025'],
    f'{MP_GUIDE}:p16': ['30%', 'first 500', '1,50,000', 'first 300', '3,00,000', 'first 200', '10,00,000',
                        '5,00,000', '150 kW'],
    f'{MP_GUIDE}:p17': ['97%', 'monthly', 'first-come'],
    f'{MP_GUIDE}:p19': ['15A', 'individual', 'common load'],
    f'{MP_GUIDE}:p20': ['7 working days', 'written reasons', 'safety'],
    f'{MP_GUIDE}:p65': ['auxiliary equipment', 'transformers'],
    f'{MP_GUIDE}:p67': ['Month 1', 'Month 2', 'Month 3+', 'remaining 50%'],
}


def check_madhya_pradesh(page_by_id):
    pages = [d.metadata for d in page_by_id.values()]
    assert all('text_derivation' in m for m in pages if m['source_id'] == MP_GUIDE)
    assert sum(m['text_status'] == 'ai_proposal' for m in pages) == 16


# =============================================================================
# CONFIGURATION TABLE — one row per jurisdiction
#   folder     : name under data/processed/ and data/ocr/
#   pages      : expected number of loaded pages
#   separators : custom split points (None = splitter default)
# =============================================================================
STATES = [
    {'state': 'Maharashtra', 'folder': 'maharashtra', 'pages': 18,
     'link': link_maharashtra, 'phrases': MH_PHRASES, 'check': check_maharashtra},
    {'state': 'Tamil Nadu', 'folder': 'tamil_nadu', 'pages': 23,
     'separators': ['\n5.2.1', '\n5.2.2', '\n\n', '\n', ' ', ''],  # keep public/private charging tables apart
     'link': link_tamil_nadu, 'phrases': TN_PHRASES, 'check': check_tamil_nadu},
    {'state': 'Central', 'folder': 'central', 'pages': 53,
     'separators': ['\n\nSl. No. |', '\n4.', '\n3.', '\n\n', '\n', ' ', ''],  # keep table rows whole
     'link': link_central, 'phrases': CENTRAL_PHRASES, 'check': check_central},
    {'state': 'Uttar Pradesh', 'folder': 'uttar_pradesh', 'pages': 39,
     'link': link_uttar_pradesh, 'phrases': UP_PHRASES},
    {'state': 'Delhi', 'folder': 'delhi', 'pages': 51,
     'link': link_delhi, 'phrases': DELHI_PHRASES},
    {'state': 'Gujarat', 'folder': 'gujarat', 'pages': 10,
     'link': link_gujarat, 'phrases': GUJARAT_PHRASES},
    {'state': 'Telangana', 'folder': 'telangana', 'pages': 13,
     'link': link_telangana, 'phrases': TELANGANA_PHRASES, 'check': check_telangana},
    {'state': 'Karnataka', 'folder': 'karnataka', 'pages': 41,
     'link': link_karnataka, 'phrases': KARNATAKA_PHRASES, 'check': check_karnataka},
    {'state': 'Madhya Pradesh', 'folder': 'madhya_pradesh', 'pages': 60,
     'link': link_madhya_pradesh, 'phrases': MP_PHRASES, 'check': check_madhya_pradesh},
]
