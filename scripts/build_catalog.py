"""Build films.json from real sources.

    uv run scripts/build_catalog.py

Facts come only from sources, never from a language model:
- runtime, genres, countries, languages: OMDb API (by IMDb id, key in .env);
- year: Wikidata, earliest publication date (P577) of the item with that
  IMDb id. OMDb "Year" is often a regional (US) release year, e.g. 2003 for
  Spirited Away (premiere 2001), so Wikidata is used; OMDb year is the
  fallback and every discrepancy is printed;
- Russian title: Wikidata Russian label, OMDb title as fallback.

The five course examples (materials/films_kz_example.json) are copied as is,
with their own sources. Descriptions are Russian retellings of the OMDb plot
written with an AI assistant (allowed by the assignment).
"""

import json
import os
import re
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "films.json"
KZ_EXAMPLE = ROOT / "materials" / "films_kz_example.json"
KZ_EXAMPLE_FALLBACK = ROOT / "scripts" / "films_kz_example.json"
USER_AGENT = "kinomaniac-catalog-builder/0.1 (educational project)"

# (catalog id, IMDb id, Russian description based on the OMDb plot)
INTERNATIONAL = [
    ("f-01", "tt0816692", "Земля почти непригодна для жизни, и команда астронавтов отправляется через червоточину искать человечеству новый дом. Отец, улетевший от дочери, сражается со временем, которое течёт по-разному."),
    ("f-02", "tt3659388", "Астронавта по ошибке оставляют одного на Марсе. Ему приходится выращивать еду и чинить технику, чтобы дожить до спасения."),
    ("f-03", "tt2543164", "По всему миру приземляются огромные инопланетные корабли, и лингвист Луиза Бэнкс пытается найти с пришельцами общий язык, пока страны готовятся к войне."),
    ("f-04", "tt0088763", "Школьник Марти Макфлай на машине времени, построенной его другом-учёным Доком Брауном, случайно попадает на 30 лет назад и мешает знакомству собственных родителей."),
    ("f-05", "tt1631867", "Солдат на войне с инопланетянами после каждой гибели заново проживает один и тот же день и вместе с опытной воительницей ищет способ уничтожить врага."),
    ("f-06", "tt0107048", "Язвительный телеведущий прогноза погоды застревает во временной петле и раз за разом проживает один и тот же день в маленьком городке."),
    ("f-07", "tt0470752", "Молодого программиста приглашают проверить, насколько человечен гуманоидный робот с искусственным интеллектом, и эксперимент оборачивается опасной игрой."),
    ("f-08", "tt1798709", "В недалёком будущем одинокий писатель влюбляется в операционную систему с искусственным интеллектом, созданную угадывать все его желания."),
    ("f-09", "tt0910970", "Люди покинули замусоренную Землю, а маленький робот-уборщик влюбляется в летающего робота-разведчика и помогает вернуть людям надежду."),
    ("f-10", "tt0133093", "Хакер узнаёт, что привычный мир — компьютерная симуляция, которую создали машины, и вступает в борьбу за свободу людей."),
    ("f-11", "tt0947798", "Неуверенная в себе балерина получает роль мечты в «Лебедином озере», но под давлением граница между реальностью и галлюцинациями начинает стираться."),
    ("f-12", "tt2582802", "Молодой барабанщик поступает в элитную музыкальную консерваторию, где жестокий преподаватель доводит учеников до предела ради величия."),
    ("f-13", "tt1130884", "Двое федеральных маршалов приезжают в психиатрическую лечебницу на мрачном острове, чтобы расследовать исчезновение пациентки."),
    ("f-14", "tt2278388", "Владелец старого роскошного отеля рассказывает писателю, как в юности служил посыльным у легендарного консьержа в эпоху расцвета гостиницы."),
    ("f-15", "tt1675434", "Парализованный после несчастного случая аристократ нанимает в сиделки парня из неблагополучного пригорода, и между ними завязывается дружба."),
    ("f-16", "tt0211915", "Мечтательная парижская официантка Амели решает тайно делать окружающих счастливее и по пути находит собственную любовь."),
    ("f-17", "tt0099785", "Восьмилетнего мальчишку по ошибке забывают дома на Рождество, и он в одиночку защищает дом от двух незадачливых грабителей."),
    ("f-18", "tt0114709", "Ковбой Вуди ревнует хозяина к новой игрушке — космическому рейнджеру Баззу, но, потерявшись, им приходится объединиться, чтобы вернуться домой."),
    ("f-19", "tt0245429", "Во время переезда десятилетняя девочка попадает в мир духов, богов и ведьм, где её родители превращаются в свиней, и ей нужно их спасти."),
    ("f-20", "tt2380307", "Мальчик Мигель мечтает о музыке, которую запрещает его семья, и попадает в Страну мёртвых, чтобы найти прапрадеда — легендарного певца."),
    ("f-21", "tt1049413", "Ворчливый старик привязывает к дому тысячи воздушных шаров и улетает в Южную Америку, не заметив на крыльце юного скаута."),
    ("f-22", "tt0096283", "Две сестры переезжают в деревню поближе к больной маме и знакомятся с добрыми лесными духами, среди которых огромный Тоторо."),
    ("f-23", "tt4468740", "Медвежонок Паддингтон подрабатывает, чтобы купить тёте Люси подарок на сотый день рождения, но подарок крадут, а в тюрьму попадает сам Паддингтон."),
    ("f-24", "tt6751668", "Бедная семья Ким хитростью устраивается работать в дом богатой семьи Пак, но жадность и классовое неравенство приводят к катастрофе."),
    ("f-25", "tt0114369", "Двое детективов выслеживают серийного убийцу, который выбирает жертв по семи смертным грехам."),
    ("f-26", "tt5052448", "Темнокожий парень едет на выходные знакомиться с родителями своей белой девушки, и смутная тревога перерастает в кошмар."),
    ("f-27", "tt0081505", "Семья на зиму остаётся смотрителями в уединённом горном отеле, где зловещая сила толкает отца к насилию, а сын видит жуткие видения."),
    ("f-28", "tt6644200", "Семья пытается выжить в мире, захваченном слепыми инопланетными тварями, которые охотятся на любой звук."),
    ("f-29", "tt0108052", "В оккупированной Польше времён Второй мировой промышленник Оскар Шиндлер спасает от гибели более тысячи евреев, работавших на его фабрике."),
    ("f-30", "tt0172495", "Преданный римский полководец становится рабом и гладиатором и стремится отомстить императору, убившему его семью."),
    ("f-31", "tt8579674", "Первая мировая война: двое молодых британских солдат должны пересечь вражескую территорию и доставить приказ, который спасёт 1600 человек от ловушки."),
    ("f-32", "tt1392190", "В постапокалиптической пустыне воительница Фуриоса бежит от тирана вместе с его пленницами, и к ним примыкает бродяга Макс."),
    ("f-33", "tt0110413", "Двенадцатилетняя девочка, семью которой убили продажные полицейские, просит помощи у одинокого наёмного убийцы-соседа."),
    ("f-34", "tt3783958", "Джазовый пианист и начинающая актриса влюбляются в Лос-Анджелесе, но мечты о карьере ставят их любовь под удар."),
    ("f-35", "tt0112471", "Американец и француженка знакомятся в поезде и проводят вместе одну ночь в Вене, зная, что утром им придётся расстаться."),
    ("f-36", "tt0111161", "Банкира приговаривают к пожизненному сроку в тюрьме Шоушенк, где он находит друга и не теряет надежды среди жестокости и коррупции."),
    ("f-37", "tt0119217", "Уборщик с гениальными способностями к математике работает с психотерапевтом, который помогает ему разобраться в себе и выбрать путь."),
    ("f-38", "tt0118767", "Демобилизованный солдат приезжает в Петербург к старшему брату и втягивается в криминальный мир, следуя собственному кодексу чести."),
    ("f-39", "tt0130827", "У Лолы есть всего 20 минут, чтобы найти 100 000 марок и спасти своего парня, и история трижды разыгрывается по-разному."),
    ("f-40", "tt0457430", "Франкистская Испания, 1944 год. Девочка встречает фавна, который называет её принцессой и даёт три опасных задания."),
]

KZ_EXTRA = [
    ("kz-06", "tt8305116", "Айка", "Молодая мигрантка из Киргизии в заснеженной Москве сразу после родов бросает ребёнка и бьётся за выживание, долги и работу."),
    ("kz-07", "tt0436854", "Тюльпан", "Вернувшийся с флота Аса живёт в юрте у родни в казахской степи и мечтает стать чабаном, но для этого ему надо жениться на единственной невесте в округе — Тюльпан."),
    ("kz-08", "tt4470016", "Дорога к матери", "История нескольких поколений казахской семьи с 1930-х годов до наших дней: голод, война и разлука на фоне ключевых событий истории Казахстана."),
    ("kz-09", "tt2385101", "Уроки гармонии", "Одинокий подросток Аслан в новой сельской школе становится жертвой травли и готовит месть школьному заводиле Болату."),
    ("kz-10", "tt0416044", "Монгол", "История ранней жизни Чингисхана: от раба и изгнанника до правителя, который объединил монгольские племена."),
]

GENRES = {
    "Action": "боевик", "Adventure": "приключения", "Animation": "мультфильм",
    "Biography": "биография", "Comedy": "комедия", "Crime": "криминал",
    "Drama": "драма", "Family": "семейный", "Fantasy": "фэнтези",
    "History": "исторический", "Horror": "ужасы", "Music": "музыка",
    "Mystery": "детектив", "Romance": "мелодрама", "Sci-Fi": "фантастика",
    "Thriller": "триллер", "War": "военный",
}
LANGUAGES = {
    "English": "английский", "Russian": "русский", "Kazakh": "казахский",
    "French": "французский", "German": "немецкий", "Italian": "итальянский",
    "Spanish": "испанский", "Japanese": "японский", "Korean": "корейский",
    "Mandarin": "китайский", "Cantonese": "кантонский", "Hebrew": "иврит",
    "Polish": "польский", "Latin": "латынь", "Swahili": "суахили",
    "American Sign Language": "американский жестовый",
    "Kyrgyz": "киргизский", "Turkish": "турецкий", "Mongolian": "монгольский",
    "Arabic": "арабский", "Persian": "персидский",
}
COUNTRIES = {
    "United States": "США", "United Kingdom": "Великобритания",
    "Canada": "Канада", "Hungary": "Венгрия", "Jordan": "Иордания",
    "Japan": "Япония", "Germany": "Германия", "France": "Франция",
    "Mexico": "Мексика", "South Korea": "Южная Корея", "Malta": "Мальта",
    "Morocco": "Марокко", "India": "Индия", "Spain": "Испания",
    "Australia": "Австралия", "Hong Kong": "Гонконг", "Austria": "Австрия",
    "Russia": "Россия", "Poland": "Польша", "China": "Китай",
    "Kazakhstan": "Казахстан", "Switzerland": "Швейцария", "Italy": "Италия",
    "Belarus": "Беларусь", "Mongolia": "Монголия",
}


def split(value):
    if not value or value == "N/A":
        return []
    return [x.strip() for x in value.split(",") if x.strip()]


def translate(values, table, kind, imdb):
    unknown = [v for v in values if v not in table]
    if unknown:
        raise ValueError(f"{imdb}: no Russian name for {kind} {unknown}")
    result = []
    for v in values:
        if table[v] not in result:
            result.append(table[v])
    return result


def minutes(runtime, imdb):
    match = re.fullmatch(r"(\d+) min", runtime or "")
    if not match:
        raise ValueError(f"{imdb}: bad runtime {runtime!r}")
    return int(match.group(1))


def fetch_omdb(imdb, key, http):
    data = http.get("https://www.omdbapi.com/",
                    params={"i": imdb, "apikey": key}).json()
    if data.get("Response") != "True":
        raise ValueError(f"{imdb}: OMDb error {data.get('Error')}")
    return data


def fetch_wikidata(imdb_ids, http):
    values = " ".join(f'"{i}"' for i in imdb_ids)
    query = f"""
    SELECT ?imdb ?item (MIN(YEAR(?date)) AS ?year) (SAMPLE(?ru) AS ?label)
    WHERE {{
      VALUES ?imdb {{ {values} }}
      ?item wdt:P345 ?imdb .
      OPTIONAL {{ ?item wdt:P577 ?date }}
      OPTIONAL {{ ?item rdfs:label ?ru FILTER(LANG(?ru) = "ru") }}
    }} GROUP BY ?imdb ?item"""
    data = http.get("https://query.wikidata.org/sparql",
                    params={"query": query, "format": "json"},
                    headers={"User-Agent": USER_AGENT}).json()
    result = {}
    for row in data["results"]["bindings"]:
        result[row["imdb"]["value"]] = {
            "item": row["item"]["value"],
            "year": int(row["year"]["value"]) if "year" in row else None,
            "label": row.get("label", {}).get("value"),
        }
    return result


def build_record(fid, imdb, description, omdb, wiki, title_ru=None):
    year_omdb = int(re.match(r"\d{4}", omdb["Year"]).group())
    year = wiki.get("year") if wiki else None
    if year is None:
        year = year_omdb
    elif year != year_omdb:
        print(f"  year {omdb['Title']}: Wikidata {year}, OMDb {year_omdb} "
              f"-> {year}")
    record = {
        "id": fid,
        "title": title_ru or (wiki or {}).get("label") or omdb["Title"],
        "original_title": omdb["Title"],
        "year": year,
        "minutes": minutes(omdb["Runtime"], imdb),
        "genres": translate(split(omdb["Genre"]), GENRES, "genre", imdb),
        "countries": translate(split(omdb["Country"]), COUNTRIES, "country",
                               imdb),
        "languages": translate(split(omdb["Language"]), LANGUAGES, "language",
                               imdb),
        "description": description,
        "source": f"https://www.imdb.com/title/{imdb}/",
        "source_note": "OMDb API (runtime, genres, countries, languages); "
                       + (f"Wikidata {wiki['item']} (year, Russian title)"
                          if wiki else "OMDb (year)"),
    }
    return record


def validate(films):
    required = {"id": str, "title": str, "year": int, "minutes": int,
                "genres": list, "countries": list, "languages": list,
                "description": str, "source": str}
    for film in films:
        for field, kind in required.items():
            value = film.get(field)
            if not isinstance(value, kind) or not value:
                raise ValueError(f"{film.get('id')}: bad field {field}")
        if not 1900 <= film["year"] <= 2030 or not 30 <= film["minutes"] <= 300:
            raise ValueError(f"{film['id']}: implausible year or minutes")
    ids = [f["id"] for f in films]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate ids")
    kz = [f for f in films if "Казахстан" in f["countries"]]
    if len(films) != 50 or len(kz) != 10:
        raise ValueError(f"expected 50 films / 10 Kazakhstani, got "
                         f"{len(films)} / {len(kz)}")


def main():
    load_dotenv(ROOT / ".env")
    key = os.environ.get("OMDB_API_KEY")
    if not key:
        sys.exit("OMDB_API_KEY is not set (see .env.example)")
    example = KZ_EXAMPLE if KZ_EXAMPLE.exists() else KZ_EXAMPLE_FALLBACK
    kz_examples = json.loads(example.read_text(encoding="utf-8"))
    imdb_ids = [x[1] for x in INTERNATIONAL] + [x[1] for x in KZ_EXTRA]
    with httpx.Client(timeout=60) as http:
        wiki = fetch_wikidata(imdb_ids, http)
        films = []
        for fid, imdb, description in INTERNATIONAL:
            films.append(build_record(fid, imdb, description,
                                      fetch_omdb(imdb, key, http),
                                      wiki.get(imdb)))
        for film in kz_examples:
            films.append({**film, "source_note": "course example "
                          "films_kz_example.json, data kept as given"})
        for fid, imdb, title_ru, description in KZ_EXTRA:
            films.append(build_record(fid, imdb, description,
                                      fetch_omdb(imdb, key, http),
                                      wiki.get(imdb), title_ru))
    validate(films)
    OUT.write_text(json.dumps(films, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print(f"saved {len(films)} films to {OUT.name}")


if __name__ == "__main__":
    main()
