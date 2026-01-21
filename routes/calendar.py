# routes/calendar.py
import datetime
import time
from flask import Blueprint, request, session, jsonify, redirect, url_for
from flask_login import login_required, current_user
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from dateutil import parser # Make sure to install: pip install python-dateutil

import config
from models import db, CalendarEvent
# Import your original AI processing functions
from google_calendar import get_event_details_from_ai, execute_google_calendar_batch

calendar_bp = Blueprint('calendar', __name__)

# =========================================================
# Helper Function: Execute Sync (Google -> Local DB)
# =========================================================
def perform_sync_logic(user_id, credentials_dict):
    """
    This is an internal function for pulling data from Google and storing in database.
    It can be called by /sync endpoint or /create_event (AI) endpoint.
    """
    credentials = Credentials(**credentials_dict)
    service = build('calendar', 'v3', credentials=credentials)
    
    # Sync range: past 3 months ~ future (adjust as needed)
    now = datetime.datetime.utcnow()
    time_min = (now - datetime.timedelta(days=90)).isoformat() + 'Z'

    print(f"--- [Sync] Syncing for user {user_id}... ---")
    
    events_result = service.events().list(
        calendarId='primary',
        timeMin=time_min,
        maxResults=100,
        singleEvents=True,
        orderBy='startTime'
    ).execute()
    
    google_events = events_result.get('items', [])
    sync_count = 0
    
    for g_event in google_events:
        g_id = g_event.get('id')
        summary = g_event.get('summary', 'No Title')
        
        # Handle time (compatible with dateTime and date)
        start_raw = g_event['start'].get('dateTime', g_event['start'].get('date'))
        end_raw = g_event['end'].get('dateTime', g_event['end'].get('date'))
        
        try:
            start_dt = parser.parse(start_raw)
            end_dt = parser.parse(end_raw)
            
            # Handle all-day events and timezone
            if not isinstance(start_dt, datetime.datetime):
                start_dt = datetime.datetime.combine(start_dt, datetime.time.min)
            if not isinstance(end_dt, datetime.datetime):
                end_dt = datetime.datetime.combine(end_dt, datetime.time.min)
            
            start_dt = start_dt.replace(tzinfo=None)
            end_dt = end_dt.replace(tzinfo=None)
            
        except Exception as e:
            print(f"Skipping time parsing error: {e}")
            continue

        # Store/update database
        existing_event = CalendarEvent.query.filter_by(user_id=user_id, google_event_id=g_id).first()
        
        if existing_event:
            existing_event.title = summary
            existing_event.start_time = start_dt
            existing_event.end_time = end_dt
            existing_event.sync_status = 'synced'
        else:
            new_event = CalendarEvent(
                user_id=user_id,
                google_event_id=g_id,
                title=summary,
                start_time=start_dt,
                end_time=end_dt,
                sync_status='synced'
            )
            db.session.add(new_event)
        
        sync_count += 1

    db.session.commit()
    print(f"--- [Sync] 同步完成，更新了 {sync_count} 条数据 ---")
    return sync_count

# =========================================================
# 1. 接口：获取本地日程 (前端加载时调用)
# =========================================================
@calendar_bp.route('/calendar/events', methods=['GET'])
@login_required
def get_local_events():
    user_id = current_user.id

    try:
        # 只查本地数据库，速度极快
        events_db = CalendarEvent.query.filter_by(user_id=user_id).all()
        events_list = []
        for ev in events_db:
            events_list.append({
                'id': str(ev.id),
                'google_event_id': ev.google_event_id,
                'title': ev.title,
                'startTime': ev.start_time.isoformat() if ev.start_time else None,
                'endTime': ev.end_time.isoformat() if ev.end_time else None,
                'type': 'activity', 
                'sync_status': ev.sync_status
            })
        return jsonify(events_list)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# =========================================================
# 2. 接口：手动触发同步 (点击 Sync 按钮时调用)
# =========================================================
@calendar_bp.route('/calendar/sync', methods=['POST'])
@login_required
def sync_events_endpoint():
    if 'credentials' not in session:
        return jsonify({'error': '未授权'}), 401
    user_id = current_user.id
    
    try:
        count = perform_sync_logic(user_id, session['credentials'])
        return jsonify({'status': 'success', 'count': count})
    except Exception as e:
        print(f"同步失败: {e}")
        return jsonify({'error': str(e)}), 500

# =========================================================
# 3. 接口：AI Agent 创建日程 (支持自然语言)
# =========================================================
@calendar_bp.route('/create_event', methods=['POST'])
@login_required
def create_event_ai():
    """
    这就是你原本的 AI 接口，经过修改以适配数据库架构。
    流程：
    1. 接收 user_prompt (例如 "明天下午3点开会")
    2. AI 解析 -> Google Calendar 创建 (使用你原本的逻辑)
    3. **自动执行一次同步** -> 把新日程存入本地数据库
    """
    if 'credentials' not in session:
        # 如果是 API 调用，最好返回 JSON 401，而不是 redirect
        return jsonify({'error': '未授权 Google Calendar'}), 401

    user_id = current_user.id
    
    # 兼容 JSON 请求 (React) 和 Form 请求 (你的旧代码)
    if request.is_json:
        user_prompt = request.json.get('user_prompt')
    else:
        user_prompt = request.form.get('user_prompt')

    if not user_prompt:
        return jsonify({'error': '内容为空'}), 400

    print(f"\n--- [AI Calendar] 开始处理用户输入: '{user_prompt}' ---")

    try:
        # 1. 调用你的 AI 工具解析 (google_calendar.py)
        events_list = get_event_details_from_ai(user_prompt)
        
        # 2. 批量写入 Google Calendar (google_calendar.py)
        # 注意：这里我们只拿 message，实际上 execute_google_calendar_batch 会直接操作 Google API
        final_message = execute_google_calendar_batch(
            events_list,
            session['credentials']
        )

        # 3. [Critical step] After successful write, immediately sync back to local database!
        # This way frontend can read the AI-created events from database when refreshing
        perform_sync_logic(user_id, session['credentials'])

        return jsonify({
            'status': 'success',
            'message': final_message,
            'ai_events': events_list # Return to frontend for preview
        })

    except Exception as e:
        print(f"AI event creation failed: {e}")
        return jsonify({'error': f"AI processing failed: {str(e)}"}), 500

# =========================================================
# 4. Endpoint: Manual Delete Event (optional)
# =========================================================
@calendar_bp.route('/calendar/delete/<int:local_id>', methods=['DELETE'])
@login_required
def delete_event(local_id):
    if 'credentials' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    user_id = current_user.id

    try:
        # 1. Find local record
        event = CalendarEvent.query.filter_by(id=local_id, user_id=user_id).first()
        if not event:
            return jsonify({'error': 'Event not found'}), 404

        # 2. Delete from Google
        if event.google_event_id:
            creds = Credentials(**session['credentials'])
            service = build('calendar', 'v3', credentials=creds)
            try:
                service.events().delete(calendarId='primary', eventId=event.google_event_id).execute()
            except Exception as e:
                print(f"Google deletion warning: {e}") # Maybe already deleted on Google side, ignore error

        # 3. Delete from local database
        db.session.delete(event)
        db.session.commit()

        return jsonify({'status': 'success', 'message': 'Deleted successfully'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@calendar_bp.route('/calendar/add_manual', methods=['POST'])
@login_required
def add_event_manual():
    if 'credentials' not in session:
        return jsonify({'error': 'Unauthorized'}), 401

    user_id = current_user.id
    data = request.json

    title = data.get('title')
    start_str = data.get('startTime') # ISO format: "2023-10-20T09:00:00"
    end_str = data.get('endTime')

    if not all([title, start_str, end_str]):
        return jsonify({'error': 'Missing required information'}), 400

    try:
        credentials = Credentials(**session['credentials'])
        service = build('calendar', 'v3', credentials=credentials)

        # 1. Format required by Google Calendar API
        event_body = {
            'summary': title,
            'start': {
                'dateTime': start_str,
                'timeZone': config.TIMEZONE, 
            },
            'end': {
                'dateTime': end_str,
                'timeZone': config.TIMEZONE, 
            }
        }

        # 2. Call Google to create
        g_event = service.events().insert(calendarId='primary', body=event_body).execute()

        # 3. Parse time and store in database
        start_dt = parser.parse(start_str).replace(tzinfo=None)
        end_dt = parser.parse(end_str).replace(tzinfo=None)

        new_event = CalendarEvent(
            user_id=user_id,
            google_event_id=g_event.get('id'),
            title=title,
            start_time=start_dt,
            end_time=end_dt,
            sync_status='synced'
        )
        db.session.add(new_event)
        db.session.commit()
        
        return jsonify({'status': 'success', 'event': {
            'id': str(new_event.id),
            'title': new_event.title
        }})

    except Exception as e:
        print(f"Manual event creation failed: {e}")
        return jsonify({'error': str(e)}), 500