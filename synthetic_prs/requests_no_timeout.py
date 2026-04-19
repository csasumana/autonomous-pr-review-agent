import requests


def fetch_profile(url: str):
    response = requests.get(url)
    return response.json()