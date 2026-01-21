from flask import Blueprint, request, jsonify, make_response
from models import db, Article
from sqlalchemy.sql import func

info_bp = Blueprint('info', __name__)

# 1. Get article details and increment view count
@info_bp.route('/articles/<int:id>', methods=['GET'])
def get_article_detail(id):
    try:
        article = Article.query \
            .filter(
                Article.id == id,
                func.lower(Article.status) == 'published'
            ) \
            .first()

        if not article:
            return jsonify({"message": "Article not found"}), 404

        # Core fix: Use SQLAlchemy expressions for atomic increments, prevents concurrency issues or unaware sessions
        article.views = Article.views + 1
        db.session.commit()

        # Re-fetch latest data for return (because expression update was used)
        db.session.refresh(article)

        # Build response
        response = make_response(jsonify(article.to_dict()))

        # Core fix: Add anti-cache headers, force browser to request from server every time
        response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'

        return response

    except Exception as e:
        print(f"Error viewing article: {e}")
        db.session.rollback()
        return jsonify({"message": "Server error"}), 500

# 2. Create article (kept from original code)
@info_bp.route('/articles', methods=['POST'])
def create_article():
    data = request.json
    new_article = Article(
        title=data.get('title'),
        category=data.get('category'),
        content=data.get('content'),
        status=data.get('status', 'draft'),
        cover_image=data.get('cover_image')
    )
    db.session.add(new_article)
    db.session.commit()
    return jsonify({"status": "success", "article": new_article.to_dict()})