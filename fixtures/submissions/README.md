# Standard submission packages (test fixtures)

Our raw data comes as bid packages and combined PDFs. Each YAML here restates one project as the
**standard submission** the platform expects: a project form plus labelled document slots. Each slot
points to a source PDF and page range; a splitter cuts the slot PDFs. PDFs are not stored in git
(local copies: `sem 7/fyp_local/pdfs/<project>/`, sources: `FYP/data.zip`, `Arkens/data2.zip`,
`Arkens/testdata.zip`).

Slots: `drawings`, `geotech_report` (one per report; addenda separate), `structural_calcs`,
`correction_response`, `other`. Form fields left `null` are to be filled by the applicant in the
real product and are found by extraction in tests.

| Project | Source type | Drawings | Geotech | Responses | Calcs |
|---|---|---|---|---|---|
| oaks | LA County bid package (RFB exhibits) | 44 sheets 24x36, L/S/C/CXT, civil sheets are images, bookmarked | 3 GeoTek reports in one PDF (2016, 2019, 2020); 2019-10-22 addendum missing | none | none |
| sgrcg | LA County bid package | 89 sheets 30x42, G/C/A/S/E/P/PV, all text, bookmarked by sheet | Earth Systems Pacific 2022, Word-made, plates bookmarked | none | none |
| tide | Real permit resubmittal, Port St. Lucie FL (FBC) | 157 sheets 24x36, A/S/M/E/P, no bookmarks | TGS 2023 report | county correction comments + responses, cycles 1 and 2 | none |
