"""Budget-aware food search with the Google Maps Places API (New).

With GOOGLE_MAPS_API_KEY: Text Search near the student's saved location (or the campus), restricted to
inexpensive price levels where Google provides them. Only fields returned by Google are shown: names, addresses,
ratings and price levels are never invented.
Without a key: returns a Google Maps search link, so the feature still works for local testing.
"""
from urllib.parse import quote_plus

import requests

from app import config

FIELD_MASK = "places.id,places.displayName,places.formattedAddress,places.rating,places.userRatingCount,places.priceLevel,places.googleMapsUri,places.location"


def maps_link(query):
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}"


def search_places(query, lat=None, lng=None, cheap_only=True, limit=6, radius_m=2500):
    """Return {'places': [...], 'link': url, 'source': 'google_places'|'link'|'error', 'error': str|None}."""
    result = {"query": query, "link": maps_link(query), "places": [], "source": "link", "error": None}
    if not config.GOOGLE_MAPS_API_KEY:
        return result
    body = {"textQuery": query, "pageSize": limit}
    if cheap_only:
        body["priceLevels"] = ["PRICE_LEVEL_INEXPENSIVE", "PRICE_LEVEL_FREE"]
    if lat is not None and lng is not None:
        body["locationBias"] = {"circle": {"center": {"latitude": lat, "longitude": lng}, "radius": radius_m}}
    try:
        r = requests.post("https://places.googleapis.com/v1/places:searchText",
                          headers={"X-Goog-Api-Key": config.GOOGLE_MAPS_API_KEY, "X-Goog-FieldMask": FIELD_MASK, "Content-Type": "application/json"},
                          json=body, timeout=10)
        if not r.ok:
            result.update(source="error", error=f"Places API returned {r.status_code}")
            return result
        for p in r.json().get("places", [])[:limit]:
            loc = p.get("location") or {}
            result["places"].append({
                "place_id": p.get("id"), "name": (p.get("displayName") or {}).get("text"), "address": p.get("formattedAddress"),
                "rating": p.get("rating"), "rating_count": p.get("userRatingCount"),
                "price_level": (p.get("priceLevel") or "").replace("PRICE_LEVEL_", "").title() or None,
                "url": p.get("googleMapsUri"), "lat": loc.get("latitude"), "lng": loc.get("longitude"),
            })
        result["source"] = "google_places"
    except requests.RequestException as e:
        result.update(source="error", error=str(e))
    return result


def find_cheap_food(budget_per_meal, area=None, lat=None, lng=None, limit=4):
    area = area or config.CAMPUS_NAME
    return search_places(f"makan murah near {area}", lat, lng, True, limit)
