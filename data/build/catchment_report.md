# Catchment validation (2026-12-18)

## SD36 Surrey — official

- source: https://services5.arcgis.com/YRpe0VKTJytZSSIB/arcgis/rest/services/Elementary%20School%20Catchments/FeatureServer/0
- catchments: 100
- raw overlaps: none
- simplified overlaps: 63; max 268 m²
- overlaps ≥ 600 m²: none ✅
- enclosed gaps > 300 m²: 321 m² near 49.18380,-122.68665; 450 m² near 49.19167,-122.85617; 558 m² near 49.17713,-122.86213; 528 m² near 49.13374,-122.85808; 366 m² near 49.11904,-122.85068; 308 m² near 49.20252,-122.82952; 636 m² near 49.12739,-122.75654; 300 m² near 49.09525,-122.78277; 2,220 m² near 49.11332,-122.70169; 1,359 m² near 49.12166,-122.69918; 430 m² near 49.12358,-122.69317; 618 m² near 49.07615,-122.69169; 7,567 m² near 49.09585,-122.70176; 804 m² near 49.11024,-122.69468
- school inside own polygon: 98/100 ❌ ['KATZIE', 'COUGAR CREEK']
- file: 36.geojson 122 KB

## SD37 Delta — official

- source: https://maps.delta.ca/arcgis/rest/services/DeltaMap/CommunityServices/MapServer/20
- catchments: 24
- raw overlaps: none
- simplified overlaps: 11; max 338 m²
- overlaps ≥ 600 m²: none ✅
- enclosed gaps > 300 m²: 25,371,408 m² near 49.12207,-122.96812
- matched Pebble Hill → Pebble Hill Traditional Elementary (by name)
- matched Jarvis → Jarvis Traditional Elementary (by name)
- school inside own polygon: 24/24 ✅
- file: 37.geojson 105 KB

## SD39 Vancouver — official

- source: https://media.vsb.bc.ca/media/Default/medialib/elementarycatchmentboundaries.d7543490727.zip
- catchments: 73
- raw overlaps: none
- simplified overlaps: 20; max 217 m²
- overlaps ≥ 600 m²: none ✅
- enclosed gaps > 300 m²: 409 m² near 49.21501,-123.07714; 469 m² near 49.27439,-123.13231; 2,272 m² near 49.23037,-123.12824; 360 m² near 49.21938,-123.14501; 1,241 m² near 49.26458,-123.15285; 632 m² near 49.26348,-123.12781; 549 m² near 49.23081,-123.16285; 5,025 m² near 49.23390,-123.18538; 664 m² near 49.22577,-123.10501; 4,504 m² near 49.22122,-123.10194; 456 m² near 49.26653,-123.08139; 1,500 m² near 49.25211,-123.04962; 1,320 m² near 49.25220,-123.03912; 348 m² near 49.27828,-123.05313
- ⚠ Carleton: no BCGW school matched
- matched Wolfe → General Wolfe Elementary (by name)
- matched Beaconsfield → Lord Beaconsfield Elementary (by name)
- matched Roberts → Lord Roberts Elementary (by name)
- matched Strathcona → Lord Strathcona Community Elementary (by name)
- matched Brock → General Brock Elementary (by name)
- matched Trudeau → Pierre Elliott Trudeau Elementary (by name)
- matched Dickens → Charles Dickens Elementary (by location)
- matched Livingstone → David Livingstone Elementary (by name)
- matched Seymour → Admiral Seymour Elementary (by name)
- matched Secord → Laura Secord Elementary (by name)
- matched ¿uuqinak’uuh Grandview → Grandview ¿uuqinak’uuh Elementary (by name)
- matched Franklin → Sir John Franklin Community (by name)
- matched Lord → Dr A R Lord Elementary (by name)
- matched Nelson → Lord Nelson Elementary (by name)
- matched Maquinna → Chief Maquinna Elementary (by name)
- matched šxʷəxʷaʔəs Thunderbird → Thunderbird šxʷəxʷaʔəs Elementary (by name)
- matched Grenfell → Sir Wilfred Grenfell Community (by name)
- matched Bruce → Graham Bruce Community Elementary (by name)
- matched Norquay → John Norquay Elementary (by name)
- matched Cunningham → G T Cunningham Elementary (by name)
- matched Weir → Dr George M Weir Elementary (by name)
- matched Cook → Captain James Cook Elementary (by name)
- matched MacCorkindale → Dr H N Maccorkindale Elementary (by name)
- matched Douglas → Sir James Douglas Elementary (by location)
- matched Oppenheimer → David Oppenheimer Elementary (by name)
- matched Moberly → Walter Moberly Elementary (by name)
- matched Kingsford Smith → Sir Charles Kingsford-Smith (by name)
- matched Fleming → Sir Sandford Fleming Elementary (by name)
- matched Henderson → John Henderson Elementary (by name)
- matched Van Horne → Sir Wm Van Horne Elementary (by name)
- matched Sexsmith → J.W. Sexsmith Community Elementary (by name)
- matched Laurier → Sir Wilfrid Laurier Elementary (by name)
- matched Jamieson → Dr Annie B Jamieson Elementary (by name)
- matched Osler → Sir William Osler Elementary (by name)
- matched Carr → Emily Carr Elementary (by name)
- matched Cavell → Edith Cavell Elementary (by name)
- matched Fraser → Simon Fraser Elementary (by name)
- matched Nightingale → Florence Nightingale Elementary (by name)
- matched Gordon → General Gordon Elementary (by name)
- matched Hudson → Henry Hudson Elementary (by name)
- matched McKechnie → Dr R E McKechnie Elementary (by name)
- matched Kitchener → Lord Kitchener Elementary (by name)
- matched Norma Rose Point → Norma Rose Point Elementary Junior (by name)
- matched Mackenzie → Sir Alexander Mackenzie Elementary (by name)
- matched McBride → Sir Richard McBride Elementary (by location)
- school inside own polygon: 62/72 ❌ ['Quilchena', 'Trudeau', '¿uuqinak’uuh Grandview', 'šxʷəxʷaʔəs Thunderbird', 'Renfrew', 'Nootka', 'Osler', 'Queen Elizabeth', 'Mackenzie', 'McBride']
- file: 39.geojson 58 KB

## SD44 North Vancouver — official

- source: https://geoweb.dnv.org/Products/Data/KML/RegSchoolCatchmentAreas_kml.zip
- catchments: 26
- raw overlaps: none
- simplified overlaps: 12; max 46 m²
- overlaps ≥ 600 m²: none ✅
- enclosed gaps > 300 m²: none ✅
- ⚠ CLOVERLEY: no BCGW school matched (New school opened Sept 2026: no Fraser rank yet and not yet in the BCGW school layer.)
- school inside own polygon: 25/25 ✅
- file: 44.geojson 176 KB

## SD38 Richmond — traced

- source: Richmond School District 2026-27 School Catchment Boundaries map (PDF, user-supplied)
- catchments: 38
- raw overlaps: none
- simplified overlaps: 43; max 260 m²
- overlaps ≥ 600 m²: none ✅
- enclosed gaps > 300 m²: 443 m² near 49.17409,-123.15842; 1,721 m² near 49.16929,-123.15856; 4,277 m² near 49.15552,-123.15872; 1,292 m² near 49.14669,-123.13662; 446 m² near 49.14821,-123.12580; 348 m² near 49.14505,-123.12544; 866 m² near 49.14288,-123.12538; 603 m² near 49.13943,-123.12547; 10,328 m² near 49.12293,-123.13687; 1,140 m² near 49.14533,-123.19419; 591 m² near 49.15172,-123.19537; 1,256 m² near 49.15432,-123.19556; 407 m² near 49.16070,-123.17443; 364 m² near 49.16167,-123.17544; 504 m² near 49.16284,-123.18022; 875 m² near 49.16286,-123.17631; 335 m² near 49.16269,-123.15957; 647 m² near 49.14682,-123.15880; 974 m² near 49.14115,-123.16061; 1,084 m² near 49.13061,-123.16988; 379 m² near 49.12661,-123.16985; 400 m² near 49.12678,-123.17365; 806 m² near 49.12455,-123.17432; 894 m² near 49.14256,-123.18114; 710 m² near 49.14755,-123.18101; 2,707 m² near 49.15122,-123.16961; 503 m² near 49.14281,-123.16969; 491 m² near 49.13277,-123.19405; 379 m² near 49.13409,-123.18114; 2,548 m² near 49.12271,-123.17511; 1,368 m² near 49.13741,-123.18107; 865 m² near 49.14848,-123.16117; 337 m² near 49.17391,-123.17668; 736 m² near 49.16788,-123.18114; 5,691 m² near 49.16299,-123.18107; 459 m² near 49.15635,-123.19583; 479 m² near 49.16734,-123.16973; 853 m² near 49.16952,-123.16977; 331 m² near 49.17097,-123.16967; 424 m² near 49.17296,-123.16964; 379 m² near 49.12315,-123.15349; 641 m² near 49.13676,-123.15445; 1,309 m² near 49.13738,-123.13668; 1,291 m² near 49.12697,-123.15323; 804 m² near 49.13067,-123.15469; 990 m² near 49.15082,-123.12237; 313 m² near 49.19999,-123.11755; 354 m² near 49.18727,-123.11250; 406 m² near 49.18433,-123.11471; 310 m² near 49.18501,-123.12437; 788 m² near 49.18109,-123.12427; 2,485 m² near 49.16927,-123.12446; 1,601 m² near 49.16065,-123.12254; 561 m² near 49.16263,-123.15753; 308 m² near 49.16264,-123.15595; 758 m² near 49.16257,-123.14897; 1,138 m² near 49.16261,-123.14191; 593 m² near 49.16013,-123.13655; 618 m² near 49.16447,-123.13640; 546 m² near 49.16828,-123.13634; 510 m² near 49.17675,-123.13625; 628 m² near 49.17436,-123.13634; 1,842 m² near 49.13355,-123.11648; 1,336 m² near 49.13670,-123.11442; 1,118 m² near 49.13812,-123.10330; 581 m² near 49.13513,-123.10356; 754 m² near 49.13219,-123.08703; 476 m² near 49.12379,-123.08738; 3,586 m² near 49.15898,-123.11410; 2,118 m² near 49.15537,-123.11021; 1,158 m² near 49.15850,-123.10284; 467 m² near 49.16028,-123.09588; 508 m² near 49.16049,-123.09325; 432 m² near 49.16882,-123.08683; 1,269 m² near 49.16785,-123.08176; 775 m² near 49.16697,-123.08036; 591 m² near 49.17139,-123.06653; 640 m² near 49.17534,-123.05763; 602 m² near 49.17664,-123.02052; 366 m² near 49.17609,-123.01636; 3,580 m² near 49.16933,-123.00143; 2,043 m² near 49.17331,-122.99106; 1,200 m² near 49.16733,-122.99025; 1,546 m² near 49.14067,-123.07180; 2,625 m² near 49.14516,-123.05804; 892 m² near 49.14889,-123.05064; 1,368 m² near 49.14813,-123.04707; 407 m² near 49.12497,-123.07727; 3,003 m² near 49.14126,-123.12132; 3,916 m² near 49.15167,-123.10307; 590 m² near 49.18360,-123.10668; 3,298 m² near 49.17352,-123.11706; 301 m² near 49.20235,-123.05863; 387 m² near 49.18546,-123.10275; 380 m² near 49.18559,-123.10229; 839 m² near 49.18426,-123.07077; 1,943 m² near 49.18875,-123.06911; 1,728 m² near 49.19122,-123.10216; 1,895 m² near 49.19559,-123.10237
- ⚠ City Centre Elementary: no BCGW school matched (New school (opens 2026); seeded from the district map label)
- school inside own polygon: 37/37 ✅
- file: 38.geojson 84 KB

## SD40 New Westminster — traced

- source: data/raw/40/blocks_elementary.geojson
- catchments: 8
- raw overlaps: none
- simplified overlaps: 9; max 66 m²
- overlaps ≥ 600 m²: none ✅
- enclosed gaps > 300 m²: none ✅
- school inside own polygon: 8/8 ✅
- file: 40.geojson 41 KB

## SD43 Coquitlam — located

- source: data/raw/43/blocks_elementary.geojson
- catchments: 47
- raw overlaps: none
- simplified overlaps: 96; max 199 m²
- overlaps ≥ 600 m²: none ✅
- enclosed gaps > 300 m²: 309 m² near 49.26353,-122.86270; 10,284 m² near 49.36595,-122.85868; 7,761 m² near 49.37855,-122.63975; 299,445 m² near 49.45282,-122.54889; 6,842 m² near 49.39285,-122.63622; 35,829 m² near 49.38677,-122.63805; 2,047 m² near 49.39766,-122.63640; 1,414 m² near 49.38205,-122.63774; 1,625 m² near 49.38110,-122.63795; 3,248 m² near 49.39923,-122.63762; 6,881 m² near 49.42888,-122.64187; 2,828 m² near 49.43100,-122.64158; 2,233 m² near 49.43354,-122.64204; 8,946 m² near 49.42164,-122.64408; 6,690 m² near 49.41811,-122.64463; 2,495 m² near 49.43173,-122.65209; 3,452 m² near 49.42022,-122.69633; 1,222 m² near 49.36318,-122.73734; 1,492 m² near 49.31528,-122.76770; 6,900 m² near 49.33533,-122.76714; 5,490 m² near 49.34468,-122.76685; 4,159 m² near 49.33256,-122.76851; 3,162 m² near 49.31276,-122.77071; 6,896 m² near 49.32040,-122.77051; 1,609 m² near 49.31026,-122.77178; 4,675 m² near 49.34100,-122.77084; 3,987 m² near 49.33869,-122.77129; 2,474 m² near 49.38070,-122.77255; 26,847 m² near 49.37970,-122.78047; 8,466 m² near 49.38876,-122.78225
- school inside own polygon: 47/47 ✅
- file: 43.geojson 229 KB

## SD45 West Vancouver — traced

- source: data/raw/45/blocks_elementary.geojson
- catchments: 12
- clipped HOLLYBURN against official neighbours: -1,415,957 m²
- clipped WESTCOT against official neighbours: -4 m²
- raw overlaps: none
- simplified overlaps: 14; max 183 m²
- overlaps ≥ 600 m²: none ✅
- enclosed gaps > 300 m²: 307 m² near 49.33060,-123.12953
- school inside own polygon: 12/12 ✅
- file: 45.geojson 74 KB

