# tools.py
import requests
import json
import logging
from datetime import datetime, timedelta
from flask import current_app
import config
from models import db, Place, SearchCache

# --- API Config ---
IP_API_URL = "http://ip-api.com/json/"

def get_ip_location_info(ip_address: str = None) -> str:
    url = f"{IP_API_URL}{ip_address}?lang=zh-CN" if ip_address else f"{IP_API_URL}?lang=zh-CN"
    try:
        resp = requests.get(url, timeout=5)
        return json.dumps(resp.json(), ensure_ascii=False)
    except Exception as e:
        return f"IP query error: {e}"

def get_current_weather(city: str) -> str:
    """Get weather for a city."""
    if not config.WEATHERSTACK_ACCESS_KEY: return "Err: No Weather Key"
    try:
        url = f"{config.WEATHERSTACK_API_URL}current?access_key={config.WEATHERSTACK_ACCESS_KEY}&query={city}&units=m"
        data = requests.get(url, timeout=5).json()
        if 'error' in data: return f"Weather query failed: {data['error']['info']}"
        return json.dumps({
            "city": data['location']['name'],
            "temp": f"{data['current']['temperature']}C",
            "desc": data['current']['weather_descriptions'][0]
        }, ensure_ascii=False)
    except Exception as e: return f"Weather API error: {e}"

def get_coordinates_for_city(city: str) -> str:
    """Get lat/lng coordinates for a city name."""
    if not config.GOOGLE_MAPS_API_KEY: return "Err: No Google Key"
    try:
        url = "https://maps.googleapis.com/maps/api/geocode/json"
        data = requests.get(url, params={"address": city, "key": config.GOOGLE_MAPS_API_KEY}, timeout=5).json()
        if not data.get("results"): return "City coordinates not found"
        loc = data["results"][0]["geometry"]["location"]
        return json.dumps({"location": f"{loc['lat']},{loc['lng']}"})
    except Exception as e: return f"Geocode error: {e}"

def normalize_key(text: str):
    """Normalize string for cache key comparison"""
    return text.strip().lower() if text else ""

def save_places_to_db(places_data_list):
    """
    Database Core Data Import
    Clean raw data from API and force sync to database Place table.
    Return list of inserted/updated place_ids
    """
    if not current_app:
        print("!!! [DB Error] No Flask App Context")
        return []

    print(f"--- [DB Sync] Syncing {len(places_data_list)} places to database... ---")
    saved_ids = []

    try:
        for p in places_data_list:
            pid = p.get('google_place_id')
            if not pid: continue

            existing_place = Place.query.filter_by(google_place_id=pid).first()
            coords_str = json.dumps(p.get('coordinates')) if isinstance(p.get('coordinates'), dict) else p.get('coordinates')

            if not existing_place:
                new_place = Place(
                    google_place_id=pid,
                    name=p.get('name'),
                    address=p.get('address'),
                    rating=p.get('rating'),
                    business_status=p.get('business_status'),
                    is_open_now=p.get('is_open_now'),
                    opening_hours=p.get('opening_hours_weekday'),
                    phone=p.get('phone'),
                    website=p.get('website'),
                    price_level=p.get('price_level'),
                    coordinates=coords_str,
                    photo_reference=p.get('photo_reference'),
                    review_list=p.get('review_list'),
                    cached_at=datetime.utcnow()
                )
                db.session.add(new_place)
                db.session.flush()  # Get ID
                saved_ids.append(new_place.id)
            else:
                existing_place.cached_at = datetime.utcnow()
                # Update fields that may change
                existing_place.rating = p.get('rating')
                existing_place.is_open_now = p.get('is_open_now')
                saved_ids.append(existing_place.id)

        db.session.commit()
        print(f"✅ [DB Sync] Complete: Saved {len(saved_ids)} places.")
        return saved_ids

    except Exception as e:
        db.session.rollback()
        print(f"❌ [DB Error] Import failed: {str(e)}")
        return []

def fetch_places_from_api(query: str, location: str, radius: int = 5000):
    """
    Pure API Call
    Get data from Google Places API without any cache checking
    Return: Cleaned place data list
    """
    print(f"--- [External API] Calling Google Places API... ---")
    
    if not config.GOOGLE_MAPS_API_KEY:
        return []

    url = "https://places.googleapis.com/v1/places:searchText"
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": config.GOOGLE_MAPS_API_KEY,
        "X-Goog-Fieldmask": "places.id,places.displayName,places.formattedAddress,places.rating,places.priceLevel,places.location,places.businessStatus,places.regularOpeningHours,places.nationalPhoneNumber,places.websiteUri,places.photos,places.reviews"
    }
    
    payload = {"textQuery": query, "languageCode": "zh-CN", "maxResultCount": 10}
    if "," in location:
        try:
            lat, lng = map(float, location.split(','))
            payload["locationBias"] = {"circle": {"center": {"latitude": lat, "longitude": lng}, "radius": radius}}
        except: pass

    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=10)
        data = resp.json()
        places_raw = data.get("places", [])

        if not places_raw:
            return []

        # Clean data
        cleaned_list = []
        for p in places_raw:
            photo = p.get("photos")[0].get("name") if p.get("photos") else None
            reviews = [r.get("text", {}).get("text", "") for r in p.get("reviews", [])[:3]]
            
            place_obj = {
                "google_place_id": p.get("id"),
                "name": p.get("displayName", {}).get("text"),
                "address": p.get("formattedAddress"),
                "rating": p.get("rating"),
                "business_status": p.get("businessStatus"),
                "is_open_now": p.get("regularOpeningHours", {}).get("openNow"),
                "opening_hours_weekday": p.get("regularOpeningHours", {}).get("weekdayDescriptions"),
                "phone": p.get("nationalPhoneNumber"),
                "website": p.get("websiteUri"),
                "price_level": p.get("priceLevel"),
                "coordinates": p.get("location"),
                "photo_reference": photo,
                "review_list": reviews
            }
            cleaned_list.append(place_obj)

        return cleaned_list

    except Exception as e:
        print(f"❌ [API Error] {str(e)}")
        return []

def query_places_from_db(place_ids: list = None, query_hint: str = None, location: str = None) -> str:
    """
    New: Query places from database
    - If place_ids provided, query directly by ID
    - If query_hint and location provided, do fuzzy match
    Return: JSON string for AI filtering
    """
    try:
        if place_ids:
            places = Place.query.filter(Place.id.in_(place_ids)).all()
        elif query_hint:
            # Fuzzy search (simple version, can be optimized to full-text search)
            places = Place.query.filter(
                db.or_(
                    Place.name.ilike(f"%{query_hint}%"),
                    Place.address.ilike(f"%{query_hint}%")
                )
            ).limit(20).all()
        else:
            return json.dumps({"message": "Need to provide place_ids or query_hint"})

        if not places:
            return json.dumps({"message": "No matching places found in database"})

        # Convert to JSON
        result = []
        for place in places:
            result.append({
                "id": place.id,
                "google_place_id": place.google_place_id,
                "name": place.name,
                "address": place.address,
                "rating": place.rating,
                "business_status": place.business_status,
                "is_open_now": place.is_open_now,
                "opening_hours_weekday": place.opening_hours,
                "phone": place.phone,
                "website": place.website,
                "price_level": place.price_level,
                "coordinates": place.coordinates,
                "photo_reference": place.photo_reference,
                "review_list": place.review_list,
                "cached_at": place.cached_at.isoformat() if place.cached_at else None
            })

        return json.dumps(result, ensure_ascii=False)

    except Exception as e:
        return json.dumps({"error": f"Database query failed: {str(e)}"})

def search_nearby_places(query: str, location: str, radius: int = 5000) -> str:
    """
    New Logic - Phased Processing
    Phase 1: Call API to get data
    Phase 2: Store in database
    Phase 3: Return "data stored" signal + place_ids
    (AI receives signal, then calls query_places_from_db for filtering)
    """
    clean_query = normalize_key(query)
    clean_location = normalize_key(location)

    if "," in clean_location:
        try:
            lat, lng = map(float, clean_location.split(','))
            clean_location = f"{round(lat, 2)},{round(lng, 2)}"
        except: pass

    print(f"--- [Tool: Search] Request: Q='{clean_query}', Loc='{clean_location}' ---")

    # Phase 1: Get API data
    places_data = fetch_places_from_api(query, location, radius)

    if not places_data:
        return json.dumps({"message": "No places found, try different keywords"})

    # Phase 2: Store in database
    saved_ids = save_places_to_db(places_data)

    if not saved_ids:
        return json.dumps({"error": "Data storage failed"})

    # Phase 3: Return signal to AI, let it call query_places_from_db
    return json.dumps({
        "status": "data_stored",
        "message": f"Found {len(saved_ids)} places and stored in database",
        "place_ids": saved_ids,
        "hint": "Use query_places_from_db tool to get detailed info from database and filter places best matching user needs"
    }, ensure_ascii=False)