"""Borders by year (row 8187-af3a): who held each of today's countries in each year from 1960, where it was not
itself under today's name.

Keyed by today's area name (Natural Earth, as in the area picture). Each entry: (first year, last year, words).
A year is read as it stood at the END of that year, as the border pictures are (CShapes): Kenya became
independent on 12 Dec 1963, so 1963 is Kenya and 1962 is the last year of the colony.
Sources: the CShapes 2.0 dates for borders and independence; renamings and rulers from the countries' own
histories (Owner 27 Nov: "trust your research"; wording kept 2 Dec). Chinese and Polish come through
scripts/translate_lang.py like the app's own words.
"""

UK, FR, PT, ES, BE, NL, AU = "Britain", "France", "Portugal", "Spain", "Belgium", "the Netherlands", "Australia"
USSR, YUGO, CSSR = "Part of the Soviet Union", "Part of Yugoslavia", "Part of Czechoslovakia"
FED = "the Federation of Rhodesia and Nyasaland"
GILBERT = "Part of the Gilbert and Ellice Islands, ruled by Britain"
TRUST = "Part of a UN trust territory run by the United States"


def ruled(by, name=None):
    return f"{name}, ruled by {by}" if name else f"Ruled by {by}"


def guarded(name=None):
    return f"{name}, under British protection" if name else "Under British protection"


HOLDERS = {
    # Africa
    "Algeria": [(1960, 1961, ruled(FR, "French Algeria"))],
    "Angola": [(1960, 1974, ruled(PT, "Portuguese Angola"))],
    "Benin": [(1960, 1974, "Called Dahomey")],
    "Botswana": [(1960, 1965, ruled(UK, "Bechuanaland"))],
    "Burkina Faso": [(1960, 1983, "Called Upper Volta")],
    "Burundi": [(1960, 1961, "Part of Ruanda-Urundi, ruled by Belgium")],
    "Rwanda": [(1960, 1961, "Part of Ruanda-Urundi, ruled by Belgium")],
    "Cape Verde": [(1960, 1974, ruled(PT))],
    "Comoros": [(1960, 1974, ruled(FR))],
    "Democratic Republic of the Congo": [(1960, 1963, "Called the Republic of the Congo (Léopoldville)"),
                                         (1971, 1996, "Called Zaire")],
    "Djibouti": [(1960, 1966, ruled(FR, "French Somaliland")),
                 (1967, 1976, ruled(FR, "The French Territory of the Afars and the Issas"))],
    "Equatorial Guinea": [(1960, 1962, ruled(ES, "Spanish Guinea")), (1963, 1967, ruled(ES))],
    "Eritrea": [(1960, 1992, "Part of Ethiopia")],
    "Eswatini": [(1960, 1967, ruled(UK, "Swaziland")), (1968, 2017, "Called Swaziland")],
    "The Gambia": [(1960, 1964, ruled(UK))],
    "Guinea-Bissau": [(1960, 1973, ruled(PT, "Portuguese Guinea"))],
    "Kenya": [(1960, 1962, ruled(UK, "Kenya Colony"))],
    "Lesotho": [(1960, 1965, ruled(UK, "Basutoland"))],
    "Madagascar": [(1960, 1974, "Called the Malagasy Republic")],
    "Malawi": [(1960, 1963, f"Nyasaland, ruled by Britain, in {FED}")],
    "Zambia": [(1960, 1963, f"Northern Rhodesia, ruled by Britain, in {FED}")],
    "Zimbabwe": [(1960, 1963, f"Southern Rhodesia, ruled by Britain, in {FED}"),
                 (1964, 1964, ruled(UK, "Southern Rhodesia")),
                 (1965, 1978, "Rhodesia: broke from Britain, recognised by no country"),
                 (1979, 1979, ruled(UK, "Southern Rhodesia, again"))],
    "Mauritius": [(1960, 1967, ruled(UK))],
    "Mozambique": [(1960, 1974, ruled(PT, "Portuguese Mozambique"))],
    "Namibia": [(1960, 1989, "South West Africa, ruled by South Africa")],
    "São Tomé and Príncipe": [(1960, 1974, ruled(PT))],
    "Seychelles": [(1960, 1975, ruled(UK))],
    "Sierra Leone": [(1960, 1960, ruled(UK))],
    "South Sudan": [(1960, 2010, "Part of Sudan")],
    "Tanzania": [(1960, 1960, ruled(UK, "Tanganyika")), (1961, 1963, "Called Tanganyika")],
    "Uganda": [(1960, 1961, ruled(UK))],
    "Western Sahara": [(1960, 1975, ruled(ES, "Spanish Sahara")),
                       (1976, 1978, "Held by Morocco and Mauritania"),
                       (1979, 2019, "Mostly held by Morocco (its status is disputed)")],
    "Egypt": [(1960, 1960, "The United Arab Republic, joined with Syria"),
              (1961, 1970, "Called the United Arab Republic")],
    "Syria": [(1960, 1960, "Part of the United Arab Republic, with Egypt")],
    # Middle East
    "Bahrain": [(1960, 1970, guarded())],
    "Kuwait": [(1960, 1960, guarded())],
    "Qatar": [(1960, 1970, guarded())],
    "United Arab Emirates": [(1960, 1970, guarded("The Trucial States"))],
    "Oman": [(1960, 1969, "Called Muscat and Oman")],
    "Yemen": [(1960, 1966, "Two lands: Yemen in the north; Aden and its protectorates, ruled by Britain, in the south"),
              (1967, 1989, "Two states: North Yemen and South Yemen")],
    "Palestine": [(1960, 1966, "The West Bank held by Jordan, Gaza by Egypt"),
                  (1967, 1993, "Occupied by Israel"),
                  (1994, 2019, "Partly self-governed (the Palestinian Authority), occupied by Israel")],
    # Europe
    **{name: [(1960, 1990, USSR)] for name in (
        "Ukraine", "Belarus", "Moldova", "Estonia", "Latvia", "Lithuania", "Georgia", "Armenia", "Azerbaijan",
        "Kazakhstan", "Kyrgyzstan", "Tajikistan", "Turkmenistan", "Uzbekistan")},
    "Baikonur": [(1960, 1990, USSR), (1994, 2019, "Land of Kazakhstan, leased by Russia")],
    "Russia": [(1960, 1990, "The largest part of the Soviet Union")],
    "Germany": [(1960, 1989, "West Germany; the east was East Germany")],
    "Czech Republic": [(1960, 1992, CSSR)],
    "Slovakia": [(1960, 1992, CSSR)],
    "Slovenia": [(1960, 1991, YUGO)],
    "Croatia": [(1960, 1991, YUGO)],
    "Bosnia and Herzegovina": [(1960, 1991, YUGO)],
    "North Macedonia": [(1960, 1990, YUGO)],
    "Serbia": [(1960, 2002, YUGO), (2003, 2005, "Part of Serbia and Montenegro")],
    "Montenegro": [(1960, 2002, YUGO), (2003, 2005, "Part of Serbia and Montenegro")],
    "Kosovo": [(1960, 1998, YUGO), (1999, 2002, "Run by the United Nations, inside Yugoslavia"),
               (2003, 2005, "Run by the United Nations, inside Serbia and Montenegro"),
               (2006, 2007, "Run by the United Nations, inside Serbia")],
    "Malta": [(1960, 1963, ruled(UK))],
    "Turkish Republic of Northern Cyprus": [(1960, 1973, "Part of Cyprus")],
    # Asia
    "Bangladesh": [(1960, 1970, "East Pakistan, part of Pakistan")],
    "Brunei": [(1960, 1983, guarded())],
    "Cambodia": [(1970, 1974, "Called the Khmer Republic"), (1975, 1978, "Called Democratic Kampuchea"),
                 (1979, 1988, "Called the People's Republic of Kampuchea")],
    "Hong Kong": [(1960, 1996, ruled(UK))],
    "Macau": [(1960, 1998, ruled(PT))],
    "Malaysia": [(1960, 1962, "The Federation of Malaya; Sabah and Sarawak ruled by Britain")],
    "Singapore": [(1960, 1962, ruled(UK, "Self-governing")), (1963, 1964, "Part of Malaysia")],
    "Sri Lanka": [(1960, 1971, "Called Ceylon")],
    "Myanmar": [(1960, 1988, "Called Burma")],
    "Maldives": [(1960, 1964, guarded())],
    "Vietnam": [(1960, 1975, "Two states: North Vietnam and South Vietnam")],
    "East Timor": [(1960, 1975, ruled(PT, "Portuguese Timor")),
                   (1976, 1998, "Held by Indonesia (the UN did not recognise it)"),
                   (1999, 2001, "Run by the United Nations")],
    # Oceania
    "Papua New Guinea": [(1960, 1974, ruled(AU))],
    "Fiji": [(1960, 1969, ruled(UK))],
    "Samoa": [(1960, 1961, ruled("New Zealand", "Western Samoa")), (1962, 1996, "Called Western Samoa")],
    "Nauru": [(1960, 1967, ruled(AU))],
    "Tonga": [(1960, 1969, guarded())],
    "Solomon Islands": [(1960, 1977, ruled(UK))],
    "Tuvalu": [(1960, 1975, GILBERT), (1976, 1977, ruled(UK, "The Ellice Islands"))],
    "Kiribati": [(1960, 1975, GILBERT), (1976, 1978, ruled(UK, "The Gilbert Islands"))],
    "Vanuatu": [(1960, 1979, "The New Hebrides, ruled by Britain and France")],
    "Federated States of Micronesia": [(1960, 1985, TRUST)],
    "Marshall Islands": [(1960, 1985, TRUST)],
    "Palau": [(1960, 1993, TRUST)],
    # The Americas
    "The Bahamas": [(1960, 1972, ruled(UK))],
    "Jamaica": [(1960, 1961, ruled(UK))],
    "Trinidad and Tobago": [(1960, 1961, ruled(UK))],
    "Barbados": [(1960, 1965, ruled(UK))],
    "Belize": [(1960, 1972, ruled(UK, "British Honduras")), (1973, 1980, ruled(UK))],
    "Guyana": [(1960, 1965, ruled(UK, "British Guiana"))],
    "Suriname": [(1960, 1974, "Part of the Kingdom of the Netherlands")],
    "Antigua and Barbuda": [(1960, 1980, ruled(UK))],
    "Dominica": [(1960, 1977, ruled(UK))],
    "Grenada": [(1960, 1973, ruled(UK))],
    "Saint Lucia": [(1960, 1978, ruled(UK))],
    "Saint Vincent and the Grenadines": [(1960, 1978, ruled(UK))],
    "Saint Kitts and Nevis": [(1960, 1982, ruled(UK))],
}
