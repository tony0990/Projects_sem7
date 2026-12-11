# Visualization notes

Context figures use the unfiltered monthly table; the YoY chart uses the selected Rice category.

## fig_m3_wheat_rice.png

![fig_m3_wheat_rice.png](figures/fig_m3_wheat_rice.png)

400 monthly observations cover 3 wheat flour/rice series. Missing months remain gaps; this context chart uses all commodities before the Rice category filter.

## fig_m3_units_box.png

![fig_m3_units_box.png](figures/fig_m3_units_box.png)

The box plots cover 16 commodities; 0/1594 retained prices change numerically under unit conversion. Commodities retain their configured kg, L or unit denominator and are not pooled across units.

## fig_m3_yoy.png

![fig_m3_yoy.png](figures/fig_m3_yoy.png)

For the actual latest month, 2026-10, Rice (unpackaged) has the highest YoY change at 2.6%; 2 commodities have a valid comparison.

## fig_m3_missing.png

![fig_m3_missing.png](figures/fig_m3_missing.png)

The largest raw missing share is 0.0%, compared with 0.0% after cleaning. Missing calendar months are absent observations and are reported separately, not counted as empty cells.

## fig_m3_numeric_before_after.png

![fig_m3_numeric_before_after.png](figures/fig_m3_numeric_before_after.png)

Wheat flour has 141 source prices and 141 retained prices. Source and standard units are both kg in this snapshot; extreme observations remain flagged rather than removed.

## fig_m3_merge_matches.png

![fig_m3_merge_matches.png](figures/fig_m3_merge_matches.png)

1464 price rows match a World Bank year; 130 price rows have no indicator year, and 5 World Bank annual years have no prices. Right-only years are counted for diagnostics and not published as price rows.
