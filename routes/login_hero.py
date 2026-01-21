# routes/login_hero.py
from flask import Blueprint, jsonify, request
from flask_login import login_required, current_user
from models import db, LoginHeroConfig, HeroImage, Place
from functools import wraps

login_hero_bp = Blueprint('login_hero', __name__)

# Permission check decorator
def admin_required(f):
    @wraps(f)
    @login_required
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role not in ['admin', 'super_admin', 'Admin', 'super_admin', 'Administrator']:
            return jsonify({'status': 'error', 'message': 'Admin access required'}), 403
        return f(*args, **kwargs)
    return decorated_function

# ==========================================
# Public interface: Get active Hero configuration (for frontend LoginView)
# ==========================================
@login_hero_bp.route('/api/login-hero/active', methods=['GET'])
def get_active_hero_config():
    """
    Get the currently active Hero configuration
    Returns complete configuration and parsed image data
    """
    try:
        config = LoginHeroConfig.query.filter_by(is_active=True).first()
        
        if not config:
            # Return default configuration
            return jsonify({
                'status': 'success',
                'config': {
                    'displayMode': 'single',
                    'transitionInterval': 5,
                    'autoPlay': True,
                    'imageSource': 'url',
                    'enableGradient': True,
                    'images': [{
                        'url': 'https://images.unsplash.com/photo-1469854523086-cc02fe5d8800?auto=format&fit=crop&q=80&w=2000',
                        'alt': 'Travel'
                    }],
                    'title': 'Plan your next great adventure in seconds.',
                    'subtitle': None,
                    'description': 'Join thousands of travelers using AI to craft the perfect itinerary, track expenses, and explore the world.'
                }
            })
        
        # Parse image data based on image_source
        images = []

        if config.image_source == 'url':
            # Use URL directly
            images = config.images_config

        elif config.image_source == 'database':
            # Get from HeroImage table (URLs already processed by to_dict())
            for img_config in config.images_config:
                image_id = img_config.get('image_id')
                hero_image = HeroImage.query.get(image_id)
                if hero_image and hero_image.is_active:
                    hero_dict = hero_image.to_dict()
                    images.append({
                        'url': hero_dict['imageUrl'],  # Processed URL (includes proxy)
                        'alt': hero_image.alt_text or hero_image.title
                    })

        elif config.image_source == 'places':
            # Get from Place table, use proxy URL
            for place_config in config.images_config:
                place_id = place_config.get('place_id')
                place = Place.query.get(place_id)
                if place and place.photo_reference:
                    # 🔥 Use proxy_image API
                    images.append({
                        'url': f'/proxy_image?ref={place.photo_reference}',
                        'alt': place.name
                    })
        
        return jsonify({
            'status': 'success',
            'config': {
                'displayMode': config.display_mode,
                'transitionInterval': config.transition_interval,
                'autoPlay': config.auto_play,
                'imageSource': config.image_source,
                'enableGradient': config.enable_gradient,
                'images': images,
                'title': config.title,
                'subtitle': config.subtitle,
                'description': config.description
            }
        })
        
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

# ==========================================
# Admin interface: Get all configurations
# ==========================================
@login_hero_bp.route('/api/admin/login-hero/configs', methods=['GET'])
@admin_required
def get_all_configs():
    """Get all Hero configurations"""
    try:
        configs = LoginHeroConfig.query.order_by(LoginHeroConfig.updated_at.desc()).all()
        return jsonify({
            'status': 'success',
            'configs': [config.to_dict() for config in configs]
        })
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

# ==========================================
# Admin interface: Create new configuration
# ==========================================
@login_hero_bp.route('/api/admin/login-hero/configs', methods=['POST'])
@admin_required
def create_config():
    """Create new Hero configuration"""
    try:
        data = request.get_json()

        # If setting to active, deactivate other configurations first
        if data.get('isActive', False):
            LoginHeroConfig.query.update({'is_active': False})
        
        config = LoginHeroConfig(
            display_mode=data.get('displayMode', 'single'),
            transition_interval=data.get('transitionInterval', 5),
            auto_play=data.get('autoPlay', True),
            image_source=data.get('imageSource', 'url'),
            images_config=data.get('imagesConfig', []),
            title=data.get('title'),
            subtitle=data.get('subtitle'),
            description=data.get('description'),
            enable_gradient=data.get('enableGradient', True),
            is_active=data.get('isActive', False),
            created_by=current_user.id
        )
        
        db.session.add(config)
        db.session.commit()
        
        return jsonify({
            'status': 'success',
            'message': 'Configuration created successfully',
            'config': config.to_dict()
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500

# ==========================================
# Admin interface: Update configuration
# ==========================================
@login_hero_bp.route('/api/admin/login-hero/configs/<int:config_id>', methods=['PUT'])
@admin_required
def update_config(config_id):
    """Update Hero configuration"""
    try:
        config = LoginHeroConfig.query.get_or_404(config_id)
        data = request.get_json()

        # If setting to active, deactivate other configurations first
        if data.get('isActive', False) and not config.is_active:
            LoginHeroConfig.query.filter(LoginHeroConfig.id != config_id).update({'is_active': False})

        # Update fields
        config.display_mode = data.get('displayMode', config.display_mode)
        config.transition_interval = data.get('transitionInterval', config.transition_interval)
        config.auto_play = data.get('autoPlay', config.auto_play)
        config.image_source = data.get('imageSource', config.image_source)
        config.images_config = data.get('imagesConfig', config.images_config)
        config.title = data.get('title', config.title)
        config.subtitle = data.get('subtitle', config.subtitle)
        config.description = data.get('description', config.description)
        config.enable_gradient = data.get('enableGradient', config.enable_gradient)
        config.is_active = data.get('isActive', config.is_active)
        
        db.session.commit()
        
        return jsonify({
            'status': 'success',
            'message': 'Configuration updated successfully',
            'config': config.to_dict()
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500

# ==========================================
# Admin interface: Delete configuration
# ==========================================
@login_hero_bp.route('/api/admin/login-hero/configs/<int:config_id>', methods=['DELETE'])
@admin_required
def delete_config(config_id):
    """Delete Hero configuration"""
    try:
        config = LoginHeroConfig.query.get_or_404(config_id)
        db.session.delete(config)
        db.session.commit()
        
        return jsonify({
            'status': 'success',
            'message': 'Configuration deleted successfully'
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500

# ==========================================
# Admin interface: Activate configuration
# ==========================================
@login_hero_bp.route('/api/admin/login-hero/configs/<int:config_id>/activate', methods=['POST'])
@admin_required
def activate_config(config_id):
    """Activate specified Hero configuration"""
    try:
        # Deactivate all configurations
        LoginHeroConfig.query.update({'is_active': False})

        # Activate specified configuration
        config = LoginHeroConfig.query.get_or_404(config_id)
        config.is_active = True
        
        db.session.commit()
        
        return jsonify({
            'status': 'success',
            'message': 'Configuration activated successfully',
            'config': config.to_dict()
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500

# ==========================================
# Admin interface: Get all Hero images (database storage)
# ==========================================
@login_hero_bp.route('/api/admin/login-hero/images', methods=['GET'])
@admin_required
def get_all_hero_images():
    """Get all Hero images"""
    try:
        images = HeroImage.query.order_by(HeroImage.sort_order, HeroImage.created_at.desc()).all()
        return jsonify({
            'status': 'success',
            'images': [img.to_dict() for img in images]
        })
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

# ==========================================
# Admin interface: Upload Hero image
# ==========================================
@login_hero_bp.route('/api/admin/login-hero/images/upload', methods=['POST'])
@admin_required
def upload_hero_image():
    """
    Upload image to server
    Image stored in /static/hero-images/ directory
    """
    try:
        # Check if file exists
        if 'file' not in request.files:
            return jsonify({
                'status': 'error',
                'message': 'No file provided'
            }), 400
        
        file = request.files['file']
        
        if file.filename == '':
            return jsonify({
                'status': 'error',
                'message': 'No file selected'
            }), 400
        
        # Validate file type
        allowed_extensions = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
        file_ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
        
        if file_ext not in allowed_extensions:
            return jsonify({
                'status': 'error',
                'message': f'Invalid file type. Allowed: {", ".join(allowed_extensions)}'
            }), 400
        
        # Generate unique filename
        import os
        import uuid
        from datetime import datetime
        
        filename = f"{uuid.uuid4().hex}_{int(datetime.now().timestamp())}.{file_ext}"
        
        # Ensure directory exists
        upload_dir = os.path.join('static', 'hero-images')
        os.makedirs(upload_dir, exist_ok=True)
        
        # Save file
        file_path = os.path.join(upload_dir, filename)
        file.save(file_path)
        
        # Generate access URL
        image_url = f'/static/hero-images/{filename}'
        
        # Get form data
        title = request.form.get('title', 'Uploaded Image')
        description = request.form.get('description', '')
        alt_text = request.form.get('altText', title)
        
        # Create database record
        image = HeroImage(
            title=title,
            description=description,
            image_type='url',  # Uploaded image is direct URL
            image_url=image_url,
            source='uploaded',
            alt_text=alt_text,
            sort_order=0,
            is_active=True,
            added_by=current_user.id
        )
        
        db.session.add(image)
        db.session.commit()
        
        return jsonify({
            'status': 'success',
            'message': 'Image uploaded successfully',
            'image': image.to_dict()
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500

# ==========================================
# Admin interface: Add image from Places to library
# ==========================================
@login_hero_bp.route('/api/admin/login-hero/images/from-place', methods=['POST'])
@admin_required
def add_image_from_place():
    """
    Add image from Places to Hero library
    """
    try:
        data = request.get_json()
        place_id = data.get('placeId')
        
        if not place_id:
            return jsonify({
                'status': 'error',
                'message': 'Place ID is required'
            }), 400
        
        place = Place.query.get_or_404(place_id)
        
        if not place.photo_reference:
            return jsonify({
                'status': 'error',
                'message': 'This place has no photo'
            }), 400
        
        # Create HeroImage record with type as proxy
        image = HeroImage(
            title=data.get('title') or place.name,
            description=data.get('description') or f'Image from {place.name}',
            image_type='proxy',  # 🔥 Need to go through proxy_image
            image_url=place.photo_reference,  # Store photo_reference
            source='places',
            source_place_id=place_id,
            alt_text=data.get('altText') or place.name,
            sort_order=data.get('sortOrder', 0),
            is_active=data.get('isActive', True),
            added_by=current_user.id
        )
        
        db.session.add(image)
        db.session.commit()
        
        return jsonify({
            'status': 'success',
            'message': 'Image added from place successfully',
            'image': image.to_dict()
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500

# ==========================================
# Admin interface: Update Hero image
# ==========================================
@login_hero_bp.route('/api/admin/login-hero/images/<int:image_id>', methods=['PUT'])
@admin_required
def update_hero_image(image_id):
    """Update Hero image"""
    try:
        image = HeroImage.query.get_or_404(image_id)
        data = request.get_json()

        # Update basic fields
        image.title = data.get('title', image.title)
        image.description = data.get('description', image.description)
        image.alt_text = data.get('altText', image.alt_text)
        image.sort_order = data.get('sortOrder', image.sort_order)
        image.is_active = data.get('isActive', image.is_active)
        
        # If URL is updated, need to determine type
        if 'imageUrl' in data:
            new_url = data['imageUrl']
            # Check if it's a proxy URL
            if 'places/' in new_url or 'photos/' in new_url:
                image.image_type = 'proxy'
            else:
                image.image_type = 'url'
            image.image_url = new_url
        
        db.session.commit()
        
        return jsonify({
            'status': 'success',
            'message': 'Image updated successfully',
            'image': image.to_dict()
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500

# ==========================================
# Admin interface: Delete Hero image
# ==========================================
@login_hero_bp.route('/api/admin/login-hero/images/<int:image_id>', methods=['DELETE'])
@admin_required
def delete_hero_image(image_id):
    """Delete Hero image"""
    try:
        image = HeroImage.query.get_or_404(image_id)
        db.session.delete(image)
        db.session.commit()
        
        return jsonify({
            'status': 'success',
            'message': 'Image deleted successfully'
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500

# ==========================================
# Admin interface: Get available Places (for selection)
# ==========================================
@login_hero_bp.route('/api/admin/login-hero/available-places', methods=['GET'])
@admin_required
def get_available_places():
    """Get Places available for Hero"""
    try:
        # Only return places with photos
        places = Place.query.filter(Place.photo_reference.isnot(None)).limit(100).all()
        return jsonify({
            'status': 'success',
            'places': [{
                'id': place.id,
                'name': place.name,
                'address': place.address,
                'photoUrl': place.photo_reference,
                'rating': place.rating
            } for place in places]
        })
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500