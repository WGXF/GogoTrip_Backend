from fileinput import filename
import os
from flask import Blueprint, request, jsonify, url_for, current_app

from werkzeug.utils import secure_filename
from models import db, User  # Import your User model and db
from flask_login import current_user, login_required # Assuming you use Flask-Login
from datetime import datetime

profile_bp = Blueprint('profile', __name__)

# Configure allowed image upload formats
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@profile_bp.route('/update-profile', methods=['PUT'])
@login_required  # Ensure only logged-in users can modify
def update_profile():
    try:
        user = User.query.get(current_user.id)
        if not user:
            return jsonify({'message': 'User not found'}), 404

        # 1. Update basic text information (Full Name)
        full_name = request.form.get('name') # Note: use request.form to get text
        if full_name:
            user.full_name = full_name

        # 🆕 2. Update Email Notifications Preference
        email_notifs = request.form.get('emailNotifications')
        if email_notifs is not None:
            # Handle string 'true'/'false' from FormData
            user.email_notifications = email_notifs.lower() == 'true' if isinstance(email_notifs, str) else bool(email_notifs)

        # 🆕 3. Update Language Preference (i18n)
        preferred_language = request.form.get('preferredLanguage')
        if preferred_language is not None:
            # Validate language code (only allow supported languages)
            supported_languages = ['en', 'zh', 'ms']
            if preferred_language in supported_languages:
                user.preferred_language = preferred_language

        # 3. Handle avatar upload
        if 'avatar' in request.files:
            file = request.files['avatar']
            
            if file and allowed_file(file.filename):
                # Ensure filename is safe
                file.seek(0, os.SEEK_END)
                file_length = file.tell()
                
                # Limit to 1MB (1 * 1024 * 1024 Bytes)
                if file_length > 1 * 1024 * 1024:
                    return jsonify({
                        'status': 'error',
                        'message': 'File size exceeds 1MB limit.'
                    }), 400
                
                # Important: After checking size, must reset pointer to beginning, otherwise saved file will be empty!
                file.seek(0)
                filename = secure_filename(file.filename)
                
                # To prevent filename conflicts, best to add user ID or timestamp
                # For example: avatar_123.jpg
                timestamp = int(datetime.now().timestamp())
                unique_filename = f"avatar_{user.id}_{timestamp}.{filename.rsplit('.', 1)[1].lower()}"
                
                upload_folder = os.path.join(current_app.root_path, 'static', 'uploads', 'avatars')
                os.makedirs(upload_folder, exist_ok=True)
                
                file_path = os.path.join(upload_folder, unique_filename)
                file.save(file_path)
                
                # Note: Did you add /api prefix here? If not, /static directly is also fine
                # Recommend using host uniformly, or just relative path
                user.avatar_url = f"/static/uploads/avatars/{unique_filename}"
        
        db.session.commit()

        return jsonify({
            'status': 'success',
            'message': 'Profile updated successfully',
            'user': user.to_dict()
        })

    except Exception as e:
        db.session.rollback()
        return jsonify({'message': str(e)}), 500