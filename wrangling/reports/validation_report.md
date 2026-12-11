# Validation report

Passed 19/19 checks.

| Check | passed | failing_rows | Detail |
|---|---|---:|---|
| final dataset is not empty | True | 0 | rows=259 |
| prices are finite and greater than zero | True | 0 | No NaN, infinity, zero or negative prices |
| months are valid and inside configured window | True | 0 | 2015-01 through 2026-10 |
| monthly series keys are unique | True | 0 | month, commodity, price_type, market |
| governorates occur in the reference list or are national | True | 0 | Reference: parsed cached Wikipedia table |
| market to governorate attribution agrees with integration | True | 0 | Market attribution must match checked integration |
| units equal the configured standard for each commodity | True | 0 | One expected unit per commodity; unknown commodities require config update |
| YoY is finite and within configured bounds | True | 0 | Missing comparison months remain blank |
| YoY uses exactly twelve calendar months | True | 0 | Independent lookup; no shifting by observation count |
| invalid dates are retained with reasons | True | 0 | Explicit configured formats; row IDs match rejected date records |
| merged: inflation_pct matches World Bank reference | True | 0 | Published values must match; unavailable years stay missing |
| merged: usd_egp matches World Bank reference | True | 0 | Published values must match; unavailable years stay missing |
| monthly: inflation_pct matches World Bank reference | True | 0 | Published values must match; unavailable years stay missing |
| monthly: usd_egp matches World Bank reference | True | 0 | Published values must match; unavailable years stay missing |
| personal twist is applied | True | 0 | {'type': 'category', 'value': 'Rice'} |
| raw identities reconcile with clean and rejected rows | True | 0 | Disjoint row ID sets, not just counts |
| transformation accounts for every input identity | True | 0 | input=1594, selected observations=259, exclusions=1335, date rejects=0 |
| every final row has raw row lineage | True | 0 | 259 contributing observations mapped to 259 monthly rows |
| monthly prices reconcile with contributing observations | True | 0 | aggregation=median |
