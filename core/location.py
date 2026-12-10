import os

_DEFAULT = (33.68, 73.05, "Islamabad")


def weather_location() -> tuple[float, float, str]:
    """(latitude, longitude, city) for weather: set in .env, so the user's location stays out of the repo."""
    import config.providers  # noqa: F401  # loads .env

    try:
        lat = float(os.environ["FRIDAY_LATITUDE"])
        lon = float(os.environ["FRIDAY_LONGITUDE"])
    except (KeyError, ValueError):
        return _DEFAULT
    return lat, lon, os.environ.get("FRIDAY_CITY", "your area")
