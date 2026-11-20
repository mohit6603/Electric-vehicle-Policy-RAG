# The data

All answers come from 34 official documents published by state transport, industry and finance departments
and by the Ministry of Heavy Industries. Each one is stored in `data/policies/` exactly as downloaded, with its
SHA-256 fingerprint, page count and official URL recorded in
[`data/source_manifest.json`](../data/source_manifest.json).

## Documents

"Pages used" counts the pages that contain EV policy text; covers, indexes and unrelated sections are skipped.
"AI-OCR" marks documents where some pages are scanned images or Hindi/Marathi text, read with AI-assisted OCR.

| Jurisdiction | Document | Dated | Pages used | Text |
|---|---|---|---|---|
| Maharashtra | [Maharashtra Electric Vehicle Policy 2025](https://transport.maharashtra.gov.in/Site/Upload/GR/EV%20Policy%202025%20dated%2023-05-2025.pdf) | 2025-05-23 | 10 of 25 |  |
| Maharashtra | [Operational Guidelines Circular 41/2025](https://transport.maharashtra.gov.in/Site/Upload/GR/Operational%20Guidelines%20Circular%20dated%2019062025.pdf) | 2025-06-19 | 4 of 4 | AI-OCR |
| Maharashtra | [Operational Guidelines Circular 53/2025](https://transport.maharashtra.gov.in/Site/Upload/GR/Operational%20Guidelines%20Circular%20dated%2028072025.pdf) | 2025-07-28 | 1 of 1 | AI-OCR |
| Maharashtra | [Maharashtra Electric Vehicle Policy 2025 Corrigendum](https://cdnbbsr.s3waas.gov.in/s3d446e76a7b26f214b3f29f4441e6eb87/uploads/2025/09/202509221584431889.pdf) | 2025-08-29 | 3 of 3 | AI-OCR |
| Tamil Nadu | [Tamil Nadu Electric Vehicles Policy 2023](https://sipcotweb.tn.gov.in/uploads/policy/12/TN_Electric_Vehicles_Policy_2023.pdf) | 2023 | 22 of 28 |  |
| Tamil Nadu | [G.O. Ms. No. 674: Battery-operated motor vehicle tax exemption](https://www.stationeryprinting.tn.gov.in/extraordinary/2025/861_Ex_II_2_2025.pdf) | 2025-12-29 | 1 of 1 |  |
| Central | [PM E-DRIVE 2024 Notification](https://pmedrive.heavyindustries.gov.in/docs/policy_document/257594.pdf) | 2024-09-29 | 14 of 30 |  |
| Central | [PM E-DRIVE 2024 - Operational Guidelines -(e-2W & e-3W)](https://pmedrive.heavyindustries.gov.in/docs/policy_document/Operatioal%20Guidelines%20dt.%2030.09.2024%20for%20P%20E-DRIVE.pdf) | 2024-09-30 | 24 of 53 |  |
| Central | [Amendment in PM E-DRIVE Scheme](https://pmedrive.heavyindustries.gov.in/docs/policy_document/Gazette_Notificatio_on_e-3W_L5.pdf) | 2024-11-25 | 2 of 3 |  |
| Central | [PM E-DRIVE 2025 Notification (AMENDMENT)](https://pmedrive.heavyindustries.gov.in/docs/policy_document/261454.pdf) | 2025-03-03 | 4 of 8 |  |
| Central | [Extension of Scheme till 31.03.2028](https://pmedrive.heavyindustries.gov.in/docs/policy_document/Extension%20of%20Scheme%20till%2031%2003%202028%20dated%2007%2008%202025.pdf) | 2025-08-07 | 1 of 2 |  |
| Central | [Amendment /revision in e-3Ws (L5) outlay and e-3W (e-rickshaw & e-cart)](https://pmedrive.heavyindustries.gov.in/docs/policy_document/Amendment_in_Outlay_of_e-3W_L5_%26_E-rickshaw_%26_e-cart.pdf) | 2025-08-13 | 2 of 4 |  |
| Central | [MHI Announces Opening of 45 days Window under EMPS 2024 and PM E-DRIVE Portal](https://pmedrive.heavyindustries.gov.in/docs/policy_document/MHIs%20letter%20dated%2029.10.2025%20%2828077%29.pdf) | 2025-10-29 | 2 of 2 | AI-OCR |
| Central | [Letter to DG SIAM on terminal date for e3Ws (L5)](https://pmedrive.heavyindustries.gov.in/docs/policy_document/Letter%20to%20DG%20SIAM%2023.12.2025.pdf) | 2025-12-23 | 2 of 2 | AI-OCR |
| Central | [Extension of scheme for e-2Ws and e-3Ws (e-rickshaws & e-carts)](https://pmedrive.heavyindustries.gov.in/docs/policy_document/2026-03-27%20e-rickshaw%20%26%20e-2w%20extension%20notification.pdf) | 2026-03-27 | 1 of 3 |  |
| Central | [Enhancement of Scheme outlay and extension of timeline for e-2Ws](https://pmedrive.heavyindustries.gov.in/docs/policy_document/Gazette%20Notification%2010%2008%202026%20on%20enhancement%20of%20Outlay%2011900%20cr.pdf) | 2026-08-10 | 1 of 3 | AI-OCR |
| Uttar Pradesh | [Uttar Pradesh Electric Vehicle Manufacturing and Mobility Policy 2022](https://upevsubsidy.in/pdf/1_A_UP_EV_Policy_2022_English_Version.pdf) | 2022-10-14 | 27 of 30 |  |
| Uttar Pradesh | [Purchase subsidy implementation order](https://upevsubsidy.in/pdf/GO-14-July-2023.pdf) | 2023-07-14 | 2 of 2 | AI-OCR |
| Uttar Pradesh | [Amendment to purchase subsidy: notification 29/2024/342](https://invest.up.gov.in/wp-content/uploads/2024/07/342_160724.pdf) | 2024-07-15 | 4 of 4 | AI-OCR |
| Uttar Pradesh | [Directions for aggregators, fleet and other operators](https://upevsubsidy.in/pdf/EV_Non_Individual_Guidline.pdf) | 2025-08-18 | 4 of 8 | AI-OCR |
| Uttar Pradesh | [Pure EV registration-fee exemption: notification 21/2025/1270](https://upidadv.up.gov.in/upload/PublicationRequest/175128/TransportLKO071125Notification638981268565493689.pdf) | 2025-11-05 | 1 of 3 |  |
| Uttar Pradesh | [Pure EV road-tax exemption: notification 22/2025/1271](https://upidadv.up.gov.in/upload/PublicationRequest/175129/TransportLKO1071125Notification638981269934059065.pdf) | 2025-11-05 | 1 of 3 |  |
| Delhi | [Delhi Electric Vehicle Policy 2026](https://transport.delhi.gov.in/sites/default/files/Transport/circulars-orders/delhi_ev_policy_2026-30_0.pdf) | 2026-06-30 | 7 of 18 |  |
| Delhi | [Centralized Operating Guidelines for Delhi EV Policy 2026](https://transport.delhi.gov.in/sites/default/files/Transport/circulars-orders/operating_guidelines.pdf) | 2026-07-02 | 44 of 44 |  |
| Gujarat | [Gujarat State Electric Vehicle Policy 2021](https://www.powermin.gov.in/static/uploads/2025/07/3c383a891d96404e4b137b9e1ceb9ff9.pdf) | 2021-06-23 | 5 of 7 |  |
| Gujarat | [Gujarat motor vehicle tax notification GH/PT/2025/13](https://egazette.gujarat.gov.in/ViewPdf2.aspx?docid=202504210834101619.pdf&cdbid=04b1daad51e67cccdfe90fc07bb46679&contentType=application/pdf) | 2025-04-17 | 3 of 3 |  |
| Gujarat | [Gujarat motor vehicle tax extension GH/PT/2026/06](https://egazette.gujarat.gov.in/ViewPdf2.aspx?docid=20260404080501091.pdf&cdbid=eea3958b560b3b4ebb6101a297608df8&contentType=application/pdf) | 2026-03-30 | 2 of 6 |  |
| Telangana | [Telangana Electric Vehicle & Energy Storage Policy 2020–2030](https://tgredco.telangana.gov.in/Updates_2020/Telangana_EVES_policy_2020_30.pdf) | 2020 | 12 of 18 |  |
| Telangana | [Telangana G.O.Ms.No.41 — EV road tax and registration fee exemption](https://tggazette.cgg.gov.in/viewDocument/1734330174633) | 2024-11-16 | 1 of 1 | AI-OCR |
| Karnataka | [Karnataka Clean Mobility Policy 2025–2030](https://investkarnataka.co.in/wp-content/uploads/2025/12/Clean-mobility-policy.pdf) | 2025-02-11 | 33 of 36 | AI-OCR |
| Karnataka | [Karnataka Motor Vehicles Taxation (Amendment) Act, 2026 — Act 29](https://dpal.karnataka.gov.in/uploads/media_to_upload1776323794.pdf) | 2026-04-10 | 7 of 13 |  |
| Karnataka | [G.S.R.525(E) — battery-operated vehicle registration fee exemption (Karnataka Transport copy)](https://transport.karnataka.gov.in/storage/pdf-files/Notifications/fee%20exemption.pdf) | 2021-08-02 | 1 of 3 |  |
| Madhya Pradesh | [Madhya Pradesh Electric Vehicle Policy 2025 (final booklet)](https://invest.mp.gov.in/wp-content/uploads/2025/02/MP-EV-Policy-2025_FINAL-1.pdf) | 2025-01-01 | 29 of 37 |  |
| Madhya Pradesh | [Madhya Pradesh Electric Vehicle Policy Operational Guidelines 2025](https://www.mpurban.gov.in/Uploaded%20Document/guidelines/Notified_EV_Guideline_MP2025.pdf) | 2025-09-15 | 31 of 78 | AI-OCR |

## Review status

- **Verification target:** 2026-09-23. Documents dated up to this day were collected. This is not a
  claim that the benefits were checked as still available on that date.
- **Team review:** 0 of 34 documents are marked team-verified and 0 are accepted. The app works with
  unreviewed documents but says so in every answer, and the formal team evaluation refuses to start until the
  review is recorded.
- **OCR readings:** 49 pages use AI-assisted OCR text stored in `data/ocr/<state>/`, each with the fingerprint of
  the PDF it came from. Every OCR-based source card in the app says the reading is pending team review.
- **Current entitlement:** every page carries `current_benefit_availability: not_verified` and
  `current_entitlement_answers_allowed: false`, and tests confirm these flags survive every stage.

## What's in `data/`

| Path | Contents |
|---|---|
| `policies/<state>/` | The original PDFs |
| `ocr/<state>/` | AI-assisted OCR text files, with `review.json` listing each file's source page and fingerprint |
| `processed/<state>/pages.jsonl` | One record per page read: text plus 20–30 metadata fields |
| `processed/<state>/chunks.jsonl` | The 804 searchable chunks |
| `processed/<state>/ingestion_report.json` | Counts, fact checks passed and file fingerprints |
| `source_manifest.json` | Title, date, URL, page list, review status and fingerprint of every PDF |
| `retrieval_rules.json` | Per-state notes for the model, 208 page rules, 33 replaced-text spans, 28 core pages, 3 review guards and 51 name aliases |
| `chroma/` | The search index; built locally by `ev-rag build-index` and not stored in Git |

## Adding a jurisdiction

1. Put the PDFs in `data/policies/<state>/` and add an entry for each to `source_manifest.json`, with its hash,
   page count and the pages to use.
2. In `src/ev_policy_rag/ingest/rules.py`, add a linking function (which pages go together) and a few key
   phrases that must survive splitting, then add a row to `STATES`.
3. In `retrieval_rules.json`, add the state's aliases, core pages and a note for the model about amendments and
   limits.
4. Run `uv run ev-rag ingest`, `uv run ev-rag build-index` and `uv run pytest`, then add a few questions to
   `evaluation/dev_cases.json`.
