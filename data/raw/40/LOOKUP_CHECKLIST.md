# New Westminster (SD 40) School Locator lookups, round 1

Locator: https://mybaragar.com/index.cfm?event=page.SchoolLocatorPublic&DistrictCode=BC40

For each street: type the street name only (no house number), solve the CAPTCHA, then save the page that lists the
address ranges (File > Save Page As, 'Webpage, HTML only') as `<street>_ranges.html` and upload it. Order matters:
the first streets cover the most catchment lines. The % is how much of the current (approximate, nearest-school)
elementary lines are checked once that street is done; the real lines will differ, so round 2 follows the answers.

- [x]  1. 10th Ave  (43%)
- [x]  2. Seventh Ave  (53%)
- [x]  3. Blackberry Dr  (59%)
- [x]  4. Duncan St  (66%)
- [-]  5. Queensborough Bridge  (70%)  skip: a bridge has no addresses
- [x]  6. Jamieson Crt  (72%)
- [x]  7. Quayside Dr  (75%)
- [x]  8. Tenth St  (78%)
- [x] extra: Queens Ave

## Round 2 (ranked against the map drawn from round 1's 156 answered addresses: scripts/locator_map.py, then MAP=... locator_streets.py)

- [x]  1. McBride Blvd  (53%)
- [x]  2. Eighth Ave  (68%)
- [ ]  3. Stewardson Way  (77%)  carried to round 3
- [x]  4. Columbia St  (84%)
- [x]  5. E Tenth Ave  (87%)

## Round 3 (map redrawn from 278 answered addresses, Fraser River cut out)

- [x] 1. Stewardson Way  (66%)  only 3 addresses
- [ ] 2. First St  (71%)
- [ ] 3. Fourth Ave  (76%)
- [ ] 4. Royal Ave  (80%)
- [ ] 5. Glen Crt  (84%)
- [ ] 6. Richmond St  (87%)
- [-] Alice St: not in the locator (no addresses listed); its stretch stays a best guess
