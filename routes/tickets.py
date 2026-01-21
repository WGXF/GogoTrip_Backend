# routes/tickets.py
# 🎫 Ticket system API routes

from flask import Blueprint, request, jsonify
from flask_login import login_required, current_user
from models import db, User, Ticket, TicketMessage, SystemNotification
from datetime import datetime, timedelta
from functools import wraps

tickets_bp = Blueprint('tickets', __name__, url_prefix='/api/tickets')


# ================================================
# 🔒 Permission decorators
# ================================================
def admin_required(f):
    """Requires admin permission"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({'error': 'Unauthorized'}), 401
        if current_user.role not in ['Administrator', 'Admin', 'super_admin']:
            return jsonify({'error': 'Admin access required'}), 403
        return f(*args, **kwargs)
    return decorated_function


def super_admin_required(f):
    """Requires super admin permission"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({'error': 'Unauthorized'}), 401
        if current_user.role not in ['super_admin', 'Administrator']:
            return jsonify({'error': 'Super Admin access required'}), 403
        return f(*args, **kwargs)
    return decorated_function


# ================================================
# 👤 USER ENDPOINTS - User side
# ================================================

@tickets_bp.route('/user', methods=['GET'])
@login_required
def get_user_tickets():
    """Get all tickets for current user"""
    try:
        status = request.args.get('status', 'all')

        query = Ticket.query.filter_by(user_id=current_user.id)

        if status != 'all':
            query = query.filter_by(status=status)

        tickets = query.order_by(Ticket.created_at.desc()).all()

        # Check and update expiration status
        for ticket in tickets:
            if ticket.is_expired() and ticket.status not in ['resolved', 'closed', 'expired']:
                ticket.status = 'expired'
        db.session.commit()
        
        return jsonify({
            'success': True,
            'tickets': [t.to_preview_dict() for t in tickets]
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@tickets_bp.route('/user', methods=['POST'])
@login_required
def create_ticket():
    """User creates new ticket"""
    try:
        data = request.get_json()

        # Check for unresolved tickets (optional: limit to one active ticket at a time)
        active_tickets = Ticket.query.filter(
            Ticket.user_id == current_user.id,
            Ticket.status.in_(['pending', 'accepted', 'in_progress'])
        ).count()
        
        if active_tickets >= 3:
            return jsonify({
                'error': 'You already have 3 active tickets. Please wait for them to be resolved.'
            }), 400
        
        # Create ticket
        ticket = Ticket(
            user_id=current_user.id,
            subject=data['subject'],
            category=data.get('category', 'general'),
            priority=data.get('priority', 'normal')
        )
        db.session.add(ticket)
        db.session.flush()  # Get ticket.id

        # Add initial message
        if data.get('message'):
            first_message = TicketMessage(
                ticket_id=ticket.id,
                sender_id=current_user.id,
                sender_type='user',
                content=data['message']
            )
            db.session.add(first_message)
        
        # Create system notification for all admins
        notification = SystemNotification(
            recipient_type='all_admins',
            title=f'New Support Ticket: {ticket.subject}',
            content=f'{current_user.full_name} has submitted a new ticket.',
            notification_type='ticket_new',
            related_type='ticket',
            related_id=ticket.id
        )
        db.session.add(notification)
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'ticket': ticket.to_dict(),
            'message': 'Ticket created successfully'
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@tickets_bp.route('/user/<int:ticket_id>', methods=['GET'])
@login_required
def get_user_ticket_detail(ticket_id):
    """Get ticket details (user side)"""
    try:
        ticket = Ticket.query.get_or_404(ticket_id)

        # Verify permission
        if ticket.user_id != current_user.id:
            return jsonify({'error': 'Access denied'}), 403

        # Get messages
        messages = TicketMessage.query.filter_by(ticket_id=ticket_id).order_by(
            TicketMessage.created_at.asc()
        ).all()

        # Mark admin messages as read
        unread_msgs = TicketMessage.query.filter(
            TicketMessage.ticket_id == ticket_id,
            TicketMessage.sender_type == 'admin',
            TicketMessage.is_read == False
        ).all()
        
        for msg in unread_msgs:
            msg.is_read = True
            msg.read_at = datetime.utcnow()
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'ticket': ticket.to_dict(),
            'messages': [m.to_dict() for m in messages]
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@tickets_bp.route('/user/<int:ticket_id>/message', methods=['POST'])
@login_required
def user_send_message(ticket_id):
    """User sends message in ticket"""
    try:
        ticket = Ticket.query.get_or_404(ticket_id)

        # Verify permission
        if ticket.user_id != current_user.id:
            return jsonify({'error': 'Access denied'}), 403

        # Check ticket status
        if ticket.status in ['expired', 'closed']:
            return jsonify({'error': 'This ticket is no longer active'}), 400
        
        if ticket.status == 'pending':
            return jsonify({'error': 'Please wait for an admin to accept your ticket'}), 400
        
        data = request.get_json()
        
        message = TicketMessage(
            ticket_id=ticket_id,
            sender_id=current_user.id,
            sender_type='user',
            content=data['content'],
            message_type=data.get('messageType', 'text'),
            attachment_url=data.get('attachmentUrl'),
            attachment_name=data.get('attachmentName')
        )
        db.session.add(message)

        # Update ticket time
        ticket.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': message.to_dict()
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@tickets_bp.route('/user/<int:ticket_id>/close', methods=['POST'])
@login_required
def user_close_ticket(ticket_id):
    """User closes ticket"""
    try:
        ticket = Ticket.query.get_or_404(ticket_id)

        if ticket.user_id != current_user.id:
            return jsonify({'error': 'Access denied'}), 403

        ticket.status = 'closed'
        ticket.resolved_at = datetime.utcnow()

        # Add system message
        system_msg = TicketMessage(
            ticket_id=ticket_id,
            sender_type='system',
            content='Ticket closed by user.',
            message_type='system'
        )
        db.session.add(system_msg)
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Ticket closed successfully'
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


# ================================================
# 👨‍💼 ADMIN ENDPOINTS - Admin side
# ================================================

@tickets_bp.route('/admin', methods=['GET'])
@login_required
@admin_required
def admin_get_tickets():
    """Admin gets all tickets"""
    try:
        status = request.args.get('status', 'all')
        category = request.args.get('category', 'all')
        assigned = request.args.get('assigned', 'all')  # all / me / unassigned
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)

        query = Ticket.query

        # Status filter
        if status != 'all':
            query = query.filter_by(status=status)

        # Category filter
        if category != 'all':
            query = query.filter_by(category=category)

        # Assignment filter
        if assigned == 'me':
            query = query.filter_by(assigned_admin_id=current_user.id)
        elif assigned == 'unassigned':
            query = query.filter_by(assigned_admin_id=None)

        # Check and update expiration status
        expired_tickets = Ticket.query.filter(
            Ticket.expires_at < datetime.utcnow(),
            Ticket.status.in_(['pending', 'accepted', 'in_progress'])
        ).all()
        
        for ticket in expired_tickets:
            ticket.status = 'expired'
            # Send expiration notification (if not already sent)
            if not ticket.expiry_notified:
                _send_expiry_notification(ticket)
                ticket.expiry_notified = True

        db.session.commit()

        # Pagination
        tickets = query.order_by(
            Ticket.priority.desc(),
            Ticket.created_at.desc()
        ).paginate(page=page, per_page=per_page, error_out=False)

        # Statistics
        stats = {
            'total': Ticket.query.count(),
            'pending': Ticket.query.filter_by(status='pending').count(),
            'inProgress': Ticket.query.filter(Ticket.status.in_(['accepted', 'in_progress'])).count(),
            'resolved': Ticket.query.filter_by(status='resolved').count(),
            'expired': Ticket.query.filter_by(status='expired').count(),
            'myTickets': Ticket.query.filter_by(assigned_admin_id=current_user.id).count()
        }
        
        return jsonify({
            'success': True,
            'tickets': [t.to_preview_dict() for t in tickets.items],
            'total': tickets.total,
            'pages': tickets.pages,
            'currentPage': page,
            'stats': stats
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@tickets_bp.route('/admin/<int:ticket_id>', methods=['GET'])
@login_required
@admin_required
def admin_get_ticket_detail(ticket_id):
    """Admin gets ticket details"""
    try:
        ticket = Ticket.query.get_or_404(ticket_id)

        # Get messages
        messages = TicketMessage.query.filter_by(ticket_id=ticket_id).order_by(
            TicketMessage.created_at.asc()
        ).all()

        # Mark user messages as read
        unread_msgs = TicketMessage.query.filter(
            TicketMessage.ticket_id == ticket_id,
            TicketMessage.sender_type == 'user',
            TicketMessage.is_read == False
        ).all()
        
        for msg in unread_msgs:
            msg.is_read = True
            msg.read_at = datetime.utcnow()
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'ticket': ticket.to_dict(),
            'messages': [m.to_dict() for m in messages]
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@tickets_bp.route('/admin/<int:ticket_id>/accept', methods=['POST'])
@login_required
@admin_required
def admin_accept_ticket(ticket_id):
    """Admin accepts ticket"""
    try:
        ticket = Ticket.query.get_or_404(ticket_id)

        if ticket.status != 'pending':
            return jsonify({'error': 'This ticket has already been processed'}), 400

        if ticket.is_expired():
            return jsonify({'error': 'This ticket has expired'}), 400

        # Accept ticket
        ticket.accept(current_user.id)

        # Add system message
        system_msg = TicketMessage(
            ticket_id=ticket_id,
            sender_type='system',
            content=f'{current_user.full_name} has accepted this ticket.',
            message_type='system'
        )
        db.session.add(system_msg)
        
        # 通知用户
        notification = SystemNotification(
            recipient_type='user',
            recipient_id=ticket.user_id,
            title='Your ticket has been accepted',
            content=f'An admin has accepted your ticket: {ticket.subject}',
            notification_type='ticket_accepted',
            related_type='ticket',
            related_id=ticket.id
        )
        db.session.add(notification)
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'ticket': ticket.to_dict(),
            'message': 'Ticket accepted successfully'
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@tickets_bp.route('/admin/<int:ticket_id>/message', methods=['POST'])
@login_required
@admin_required
def admin_send_message(ticket_id):
    """Admin sends message in ticket"""
    try:
        ticket = Ticket.query.get_or_404(ticket_id)

        # Check if this is the assigned admin
        if ticket.assigned_admin_id != current_user.id:
            # Allow other admins to assist, but record it
            pass

        # Check ticket status
        if ticket.status in ['expired', 'closed']:
            return jsonify({'error': 'This ticket is no longer active'}), 400
        
        data = request.get_json()
        
        message = TicketMessage(
            ticket_id=ticket_id,
            sender_id=current_user.id,
            sender_type='admin',
            content=data['content'],
            message_type=data.get('messageType', 'text'),
            attachment_url=data.get('attachmentUrl'),
            attachment_name=data.get('attachmentName')
        )
        db.session.add(message)

        # Update ticket status
        if ticket.status == 'accepted':
            ticket.status = 'in_progress'
        
        ticket.updated_at = datetime.utcnow()
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': message.to_dict()
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@tickets_bp.route('/admin/<int:ticket_id>/resolve', methods=['POST'])
@login_required
@admin_required
def admin_resolve_ticket(ticket_id):
    """Admin marks ticket as resolved"""
    try:
        ticket = Ticket.query.get_or_404(ticket_id)

        if ticket.status in ['resolved', 'closed', 'expired']:
            return jsonify({'error': 'This ticket is already closed'}), 400

        ticket.resolve()

        # Add system message
        system_msg = TicketMessage(
            ticket_id=ticket_id,
            sender_type='system',
            content='This ticket has been marked as resolved.',
            message_type='system'
        )
        db.session.add(system_msg)
        
        # 通知用户
        notification = SystemNotification(
            recipient_type='user',
            recipient_id=ticket.user_id,
            title='Your ticket has been resolved',
            content=f'Your ticket "{ticket.subject}" has been resolved.',
            notification_type='ticket_resolved',
            related_type='ticket',
            related_id=ticket.id
        )
        db.session.add(notification)
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Ticket resolved successfully'
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


@tickets_bp.route('/admin/<int:ticket_id>/transfer', methods=['POST'])
@login_required
@admin_required
def admin_transfer_ticket(ticket_id):
    """Transfer ticket to another admin"""
    try:
        ticket = Ticket.query.get_or_404(ticket_id)
        data = request.get_json()

        new_admin_id = data.get('adminId')
        new_admin = User.query.get(new_admin_id)

        if not new_admin or new_admin.role not in ['Administrator', 'Admin', 'super_admin']:
            return jsonify({'error': 'Invalid admin user'}), 400

        old_admin_name = ticket.assigned_admin.full_name if ticket.assigned_admin else 'Unassigned'
        ticket.assigned_admin_id = new_admin_id

        # Add system message
        system_msg = TicketMessage(
            ticket_id=ticket_id,
            sender_type='system',
            content=f'Ticket transferred from {old_admin_name} to {new_admin.full_name}.',
            message_type='system'
        )
        db.session.add(system_msg)
        
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': f'Ticket transferred to {new_admin.full_name}'
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500


# ================================================
# 📊 Statistics ENDPOINTS
# ================================================

@tickets_bp.route('/admin/stats', methods=['GET'])
@login_required
@admin_required
def get_ticket_stats():
    """Get ticket statistics"""
    try:
        from datetime import timedelta

        now = datetime.utcnow()
        week_ago = now - timedelta(days=7)
        month_ago = now - timedelta(days=30)
        
        stats = {
            'total': Ticket.query.count(),
            'pending': Ticket.query.filter_by(status='pending').count(),
            'accepted': Ticket.query.filter_by(status='accepted').count(),
            'inProgress': Ticket.query.filter_by(status='in_progress').count(),
            'resolved': Ticket.query.filter_by(status='resolved').count(),
            'expired': Ticket.query.filter_by(status='expired').count(),
            'closed': Ticket.query.filter_by(status='closed').count(),
            
            'thisWeek': Ticket.query.filter(Ticket.created_at >= week_ago).count(),
            'thisMonth': Ticket.query.filter(Ticket.created_at >= month_ago).count(),
            
            'byCategory': {
                'general': Ticket.query.filter_by(category='general').count(),
                'billing': Ticket.query.filter_by(category='billing').count(),
                'technical': Ticket.query.filter_by(category='technical').count(),
                'feedback': Ticket.query.filter_by(category='feedback').count(),
            },
            
            'byPriority': {
                'urgent': Ticket.query.filter_by(priority='urgent').count(),
                'high': Ticket.query.filter_by(priority='high').count(),
                'normal': Ticket.query.filter_by(priority='normal').count(),
                'low': Ticket.query.filter_by(priority='low').count(),
            },
            
            # Average response time (for accepted tickets)
            'avgResponseTime': _calculate_avg_response_time()
        }
        
        return jsonify({
            'success': True,
            'stats': stats
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ================================================
# 🔧 Helper functions
# ================================================

def _send_expiry_notification(ticket):
    """Send ticket expiration notification"""
    # Notify user
    notification = SystemNotification(
        recipient_type='user',
        recipient_id=ticket.user_id,
        title='Your ticket has expired',
        content=f'Your ticket "{ticket.subject}" has expired without being resolved. Please create a new ticket if you still need assistance.',
        notification_type='ticket_expired',
        related_type='ticket',
        related_id=ticket.id
    )
    db.session.add(notification)

    # TODO: Send email
    # send_ticket_expired_email(ticket)


def _calculate_avg_response_time():
    """Calculate average response time (seconds)"""
    try:
        accepted_tickets = Ticket.query.filter(
            Ticket.accepted_at.isnot(None)
        ).all()
        
        if not accepted_tickets:
            return 0
        
        total_seconds = sum(
            (t.accepted_at - t.created_at).total_seconds()
            for t in accepted_tickets
        )
        
        return int(total_seconds / len(accepted_tickets))
    except:
        return 0
