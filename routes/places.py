# routes/places.py

from flask import Blueprint, request, jsonify
from models import db, Place
from sqlalchemy import or_
import json
import re
import requests  # ✅ 新增：用于调用 Google API
import os
from datetime import datetime

# ✅ Fix: Use empty url_prefix, routes contain complete path
# This ensures routes are correct regardless of how they are registered in app.py
places_bp = Blueprint('places', __name__, url_prefix='/api/places')

# ============================================
# Google Places API configuration
# ============================================
GOOGLE_API_KEY = os.getenv('AIzaSyBtwosPLRjd7k1ztaAwTEVIIgIus3CMMvw', '')  # Read from environment variable
GOOGLE_PLACES_TEXT_SEARCH_URL = "https://maps.googleapis.com/maps/api/place/textsearch/json"
GOOGLE_PLACES_DETAILS_URL = "https://maps.googleapis.com/maps/api/place/details/json"


# ============================================
# Google API integration functions
# ============================================
def fetch_and_save_google_place(place_name: str) -> Place:
    """
    Fetch place information from Google Places API and save to database

    Args:
        place_name: Place name

    Returns:
        Place: Saved Place object
        None: If fetch failed
    """
    if not GOOGLE_API_KEY:
        print("❌ [Google API] API Key not configured")
        return None

    try:
        print(f"🌐 [Google API] Starting search: {place_name}")
        
        # ===============================================
        # 1. Use Text Search API to search for place
        # ===============================================
        search_params = {
            'query': place_name,
            'key': GOOGLE_API_KEY,
            'language': 'zh-CN',  # Chinese preferred
        }

        search_response = requests.get(GOOGLE_PLACES_TEXT_SEARCH_URL, params=search_params, timeout=10)
        search_data = search_response.json()

        if search_data.get('status') != 'OK' or not search_data.get('results'):
            print(f"⚠️ [Google API] No results found: {search_data.get('status')}")
            return None

        # Take first result
        place_data = search_data['results'][0]
        google_place_id = place_data.get('place_id')

        print(f"✅ [Google API] Found place: {place_data.get('name')} (ID: {google_place_id})")
        
        # ===============================================
        # 2. Use Place Details API to get detailed information
        # ===============================================
        details_params = {
            'place_id': google_place_id,
            'key': GOOGLE_API_KEY,
            'language': 'zh-CN',
            'fields': 'place_id,name,formatted_address,rating,opening_hours,formatted_phone_number,website,price_level,geometry,photos,reviews,business_status'
        }

        details_response = requests.get(GOOGLE_PLACES_DETAILS_URL, params=details_params, timeout=10)
        details_data = details_response.json()

        if details_data.get('status') != 'OK':
            print(f"⚠️ [Google API] Failed to get details: {details_data.get('status')}")
            # Even if details fail, try to save basic information
            details_result = place_data
        else:
            details_result = details_data.get('result', {})
        
        # ===============================================
        # 3. Check if place already exists in database
        # ===============================================
        existing_place = Place.query.filter_by(google_place_id=google_place_id).first()

        if existing_place:
            print(f"ℹ️ [Google API] Place already exists in database, updating cache")
            place = existing_place
        else:
            print(f"💾 [Google API] Creating new place record")
            place = Place(google_place_id=google_place_id)
            db.session.add(place)
        
        # ===============================================
        # 4. Populate/update data
        # ===============================================
        place.name = details_result.get('name')
        place.address = details_result.get('formatted_address')
        place.rating = details_result.get('rating')
        place.business_status = details_result.get('business_status', 'OPERATIONAL')

        # Business hours
        opening_hours_data = details_result.get('opening_hours', {})
        place.is_open_now = opening_hours_data.get('open_now')
        place.opening_hours = json.dumps(opening_hours_data.get('weekday_text', []))

        # Contact information
        place.phone = details_result.get('formatted_phone_number')
        place.website = details_result.get('website')

        # Price level
        price_level = details_result.get('price_level')
        if price_level is not None:
            place.price_level = '$' * price_level if price_level > 0 else 'Free'

        # Coordinates
        geometry = details_result.get('geometry', {})
        location = geometry.get('location', {})
        if location:
            place.coordinates = json.dumps({
                'lat': location.get('lat'),
                'lng': location.get('lng')
            })

        # Photos (take first one)
        photos = details_result.get('photos', [])
        if photos and len(photos) > 0:
            place.photo_reference = photos[0].get('photo_reference')

        # Reviews (take first 5)
        reviews = details_result.get('reviews', [])
        if reviews:
            simplified_reviews = []
            for review in reviews[:5]:
                simplified_reviews.append({
                    'author': review.get('author_name'),
                    'rating': review.get('rating'),
                    'text': review.get('text', '')[:200],  # Only save first 200 chars
                    'time': review.get('relative_time_description')
                })
            place.review_list = json.dumps(simplified_reviews)

        # Update cache time
        place.cached_at = datetime.utcnow()

        # ===============================================
        # 5. Save to database
        # ===============================================
        db.session.commit()
        print(f"✅ [Google API] Place saved: {place.name} (DB ID: {place.id})")
        
        return place
        
    except requests.RequestException as e:
        print(f"❌ [Google API] Network request failed: {str(e)}")
        return None
    except Exception as e:
        print(f"❌ [Google API] Processing failed: {str(e)}")
        import traceback
        traceback.print_exc()
        db.session.rollback()
        return None


@places_bp.route('/search', methods=['GET'])
def search_places():
    """
    Intelligent search: Solves the issue of "search term longer than database name" causing match failures
    """
    try:
        raw_name = request.args.get('name', '').strip()
        limit = request.args.get('limit', 5, type=int)

        print(f"🔍 [Search Start] Raw input: '{raw_name}'")

        if not raw_name:
            return jsonify({'error': 'Place name cannot be empty'}), 400

        # ===============================================
        # 1. Keyword cleaning and generation strategy
        # ===============================================
        search_candidates = []

        # Strategy A: Original search (most accurate)
        search_candidates.append(raw_name)

        # Strategy B: Remove parentheses (for AI-generated "Name (Description)" format)
        # Input: "Dutch Square (Red Square) Melaka" -> Output: "Dutch Square Melaka"
        clean_name = re.sub(r'\s*\(.*?\)', '', raw_name).strip()
        if clean_name != raw_name:
            search_candidates.append(clean_name)

        # Strategy C: Extract core words (solve "xxx Melaka" can't find "xxx" problem)
        # Input: "Dutch Square Melaka" -> Extract first two words -> "Dutch Square"
        # This step is crucial! It allows long search terms to match short database names
        words = clean_name.split()
        if len(words) >= 2:
            core_name = " ".join(words[:2])  # Take first two words
            search_candidates.append(core_name)

        if len(words) >= 1:
            first_word = words[0]  # Desperate mode: search only first word (e.g. "Dutch")
            search_candidates.append(first_word)

        # Remove duplicates and maintain order
        search_candidates = list(dict.fromkeys(search_candidates))
        print(f"💡 [Search Strategy] Will try the following keywords: {search_candidates}")

        # ===============================================
        # 2. Loop through search attempts
        # ===============================================
        places = []

        for term in search_candidates:
            # Prevent search term too short causing full database match (e.g. searching only "A")
            if len(term) < 2:
                continue

            print(f"   👉 Trying to match: '{term}' ...")

            query = Place.query.filter(
                or_(
                    Place.name.ilike(f'%{term}%'),      # Name contains keyword
                    Place.address.ilike(f'%{term}%')    # Address contains keyword
                )
            ).limit(limit)

            found = query.all()

            if found:
                print(f"   ✅ Match successful! Found {len(found)} results (keyword: '{term}')")
                places = found
                break  # Found, stop and don't try more fuzzy terms

        # ===============================================
        # 3. Google API Fallback (if local search found nothing)
        # ===============================================
        if not places:
            print(f"⚠️ [Local Fail] No matches in local database, trying Google API...")

            # ✅ Call Google API to fetch place
            new_place = fetch_and_save_google_place(clean_name)

            if new_place:
                places = [new_place]
                print(f"   ✅ [Google Success] Successfully fetched and saved from Google")
            else:
                print(f"   ❌ [Google Fail] Google API also found nothing")

        # ===============================================
        # 4. Return results
        # ===============================================
        if not places:
            print(f"❌ [Final Fail] Completely not found: {raw_name}")
            return jsonify({'message': 'No matching places found', 'results': []}), 404

        results = [_place_to_dict(place) for place in places]
        return jsonify(results), 200
    
    except Exception as e:
        print(f"❌ [System Error] {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500

@places_bp.route('/<int:place_id>', methods=['GET'])
def get_place_by_id(place_id):
    """
    Get detailed information of a single place by ID

    Complete path: GET /api/places/<place_id>

    Path Parameters:
    - place_id: Database ID of place

    Returns:
    - JSON object containing place details
    """
    try:
        print(f"🔍 [Places API] Getting place ID: {place_id}")

        place = Place.query.get(place_id)

        if not place:
            return jsonify({'error': 'Place does not exist'}), 404

        result = _place_to_dict(place)

        print(f"✅ [Places API] Successfully returned place: {place.name}")
        return jsonify(result), 200

    except Exception as e:
        print(f"❌ [Places API Error] {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': f'查询失败: {str(e)}'}), 500


@places_bp.route('/batch', methods=['POST'])
def get_places_batch():
    """
    Batch fetch detailed information for multiple places

    Complete path: POST /api/places/batch

    Request Body:
    {
        "place_names": ["Petronas Twin Towers", "Batu Caves", ...]
    }

    Returns:
    - JSON array containing all found places
    """
    try:
        data = request.json
        place_names = data.get('place_names', [])

        print(f"🔍 [Places API] Batch querying {len(place_names)} places")

        if not place_names or not isinstance(place_names, list):
            return jsonify({'error': 'Please provide array of place names'}), 400

        # Batch query
        places = Place.query.filter(Place.name.in_(place_names)).all()

        print(f"✅ [Places API] Found {len(places)} matching results")

        if not places:
            return jsonify({'message': 'No matching places found', 'results': []}), 404

        # Convert to JSON
        results = [_place_to_dict(place) for place in places]

        return jsonify({
            'total': len(results),
            'results': results
        }), 200

    except Exception as e:
        print(f"❌ [Places API Error] {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': f'查询失败: {str(e)}'}), 500


@places_bp.route('/nearby', methods=['GET'])
def get_nearby_places():
    """
    Get nearby places (simplified version based on existing database data)

    Complete path: GET /api/places/nearby?lat=xxx&lng=xxx

    Query Parameters:
    - lat: Latitude
    - lng: Longitude
    - radius: Radius (kilometers, default 5)
    - limit: Return count (default 10)

    Note: This is a simplified version, true geographical search requires PostGIS or similar
    """
    try:
        lat = request.args.get('lat', type=float)
        lng = request.args.get('lng', type=float)
        limit = request.args.get('limit', 10, type=int)

        print(f"🔍 [Places API] Querying nearby places: ({lat}, {lng})")

        if lat is None or lng is None:
            return jsonify({'error': 'Please provide lat and lng parameters'}), 400

        # Simplified version: return most recently cached places (actual implementation requires geographic calculation)
        places = Place.query.order_by(Place.cached_at.desc()).limit(limit).all()
        
        results = []
        for place in places:
            coordinates = place.coordinates
            if isinstance(coordinates, str):
                try:
                    coordinates = json.loads(coordinates)
                except:
                    coordinates = None
            
            results.append({
                'id': place.id,
                'name': place.name,
                'address': place.address,
                'rating': place.rating,
                'coordinates': coordinates,
                'photo_reference': place.photo_reference
            })
        
        return jsonify(results), 200
    
    except Exception as e:
        print(f"❌ [Places API Error] {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': f'查询失败: {str(e)}'}), 500


# ============================================
# Helper function: Convert Place model to dictionary
# ============================================
def _place_to_dict(place):
    """Safely convert Place object to dictionary, handle JSON fields"""
    # Safely parse coordinates
    coordinates = place.coordinates
    if isinstance(coordinates, str):
        try:
            coordinates = json.loads(coordinates)
        except:
            coordinates = None

    # Safely parse opening_hours
    opening_hours = place.opening_hours
    if isinstance(opening_hours, str):
        try:
            opening_hours = json.loads(opening_hours)
        except:
            opening_hours = []

    # Safely parse review_list
    review_list = place.review_list
    if isinstance(review_list, str):
        try:
            review_list = json.loads(review_list)
        except:
            review_list = []
    
    return {
        'id': place.id,
        'google_place_id': place.google_place_id,
        'name': place.name,
        'address': place.address,
        'rating': place.rating,
        'business_status': place.business_status,
        'is_open_now': place.is_open_now,
        'opening_hours': opening_hours,
        'phone': place.phone,
        'website': place.website,
        'price_level': place.price_level,
        'coordinates': coordinates,
        'photo_reference': place.photo_reference,
        'review_list': review_list,
        'cached_at': place.cached_at.isoformat() if place.cached_at else None
    }