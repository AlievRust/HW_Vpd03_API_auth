import os

import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("API_KEY")


def _print_api_error(response: requests.Response, not_found_message: str) -> None:
    if response.status_code == 401:
        print("Неверный API-ключ OpenWeatherMap. Проверьте значение API_KEY в файле .env")
    elif response.status_code == 404:
        print(not_found_message)
    else:
        print(f"Не удалось получить данные: HTTP {response.status_code}")


def get_current_weather(city: str = None, latitude: float = None, longitude: float = None) -> dict | None:
    if city is not None:
        latitude, longitude = get_city_coordinates(city)
        if latitude is None or longitude is None:
            return None

        print(f"Получаем погоду в городе {city} по координатам {latitude}, {longitude}")
        return get_weather_by_coordinates(latitude, longitude)

    if latitude is not None and longitude is not None:
        print(f"Получаем погоду по координатам {latitude}, {longitude}")
        return get_weather_by_coordinates(latitude, longitude)

    print("Не переданы параметры для получения погоды")
    return None


def get_weather_by_coordinates(latitude: float, longitude: float) -> dict | None:
    try:
        response = requests.get(
            "http://api.openweathermap.org/data/2.5/weather"
            f"?lat={latitude}&lon={longitude}&appid={API_KEY}&units=metric&lang=ru",
            timeout=10,
        )
    except requests.RequestException:
        print("Не удалось подключиться к сервису погоды")
        return None

    if response.status_code == 200:
        return response.json()

    _print_api_error(response, "Не удалось получить данные о погоде")
    return None


def get_city_coordinates(city: str) -> tuple:
    try:
        response = requests.get(
            "http://api.openweathermap.org/geo/1.0/direct"
            f"?q={city}&limit=1&appid={API_KEY}&units=metric&lang=ru",
            timeout=10,
        )
    except requests.RequestException:
        print("Не удалось подключиться к сервису геокодинга")
        return None, None

    if response.status_code == 200:
        data = response.json()
        if not data:
            print(f"Город не найден: {city}")
            return None, None

        return data[0]["lat"], data[0]["lon"]

    _print_api_error(response, "Не удалось найти город")
    return None, None


if __name__ == "__main__":
    try:
        city = input("Введите город для получения информации о погоде: ")
        data = get_current_weather(city)

        if data is not None:
            print(f"Погода в городе {city}: {data['main']['temp']}°C, {data['weather'][0]['description']}")
    except Exception:
        print("Произошла непредвиденная ошибка")
