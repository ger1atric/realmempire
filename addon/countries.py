"""Real countries and their cities, for naming a player's cities.

Each player is dealt a country when the match begins; every city they found
takes the next unused name from its list, capital first. Pure Python with no
Anki imports: the server's computer players name their cities from here too.
"""
import hashlib
import random

try:
    from . import rules
except ImportError:
    import rules

# Capital first, then the country's other cities, roughly by size and history.
COUNTRIES = {
    "Argentina": ["Buenos Aires", "Córdoba", "Rosario", "Mendoza", "La Plata", "Mar del Plata",
                  "Salta", "Santa Fe", "San Juan", "Tucumán", "Neuquén", "Bahía Blanca",
                  "Corrientes", "Posadas", "Paraná", "Ushuaia"],
    "Australia": ["Canberra", "Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide", "Hobart",
                  "Darwin", "Gold Coast", "Newcastle", "Wollongong", "Geelong", "Townsville",
                  "Cairns", "Toowoomba", "Ballarat"],
    "Brazil": ["Brasília", "São Paulo", "Rio de Janeiro", "Salvador", "Fortaleza", "Belo Horizonte",
               "Manaus", "Curitiba", "Recife", "Porto Alegre", "Belém", "Goiânia", "Florianópolis",
               "Natal", "Maceió", "Ouro Preto"],
    "Canada": ["Ottawa", "Toronto", "Montréal", "Vancouver", "Calgary", "Edmonton", "Québec City",
               "Winnipeg", "Halifax", "Victoria", "Hamilton", "Saskatoon", "Regina", "St. John's",
               "Kingston", "Fredericton"],
    "China": ["Beijing", "Shanghai", "Guangzhou", "Xi'an", "Nanjing", "Chengdu", "Hangzhou",
              "Wuhan", "Chongqing", "Tianjin", "Suzhou", "Kunming", "Harbin", "Qingdao",
              "Luoyang", "Kaifeng"],
    "Egypt": ["Cairo", "Alexandria", "Giza", "Luxor", "Aswan", "Port Said", "Suez", "Mansoura",
              "Tanta", "Ismailia", "Faiyum", "Zagazig", "Asyut", "Damietta", "Minya", "Hurghada"],
    "Ethiopia": ["Addis Ababa", "Gondar", "Aksum", "Lalibela", "Harar", "Dire Dawa", "Mekelle",
                 "Bahir Dar", "Adama", "Hawassa", "Jimma", "Dessie", "Jijiga", "Debre Markos",
                 "Arba Minch", "Shashamane"],
    "France": ["Paris", "Lyon", "Marseille", "Toulouse", "Bordeaux", "Lille", "Nice", "Nantes",
               "Strasbourg", "Montpellier", "Rennes", "Reims", "Orléans", "Avignon", "Rouen",
               "Grenoble"],
    "Germany": ["Berlin", "Hamburg", "Munich", "Cologne", "Frankfurt", "Stuttgart", "Düsseldorf",
                "Leipzig", "Dresden", "Nuremberg", "Bremen", "Hanover", "Heidelberg", "Aachen",
                "Mainz", "Freiburg"],
    "Ghana": ["Accra", "Kumasi", "Tamale", "Cape Coast", "Takoradi", "Sunyani", "Ho", "Koforidua",
              "Obuasi", "Tema", "Wa", "Bolgatanga", "Techiman", "Winneba", "Elmina", "Nkawkaw"],
    "Greece": ["Athens", "Thessaloniki", "Sparta", "Corinth", "Patras", "Heraklion", "Larissa",
               "Volos", "Ioannina", "Rhodes", "Chania", "Kavala", "Delphi", "Argos", "Olympia",
               "Thebes"],
    "India": ["New Delhi", "Mumbai", "Kolkata", "Chennai", "Bengaluru", "Hyderabad", "Ahmedabad",
              "Jaipur", "Lucknow", "Pune", "Varanasi", "Agra", "Amritsar", "Mysuru", "Kochi",
              "Patna"],
    "Indonesia": ["Jakarta", "Surabaya", "Bandung", "Medan", "Semarang", "Makassar", "Palembang",
                  "Yogyakarta", "Denpasar", "Malang", "Padang", "Manado", "Pontianak",
                  "Banjarmasin", "Balikpapan", "Ambon"],
    "Iran": ["Tehran", "Isfahan", "Shiraz", "Tabriz", "Mashhad", "Yazd", "Kerman", "Qom", "Ahvaz",
             "Hamadan", "Rasht", "Kermanshah", "Kashan", "Bandar Abbas", "Zanjan", "Susa"],
    "Italy": ["Rome", "Milan", "Naples", "Florence", "Venice", "Turin", "Genoa", "Bologna",
              "Palermo", "Verona", "Pisa", "Siena", "Bari", "Padua", "Ravenna", "Syracuse"],
    "Japan": ["Tokyo", "Kyoto", "Osaka", "Nara", "Yokohama", "Nagoya", "Sapporo", "Kobe",
              "Fukuoka", "Hiroshima", "Sendai", "Kanazawa", "Nagasaki", "Kamakura", "Kagoshima",
              "Matsuyama"],
    "Kenya": ["Nairobi", "Mombasa", "Kisumu", "Nakuru", "Eldoret", "Malindi", "Lamu", "Thika",
              "Nyeri", "Machakos", "Garissa", "Kitale", "Kericho", "Naivasha", "Meru", "Voi"],
    "Korea": ["Seoul", "Busan", "Gyeongju", "Incheon", "Daegu", "Daejeon", "Gwangju", "Ulsan",
              "Suwon", "Jeonju", "Cheongju", "Pohang", "Gangneung", "Andong", "Jeju", "Chuncheon"],
    "Mexico": ["Mexico City", "Guadalajara", "Monterrey", "Puebla", "Oaxaca", "Mérida",
               "Querétaro", "Guanajuato", "Veracruz", "Morelia", "Tijuana", "Chihuahua",
               "Acapulco", "San Luis Potosí", "Zacatecas", "Campeche"],
    "Morocco": ["Rabat", "Casablanca", "Fez", "Marrakesh", "Tangier", "Meknes", "Agadir",
                "Oujda", "Tetouan", "Essaouira", "Chefchaouen", "Kenitra", "Safi", "El Jadida",
                "Ouarzazate", "Nador"],
    "Netherlands": ["Amsterdam", "Rotterdam", "The Hague", "Utrecht", "Eindhoven", "Groningen",
                    "Leiden", "Haarlem", "Delft", "Maastricht", "Nijmegen", "Arnhem", "Breda",
                    "Zwolle", "Tilburg", "Leeuwarden"],
    "Nigeria": ["Abuja", "Lagos", "Kano", "Ibadan", "Benin City", "Port Harcourt", "Kaduna",
                "Enugu", "Zaria", "Jos", "Ilorin", "Abeokuta", "Calabar", "Sokoto", "Maiduguri",
                "Onitsha"],
    "Norway": ["Oslo", "Bergen", "Trondheim", "Stavanger", "Tromsø", "Drammen", "Kristiansand",
               "Ålesund", "Bodø", "Fredrikstad", "Tønsberg", "Hamar", "Lillehammer", "Molde",
               "Narvik", "Hammerfest"],
    "Peru": ["Lima", "Cusco", "Arequipa", "Trujillo", "Chiclayo", "Piura", "Iquitos", "Huancayo",
             "Puno", "Cajamarca", "Ayacucho", "Tacna", "Chimbote", "Ica", "Nazca", "Huánuco"],
    "Poland": ["Warsaw", "Kraków", "Gdańsk", "Wrocław", "Poznań", "Łódź", "Szczecin", "Lublin",
               "Toruń", "Katowice", "Bydgoszcz", "Białystok", "Rzeszów", "Olsztyn", "Opole",
               "Zakopane"],
    "Portugal": ["Lisbon", "Porto", "Coimbra", "Braga", "Faro", "Évora", "Aveiro", "Funchal",
                 "Guimarães", "Setúbal", "Viseu", "Leiria", "Sintra", "Tavira", "Lagos", "Beja"],
    "Russia": ["Moscow", "Saint Petersburg", "Novgorod", "Kazan", "Yekaterinburg", "Novosibirsk",
               "Nizhny Novgorod", "Samara", "Volgograd", "Vladivostok", "Irkutsk", "Omsk",
               "Rostov", "Yaroslavl", "Murmansk", "Sochi"],
    "Spain": ["Madrid", "Barcelona", "Seville", "Valencia", "Toledo", "Granada", "Córdoba",
              "Bilbao", "Zaragoza", "Salamanca", "Málaga", "Santiago de Compostela", "Cádiz",
              "Segovia", "Pamplona", "Palma"],
    "Sweden": ["Stockholm", "Gothenburg", "Malmö", "Uppsala", "Västerås", "Örebro", "Linköping",
               "Helsingborg", "Norrköping", "Jönköping", "Lund", "Umeå", "Kiruna", "Visby",
               "Kalmar", "Luleå"],
    "Thailand": ["Bangkok", "Chiang Mai", "Ayutthaya", "Sukhothai", "Phuket", "Pattaya",
                 "Khon Kaen", "Nakhon Ratchasima", "Udon Thani", "Hat Yai", "Chiang Rai",
                 "Lopburi", "Hua Hin", "Nakhon Si Thammarat", "Kanchanaburi", "Surat Thani"],
    "Turkey": ["Ankara", "Istanbul", "Izmir", "Bursa", "Antalya", "Konya", "Adana", "Trabzon",
               "Edirne", "Gaziantep", "Kayseri", "Eskişehir", "Samsun", "Diyarbakır", "Erzurum",
               "Mardin"],
    "United Kingdom": ["London", "Edinburgh", "Manchester", "Birmingham", "Liverpool", "Glasgow",
                       "Cardiff", "Belfast", "Bristol", "York", "Oxford", "Cambridge", "Leeds",
                       "Newcastle", "Bath", "Canterbury"],
    "United States": ["Washington", "New York", "Boston", "Philadelphia", "Chicago",
                      "San Francisco", "Los Angeles", "New Orleans", "Seattle", "Denver",
                      "Atlanta", "Houston", "Charleston", "Santa Fe", "Nashville", "Honolulu"],
    "Vietnam": ["Hanoi", "Ho Chi Minh City", "Hue", "Da Nang", "Hai Phong", "Can Tho",
                "Nha Trang", "Hoi An", "Da Lat", "Vinh", "Quy Nhon", "Ha Long", "Buon Ma Thuot",
                "Rach Gia", "Thai Nguyen", "Vung Tau"],
}

# Who leads each country when a computer player plays it, so a rival with
# French cities is Napoleon rather than a name from another continent.
LEADERS = {
    "Argentina": "San Martín", "Australia": "John Curtin", "Brazil": "Pedro II",
    "Canada": "Wilfrid Laurier", "China": "Wu Zetian", "Egypt": "Cleopatra",
    "Ethiopia": "Menelik II", "France": "Napoleon", "Germany": "Frederick the Great",
    "Ghana": "Osei Tutu", "Greece": "Pericles", "India": "Ashoka", "Indonesia": "Gajah Mada",
    "Iran": "Cyrus", "Italy": "Augustus", "Japan": "Tokugawa Ieyasu", "Kenya": "Jomo Kenyatta",
    "Korea": "Sejong", "Mexico": "Montezuma", "Morocco": "Ahmad al-Mansur",
    "Netherlands": "William of Orange", "Nigeria": "Amina", "Norway": "Harald Hardrada",
    "Peru": "Pachacuti", "Poland": "Casimir the Great", "Portugal": "João II",
    "Russia": "Peter the Great", "Spain": "Isabella", "Sweden": "Gustavus Adolphus",
    "Thailand": "Ramkhamhaeng", "Turkey": "Suleiman", "United Kingdom": "Victoria",
    "United States": "Lincoln", "Vietnam": "Lê Lợi",
}


def leader_of(country):
    return LEADERS.get(country) or country


def _stable_int(text):
    return int(hashlib.sha1(str(text).encode("utf-8")).hexdigest()[:12], 16)


def dealt(seed, special=False):
    """Every country in the order this match deals them. `special`: only the ones
    with something of their own (0.69+ games, rules.SPECIALS)."""
    order = sorted(rules.SPECIALS if special else COUNTRIES)
    random.Random(_stable_int(f"countries:{seed}")).shuffle(order)
    return order


def country_for(seed, slot, special=False, taken=()):
    """The country dealt to seat `slot` in the match with this seed.

    Every seat in one match gets a different country, and client and server
    work out the same answer without asking each other.
    """
    order = dealt(seed, special)
    if taken:                    # chosen by other players: this seat gets one that's left
        order = [c for c in order if c not in taken] or order
    return order[int(slot or 0) % len(order)]


def country_of(empire):
    """This empire's country, dealing one from its uid if it never got one
    (matches begun before countries existed, simulations)."""
    if empire.get("country") not in COUNTRIES:
        order = sorted(COUNTRIES)
        empire["country"] = order[_stable_int(empire.get("uid")) % len(order)]
    return empire["country"]


_BY_CAPITAL = {names[0]: country for country, names in COUNTRIES.items()}


def country_from_cities(cities):
    """A rival's country, read off their capital's name (capitals are unique).
    None for matches begun before countries existed."""
    first = (cities or [{}])[0] or {}
    return _BY_CAPITAL.get(first.get("name"))


def next_city_name(empire):
    """The first name on the country's list that this empire hasn't used."""
    names = COUNTRIES[country_of(empire)]
    taken = {c.get("name") for c in empire.get("cities") or []}
    for name in names:
        if name not in taken:
            return name
    # Out of names: new foundings borrow the old ones, as in "New York".
    for name in names:
        if "New " + name not in taken:
            return "New " + name
    return f"{names[0]} {len(taken) + 1}"
