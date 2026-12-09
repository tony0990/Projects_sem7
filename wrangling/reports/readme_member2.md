# README text from Member 2

### For section 4 (row counts)

| Source | Raw rows | Rejected rows | Clean rows |
|---|---|---|---|
| FAO FPMA prices (Member 2 columns) | 1,594 | 0 | 1,594 |
| Wikipedia governorates (parsed from the cached page) | 27 | 0 (the table total row is skipped, not counted) | 27 |

## 5. Key cleaning decisions (Member 2)

1. **Empty prices are rejected, not filled.** 0 rows in this snapshot. A filled price would pass as a real observation; a rejected row stays traceable in `data/rejected/`.
2. **Missing months stay missing.** 47 months in 13 series are left as gaps (no interpolation), so the monthly table and the line chart show where the source had no data.
3. **Retail and wholesale are never mixed.** `price_type` is part of every key (duplicates, extreme flags, series). This snapshot has only retail series, so the rule is protected by a unit test on synthetic rows.
4. **One standard unit per commodity, no cross-unit guessing.** kg for solids, litre for oil and milk, "unit" for chicken and eggs. Chicken/egg prices cannot become EGP/kg without an invented weight, so they stay per unit. Every source unit in this data already equals its standard unit (factor 1.0); the rules for `100 Kg` and `Ton` exist and are tested.
5. **Duplicates:** same market + commodity + price type + date → the lowest `row_id` is kept and the others go to `rejected_duplicates.csv` naming the kept row. 0 found.
6. **Extreme prices are flagged, not deleted** (IQR rule, factor 1.5, per commodity and price type). 54 rows flagged: 39 unusually high (36 of them from March 2022 on) and 15 unusually low. Most flagged: Cottonseed oil (26), Tomatoes (13), Potatoes (9). The rule measures distance from the whole-period median, so a price that trends upward with inflation is flagged at both ends; we did not check the flagged rows one by one and do not claim they are errors. Member 3 should keep them (the monthly median is robust to them).
7. **Fuzzy matching: threshold 0.9 accepts automatically; 0.75–0.9 goes to a person.** Below the threshold a wrong match would put a market in the wrong governorate, so those names are saved in `market_match_review.csv` and applied only after a human types `accept`. Known spelling variants (Assiut/Asyut, Fayyum/Faiyum…) are unified first. The only market in this snapshot is `National Average`, so no fuzzy match was needed; the matcher is tested on synthetic names.
8. **National series stay "national".** A market name containing "national" is never matched to a governorate (Member 1's merge relies on this).
