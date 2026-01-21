from flask import Blueprint, request, jsonify, current_app
from flask_login import login_required, current_user
from sqlalchemy.sql import func
from werkzeug.utils import secure_filename
import os
from datetime import datetime
from models import db, Article  # Make sure to import the Article model

articles_bp = Blueprint('articles', __name__)

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# 1. Get article list API
@articles_bp.route('/list', methods=['GET'])
def get_articles():
    # Get all articles, sorted by time in descending order
    articles = Article.query.order_by(Article.created_at.desc()).all()
    return jsonify([article.to_dict() for article in articles])

# 2. Create article (with image upload) API
@articles_bp.route('/create', methods=['POST'])
@login_required
def create_article():
    try:
        # A. Get text data (using request.form)
        title = request.form.get('title')
        category = request.form.get('category')
        content = request.form.get('content')
        status = request.form.get('status', 'draft')

        if not title:
            return jsonify({'message': 'Title is required'}), 400

        image_url = None # Default to empty

        # B. Handle cover image (almost same logic as avatar upload)
        if 'coverImage' in request.files:
            file = request.files['coverImage']
            
            if file and allowed_file(file.filename):
                # Size limit (e.g. 2MB)
                file.seek(0, os.SEEK_END)
                if file.tell() > 2 * 1024 * 1024: 
                    return jsonify({'message': 'File too large'}), 400
                file.seek(0)

                filename = secure_filename(file.filename)
                timestamp = int(datetime.now().timestamp())
                # Added article prefix to naming here
                unique_filename = f"article_{timestamp}_{filename}"

                # Save to static/uploads/articles folder (remember to create this folder)
                upload_folder = os.path.join(current_app.root_path, 'static', 'uploads', 'articles')
                os.makedirs(upload_folder, exist_ok=True)
                
                file_path = os.path.join(upload_folder, unique_filename)
                file.save(file_path)

                # Path to save in database
                image_url = f"/static/uploads/articles/{unique_filename}"

        # C. Save to database
        new_article = Article(
            author_id=current_user.id,
            title=title,
            category=category,
            content=content,
            cover_image=image_url, # 存路径
            status=status
        )

        db.session.add(new_article)
        db.session.commit()

        return jsonify({
            'status': 'success', 
            'message': 'Article created successfully',
            'article': new_article.to_dict()
        })

    except Exception as e:
        db.session.rollback()
        return jsonify({'message': str(e)}), 500
    
@articles_bp.route('/public', methods=['GET'])
def get_public_articles():
    try:
        # Only query articles with status 'Published', sorted by time in descending order
        articles = Article.query \
        .filter(func.lower(Article.status) == 'published') \
        .order_by(Article.created_at.desc()) \
        .all()
        return jsonify([article.to_dict() for article in articles])
    except Exception as e:
        print(f"Error fetching public articles: {e}")
        return jsonify([]), 500
    
@articles_bp.route('/<int:id>', methods=['DELETE'])
@login_required
def delete_article(id):
    try:
        article = Article.query.get(id)
        if not article:
            return jsonify({'message': 'Article not found'}), 404
            
        # Optional: if you want to delete the corresponding image file, write os.remove logic here
        
        db.session.delete(article)
        db.session.commit()
        return jsonify({'message': 'Article deleted successfully'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': str(e)}), 500

# 4. Update article API
@articles_bp.route('/<int:id>', methods=['PUT'])
@login_required
def update_article(id):
    try:
        article = Article.query.get(id)
        if not article:
            return jsonify({'message': 'Article not found'}), 404

        # Update text fields
        article.title = request.form.get('title')
        article.category = request.form.get('category')
        article.content = request.form.get('content')
        article.status = request.form.get('status')

        # Update image (if new image is uploaded)
        if 'coverImage' in request.files:
            file = request.files['coverImage']
            # Reuse your previous allowed_file and save logic here
            if file and allowed_file(file.filename):
                # ... (save code omitted here, same logic as create) ...
                # Remember to regenerate unique_filename and save file
                # Assuming you've encapsulated the save logic, or directly copy paste from create

                # Simple example (make sure to import secure_filename, os, datetime, etc.):
                filename = secure_filename(file.filename)
                timestamp = int(datetime.now().timestamp())
                unique_filename = f"article_{timestamp}_{filename}"
                upload_folder = os.path.join(current_app.root_path, 'static', 'uploads', 'articles')
                os.makedirs(upload_folder, exist_ok=True)
                file.save(os.path.join(upload_folder, unique_filename))
                
                article.cover_image = f"/static/uploads/articles/{unique_filename}"

        db.session.commit()
        return jsonify({'message': 'Article updated successfully'})

    except Exception as e:
        db.session.rollback()
        return jsonify({'message': str(e)}), 500