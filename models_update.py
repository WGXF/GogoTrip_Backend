# models_update.py - Notification System Extension
# Add the following content to your models.py file

from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
from flask_login import UserMixin

db = SQLAlchemy()

# ================================================
# Notification Tab - Announcement Content Page (Core Addition)
# ================================================
class NotificationTab(db.Model):
    """
    Announcement Content Tab - Similar to Bilibili/Steam announcement detail page
    Complete announcement created by Admin, Notification is just the entry
    """
    __tablename__ = 'notification_tabs'

    id = db.Column(db.Integer, primary_key=True)

    # Basic Info
    title = db.Column(db.String(255), nullable=False)          # Tab title
    subtitle = db.Column(db.String(255))                        # Subtitle
    content = db.Column(db.Text, nullable=False)                # Main content (Markdown/HTML)
    content_type = db.Column(db.String(20), default='markdown') # markdown / html / plain

    # Media
    cover_image = db.Column(db.Text)                            # Cover image
    banner_image = db.Column(db.Text)                           # Banner image

    # Action Button (CTA)
    cta_text = db.Column(db.String(50))                         # "View Now" / "Upgrade Membership"
    cta_link = db.Column(db.String(255))                        # /billing / /trips
    cta_style = db.Column(db.String(20), default='primary')     # primary / secondary / danger

    # Target Audience
    target_audience = db.Column(db.String(50), default='all')   # all / premium / free / new_users

    # Category & Priority
    category = db.Column(db.String(50), default='announcement') # announcement / promotion / update / alert
    priority = db.Column(db.Integer, default=0)                 # 0=normal, 1=important, 2=urgent

    # Lifecycle
    status = db.Column(db.String(20), default='draft')          # draft / active / scheduled / archived
    start_at = db.Column(db.DateTime)                           # Scheduled to go live
    end_at = db.Column(db.DateTime)                             # Auto take down

    # Statistics
    views = db.Column(db.Integer, default=0)                    # View count
    cta_clicks = db.Column(db.Integer, default=0)               # CTA click count

    # Metadata
    created_by = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    notifications = db.relationship('Notification', backref='tab', lazy=True)
    creator = db.relationship('User', foreign_keys=[created_by])

    def is_active(self):
        """Check if Tab is within valid period"""
        now = datetime.utcnow()
        if self.status != 'active':
            return False
        if self.start_at and now < self.start_at:
            return False
        if self.end_at and now > self.end_at:
            return False
        return True
    
    def to_dict(self):
        return {
            'id': self.id,
            'title': self.title,
            'subtitle': self.subtitle,
            'content': self.content,
            'contentType': self.content_type,
            'coverImage': self.cover_image,
            'bannerImage': self.banner_image,
            'ctaText': self.cta_text,
            'ctaLink': self.cta_link,
            'ctaStyle': self.cta_style,
            'targetAudience': self.target_audience,
            'category': self.category,
            'priority': self.priority,
            'status': self.status,
            'startAt': self.start_at.isoformat() if self.start_at else None,
            'endAt': self.end_at.isoformat() if self.end_at else None,
            'views': self.views,
            'ctaClicks': self.cta_clicks,
            'createdBy': self.created_by,
            'createdAt': self.created_at.strftime("%Y-%m-%d %H:%M") if self.created_at else None,
            'updatedAt': self.updated_at.strftime("%Y-%m-%d %H:%M") if self.updated_at else None,
            'isActive': self.is_active(),
            'creatorName': self.creator.full_name if self.creator else None
        }
    
    def to_preview_dict(self):
        """Simplified version for list preview"""
        return {
            'id': self.id,
            'title': self.title,
            'subtitle': self.subtitle,
            'coverImage': self.cover_image,
            'category': self.category,
            'status': self.status,
            'views': self.views,
            'createdAt': self.created_at.strftime("%Y-%m-%d") if self.created_at else None,
            'isActive': self.is_active()
        }


# ================================================
# Notification - Updated Version (Added Tab association)
# ================================================
class Notification(db.Model):
    """
    Notification Table - Notification entry seen by users
    Can be associated with NotificationTab to view details
    """
    __tablename__ = 'notifications'

    id = db.Column(db.Integer, primary_key=True)

    # Associate User (null = broadcast)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=True)

    # Notification Content
    title = db.Column(db.String(100))                           # Notification title (new)
    text = db.Column(db.String(255), nullable=False)            # Notification summary

    # Associate Tab (core addition)
    tab_id = db.Column(db.Integer, db.ForeignKey('notification_tabs.id', ondelete='SET NULL'), nullable=True)

    # Type & Style
    type = db.Column(db.String(20), default='info')             # info / success / warning / alert
    icon = db.Column(db.String(50))                             # lucide icon name

    # Status
    is_read = db.Column(db.Boolean, default=False)
    is_broadcast = db.Column(db.Boolean, default=False)         # Whether broadcast

    # Time
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    read_at = db.Column(db.DateTime)                            # Read time

    # Sender
    sent_by = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='SET NULL'))

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "text": self.text,
            "type": self.type,
            "icon": self.icon,
            "unread": not self.is_read,
            "tabId": self.tab_id,
            "hasTab": self.tab_id is not None,
            "actionUrl": f"/announcements/{self.tab_id}" if self.tab_id else None,
            "time": self._format_time(),
            "createdAt": self.created_at.isoformat() if self.created_at else None,
            "isBroadcast": self.is_broadcast
        }
    
    def _format_time(self):
        """Smart time formatting"""
        if not self.created_at:
            return "Unknown"
        
        now = datetime.utcnow()
        diff = now - self.created_at
        
        if diff.days == 0:
            if diff.seconds < 60:
                return "Just now"
            elif diff.seconds < 3600:
                return f"{diff.seconds // 60} min ago"
            else:
                return f"{diff.seconds // 3600} hours ago"
        elif diff.days == 1:
            return "Yesterday"
        elif diff.days < 7:
            return f"{diff.days} days ago"
        else:
            return self.created_at.strftime("%b %d")


# ================================================
# UserNotificationRead - Broadcast Notification Read Status Tracking
# ================================================
class UserNotificationRead(db.Model):
    """
    Track user read status for broadcast notifications
    Because broadcast notifications have null user_id, need separate tracking
    """
    __tablename__ = 'user_notification_reads'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    notification_id = db.Column(db.Integer, db.ForeignKey('notifications.id', ondelete='CASCADE'), nullable=False)
    read_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    __table_args__ = (
        db.UniqueConstraint('user_id', 'notification_id', name='unique_user_notification'),
    )


# ================================================
# Remember to register to Flask-Admin in main_app.py
# ================================================
"""
Add in main_app.py:

from models import NotificationTab, UserNotificationRead

admin.add_view(ModelView(NotificationTab, db.session))
admin.add_view(ModelView(UserNotificationRead, db.session))
"""
