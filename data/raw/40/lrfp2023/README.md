# New Westminster Schools, Long Range Facilities Plan (accepted June 27, 2023; August 2023 edition)

Source: newwestschools.ca, SD40-Long-Range-Facilities-Plan-JUNE-27-2023-UPDATE-ACCEPTED-VERSION-FINAL.pdf, section 5.3
(pages 32-35 of the PDF): catchment maps for the regular elementary program (p. 32), middle schools (p. 33),
French immersion (p. 34) and Montessori (p. 35). Images extracted from the PDF.

- elementary_map_p32.png: the elementary map (1761 x 797 px)
- fit_elementary.json: placed from the eight school sites (red boxes) by scripts/fit_map_to_points.py: 4.91 m/px,
  rotation -39.5 deg, median residual 6 m
- traced_elementary_2023.geojson: scripts/trace_fill_map.py with seeds_elementary.json (CROP=0,0,1761,690)

Check against the School Locator answers (data/raw/40/locator_answers.csv, 1,022 placed addresses, December 2026):
93.3% agree with the 2023 map. Most disagreements (36 addresses) are F.W. Howay in the locator where the 2023 map
shows Skwo:wech, i.e. the Howay / Skwo:wech line has moved since 2023.
