import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("API_KEY")
BASE_DIR = Path(__file__).resolve().parent
CACHE_FILE = BASE_DIR / "weather_cache.json"
CACHE_MAX_AGE_HOURS = 3
REQUEST_TIMEOUT = 10
MAX_RETRIES = 3
RETRY_DELAYS = (1, 2, 4)


class NetworkError(RuntimeError):
    pass


def _is_api_key_invalid(response: requests.Response) -> bool:
    return response.status_code == 401


def _print_api_error(response: requests.Response, not_found_message: str) -> None:
    if _is_api_key_invalid(response):
        print("Неверный API-ключ OpenWeatherMap. Проверьте значение API_KEY в файле .env")
    elif response.status_code == 404:
        print(not_found_message)
    elif response.status_code == 429:
        print("Сервис временно ограничил количество запросов (HTTP 429)")
    else:
        print(f"Не удалось получить данные: HTTP {response.status_code}")


def _normalize_city(city: str) -> str:
    return city.strip().casefold()


def _format_coordinates(latitude: float, longitude: float) -> str:
    return f"{latitude:.6f},{longitude:.6f}"


def _request_with_retries(url: str, params: dict, not_found_message: str) -> requests.Response | None:
    last_response = None

    for attempt, delay in enumerate(RETRY_DELAYS, start=1):
        try:
            response = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
        except requests.RequestException as exc:
            if attempt < MAX_RETRIES:
                print(f"Сетевая ошибка. Повтор через {delay} c...")
                time.sleep(delay)
                continue
            raise NetworkError("Не удалось подключиться к сервису") from exc

        if response.status_code == 429:
            last_response = response
            if attempt < MAX_RETRIES:
                print(f"Сервис ограничил количество запросов. Повтор через {delay} c...")
                time.sleep(delay)
                continue
            _print_api_error(response, not_found_message)
            return None

        if response.status_code == 200:
            return response

        last_response = response
        break

    if last_response is not None:
        _print_api_error(last_response, not_found_message)

    return None


def _load_cache() -> dict | None:
    if not CACHE_FILE.exists():
        return None

    try:
        with CACHE_FILE.open("r", encoding="utf-8") as file:
            return json.load(file)
    except (OSError, json.JSONDecodeError):
        return None


def _save_cache(
    request_type: str,
    query: str,
    city: str | None,
    latitude: float,
    longitude: float,
    weather_data: dict,
) -> None:
    payload = {
        "request_type": request_type,
        "query": query,
        "city": city,
        "lat": latitude,
        "lon": longitude,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "weather": weather_data,
    }

    try:
        with CACHE_FILE.open("w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
    except OSError:
        print("Не удалось сохранить кэш")


def _cache_is_fresh(cache: dict, max_age_hours: int = CACHE_MAX_AGE_HOURS) -> bool:
    fetched_at = cache.get("fetched_at")
    if not fetched_at:
        return False

    try:
        fetched_dt = datetime.fromisoformat(fetched_at)
    except ValueError:
        return False

    if fetched_dt.tzinfo is None:
        fetched_dt = fetched_dt.replace(tzinfo=timezone.utc)

    age = datetime.now(timezone.utc) - fetched_dt.astimezone(timezone.utc)
    return age.total_seconds() <= max_age_hours * 3600


def _cache_matches_city(cache: dict, city: str) -> bool:
    return cache.get("request_type") == "city" and _normalize_city(cache.get("query", "")) == _normalize_city(city)


def _cache_matches_coordinates(cache: dict, latitude: float, longitude: float) -> bool:
    return cache.get("request_type") == "coords" and cache.get("query") == _format_coordinates(latitude, longitude)


def _prompt_use_cache() -> bool:
    answer = input("Сеть недоступна. Показать данные из кэша? (y/n): ").strip().lower()
    return answer in {"y", "yes", "д", "да"}


def _print_weather(weather_data: dict, location_label: str) -> None:
    print(f"Погода в {location_label}: {weather_data['main']['temp']}°C, {weather_data['weather'][0]['description']}")


def _print_cached_weather(cache: dict) -> None:
    weather_data = cache["weather"]
    city = cache.get("city")
    lat = cache.get("lat")
    lon = cache.get("lon")
    fetched_at = cache.get("fetched_at", "неизвестно")

    if city:
        label = f"городе {city}"
    else:
        label = f"координатам {lat}, {lon}"

    print(f"Данные из кэша от {fetched_at}")
    _print_weather(weather_data, label)


def get_city_coordinates(city: str) -> tuple[float | None, float | None]:
    if not API_KEY:
        print("API_KEY не задан в файле .env")
        return None, None

    response = _request_with_retries(
        "http://api.openweathermap.org/geo/1.0/direct",
        {
            "q": city,
            "limit": 1,
            "appid": API_KEY,
            "lang": "ru",
        },
        "Не удалось найти город",
    )
    if response is None:
        return None, None

    data = response.json()
    if not data:
        print(f"Город не найден: {city}")
        return None, None

    return data[0]["lat"], data[0]["lon"]


def get_weather_by_coordinates(latitude: float, longitude: float) -> dict | None:
    if not API_KEY:
        print("API_KEY не задан в файле .env")
        return None

    response = _request_with_retries(
        "http://api.openweathermap.org/data/2.5/weather",
        {
            "lat": latitude,
            "lon": longitude,
            "appid": API_KEY,
            "units": "metric",
            "lang": "ru",
        },
        "Не удалось получить данные о погоде",
    )
    if response is None:
        return None

    return response.json()


def get_weather_by_city(city: str) -> dict | None:
    latitude, longitude = get_city_coordinates(city)
    if latitude is None or longitude is None:
        return None

    print(f"Получаем погоду в городе {city} по координатам {latitude}, {longitude}")
    weather_data = get_weather_by_coordinates(latitude, longitude)
    if weather_data is not None:
        _save_cache("city", _normalize_city(city), city, latitude, longitude, weather_data)
    return weather_data


def get_weather_by_user_coordinates(latitude: float, longitude: float) -> dict | None:
    print(f"Получаем погоду по координатам {latitude}, {longitude}")
    weather_data = get_weather_by_coordinates(latitude, longitude)
    if weather_data is not None:
        _save_cache("coords", _format_coordinates(latitude, longitude), None, latitude, longitude, weather_data)
    return weather_data


def _handle_network_failure_for_city(city: str) -> None:
    cache = _load_cache()
    if not cache:
        print("Кэш пуст, показать сохранённые данные невозможно")
        return

    if not _cache_matches_city(cache, city):
        print(f"В кэше нет данных по запросу: город {city}")
        return

    if not _cache_is_fresh(cache):
        print("Кэш есть, но данные старше 3 часов")
        return

    if _prompt_use_cache():
        _print_cached_weather(cache)


def _handle_network_failure_for_coordinates(latitude: float, longitude: float) -> None:
    cache = _load_cache()
    if not cache:
        print("Кэш пуст, показать сохранённые данные невозможно")
        return

    if not _cache_matches_coordinates(cache, latitude, longitude):
        print(f"В кэше нет данных по запросу: координаты {latitude}, {longitude}")
        return

    if not _cache_is_fresh(cache):
        print("Кэш есть, но данные старше 3 часов")
        return

    if _prompt_use_cache():
        _print_cached_weather(cache)


def _read_float(prompt: str) -> float | None:
    value = input(prompt).strip().replace(",", ".")
    try:
        return float(value)
    except ValueError:
        print("Введите корректное число")
        return None


def run_cli() -> None:
    while True:
        print("\nВыберите режим:")
        print("1 — по городу")
        print("2 — по координатам")
        print("0 — выход")

        choice = input("Ваш выбор: ").strip()

        if choice == "0":
            print("Выход из программы")
            return

        if choice == "1":
            city = input("Введите город: ").strip()
            if not city:
                print("Город не должен быть пустым")
                continue

            try:
                weather_data = get_weather_by_city(city)
            except NetworkError:
                print("Не удалось получить данные из-за сетевой ошибки")
                _handle_network_failure_for_city(city)
                continue

            if weather_data is not None:
                _print_weather(weather_data, f"городе {city}")
            continue

        if choice == "2":
            latitude = _read_float("Введите широту: ")
            if latitude is None:
                continue

            longitude = _read_float("Введите долготу: ")
            if longitude is None:
                continue

            try:
                weather_data = get_weather_by_user_coordinates(latitude, longitude)
            except NetworkError:
                print("Не удалось получить данные из-за сетевой ошибки")
                _handle_network_failure_for_coordinates(latitude, longitude)
                continue

            if weather_data is not None:
                _print_weather(weather_data, f"координатам {latitude}, {longitude}")
            continue

        print("Неизвестный пункт меню")


if __name__ == "__main__":
    try:
        run_cli()
    except KeyboardInterrupt:
        print("\nРабота программы прервана")
