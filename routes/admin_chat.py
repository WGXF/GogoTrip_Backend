# routes/admin_chat.py
# 💬 Admin Realtime Chatbox API & WebSocket
# Independent from Admin Messaging, dedicated to instant chat

from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user
from models import db, User
from models import AdminChatRoom, AdminChatMember, AdminChatMessage
from datetime import datetime
from functools import wraps

admin_chat_bp = Blueprint('admin_chat', __name__, url_prefix='/api/admin-chat')

# ================================================
# 🔒 Permission Decorators
# ================================================
def admin_required(f):
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if current_user.role not in ['Administrator', 'Admin', 'super_admin']:
            return jsonify({'success': False, 'error': 'Admin access required'}), 403
        return f(*args, **kwargs)
    return decorated


# ================================================
# 📋 Get Chat Room List
# ================================================
@admin_chat_bp.route('/rooms', methods=['GET'])
@admin_required
def get_chat_rooms():
    """Get all chat rooms for current Admin"""
    rooms = AdminChatRoom.query.join(AdminChatMember).filter(
        AdminChatMember.admin_id == current_user.id,
        AdminChatRoom.is_active == True
    ).order_by(AdminChatRoom.last_message_at.desc().nullslast()).all()
    
    return jsonify({
        'success': True,
        'rooms': [room.to_dict(current_user.id) for room in rooms]
    })


# ================================================
# 👥 Get Available Admin List for Chat
# ================================================
@admin_chat_bp.route('/admins', methods=['GET'])
@admin_required
def get_admin_list():
    """Get all available Admins for chat (excluding self)"""
    admins = User.query.filter(
        User.role.in_(['Administrator', 'Admin', 'super_admin']),
        User.id != current_user.id,
        User.status == 'active'
    ).all()
    
    return jsonify({
        'success': True,
        'admins': [{
            'id': admin.id,
            'name': admin.full_name,
            'email': admin.email,
            'avatar': admin.avatar_url,
            'role': admin.role
        } for admin in admins]
    })


# ================================================
# 💬 Start/Get Private Chat
# ================================================
@admin_chat_bp.route('/start/<int:admin_id>', methods=['POST'])
@admin_required
def start_chat(admin_id):
    """Start private chat with another Admin"""
    # Validate target Admin
    target_admin = User.query.get(admin_id)
    if not target_admin or target_admin.role not in ['Administrator', 'Admin', 'super_admin']:
        return jsonify({'success': False, 'error': 'Admin not found'}), 404
    
    if target_admin.id == current_user.id:
        return jsonify({'success': False, 'error': 'Cannot chat with yourself'}), 400
    
    # Get or create chat room
    room = AdminChatRoom.get_or_create_private_room(current_user.id, admin_id)
    db.session.commit()
    
    return jsonify({
        'success': True,
        'room': room.to_dict(current_user.id)
    })


# ================================================
# 📩 Get Chat Room Messages
# ================================================
@admin_chat_bp.route('/rooms/<int:room_id>/messages', methods=['GET'])
@admin_required
def get_messages(room_id):
    """Get chat room message history"""
    # Verify membership
    member = AdminChatMember.query.filter_by(
        room_id=room_id,
        admin_id=current_user.id
    ).first()
    
    if not member:
        return jsonify({'success': False, 'error': 'Access denied'}), 403
    
    # Get pagination parameters
    limit = request.args.get('limit', 50, type=int)
    before_id = request.args.get('before', None, type=int)
    
    # Query messages
    query = AdminChatMessage.query.filter_by(room_id=room_id)
    
    if before_id:
        query = query.filter(AdminChatMessage.id < before_id)
    
    messages = query.order_by(AdminChatMessage.created_at.desc()).limit(limit).all()
    
    # Clear unread count
    member.unread_count = 0
    member.last_read_at = datetime.utcnow()
    db.session.commit()
    
    return jsonify({
        'success': True,
        'messages': [msg.to_dict() for msg in reversed(messages)],
        'hasMore': len(messages) == limit
    })


# ================================================
# ✉️ Send Message (HTTP fallback, mainly uses Socket)
# ================================================
@admin_chat_bp.route('/rooms/<int:room_id>/messages', methods=['POST'])
@admin_required
def send_message(room_id):
    """Send message (HTTP method, as fallback when Socket fails)"""
    # Verify membership
    member = AdminChatMember.query.filter_by(
        room_id=room_id,
        admin_id=current_user.id
    ).first()
    
    if not member:
        return jsonify({'success': False, 'error': 'Access denied'}), 403
    
    data = request.get_json()
    content = data.get('content', '').strip()
    
    if not content:
        return jsonify({'success': False, 'error': 'Content required'}), 400
    
    # Create message
    message = AdminChatMessage(
        room_id=room_id,
        sender_id=current_user.id,
        content=content,
        message_type=data.get('messageType', 'text')
    )
    db.session.add(message)
    
    # Update chat room
    room = AdminChatRoom.query.get(room_id)
    room.last_message_at = datetime.utcnow()
    room.last_message_preview = content[:50] + ('...' if len(content) > 50 else '')
    
    # Update unread count for other members
    other_members = AdminChatMember.query.filter(
        AdminChatMember.room_id == room_id,
        AdminChatMember.admin_id != current_user.id
    ).all()
    
    for m in other_members:
        m.unread_count += 1
    
    db.session.commit()
    
    return jsonify({
        'success': True,
        'message': message.to_dict()
    })


# ================================================
# ✅ Mark as Read
# ================================================
@admin_chat_bp.route('/rooms/<int:room_id>/read', methods=['POST'])
@admin_required
def mark_read(room_id):
    """Mark chat room as read"""
    member = AdminChatMember.query.filter_by(
        room_id=room_id,
        admin_id=current_user.id
    ).first()
    
    if member:
        member.unread_count = 0
        member.last_read_at = datetime.utcnow()
        db.session.commit()
    
    return jsonify({'success': True})


# ================================================
# 🔔 Get Total Unread Count
# ================================================
@admin_chat_bp.route('/unread-count', methods=['GET'])
@admin_required
def get_unread_count():
    """Get total unread message count across all chat rooms"""
    total = db.session.query(db.func.sum(AdminChatMember.unread_count)).filter(
        AdminChatMember.admin_id == current_user.id
    ).scalar() or 0
    
    return jsonify({
        'success': True,
        'unreadCount': total
    })
