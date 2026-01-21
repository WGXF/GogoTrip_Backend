# google_calendar.py
import datetime
import json
import re
import time

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
import google.generativeai as genai

# Import from config
import config
# Import from utils
from utils import is_valid_email

def get_event_details_from_ai(user_input):
    """
    Reusable function
    Modified: Call Google Gemini API to parse natural language into JSON
    """
    try:
        # Modified 1: Configure Gemini client
        genai.configure(api_key=config.GEMINI_API_KEY)

        # Modified 2: Initialize Gemini model
        # Tell Gemini it must return JSON
        model = genai.GenerativeModel(
            'gemini-2.5-flash',
            generation_config={"response_mime_type": "application/json"} # Key: Force JSON output
        )
        # Start a chat session because we need a system prompt
        chat = model.start_chat()

    except Exception as e:
        print(f"--- [Error] Gemini client initialization failed: {e} ---")
        raise ConnectionError("Gemini API key or client configuration error.") from e

    tomorrow_date = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()

    system_prompt = f"""
    You are a schedule assistant. Extract all events from user input and output a JSON object.
    - Root element must be a JSON object containing a key "events" with a JSON array value.
    - Each array element (event) is a JSON object containing: "summary", "description", "start_time", "end_time".
    - (Optional) If user mentions attendees, add "attendees" key with array of email strings.
    - **Key instruction**: 'summary' should be a brief title. 'description' is supplementary info.
    - "start_time" and "end_time" must be in ISO 8601 format.
    - **Important rule**: If user input doesn't explicitly specify a date, default all events to tomorrow ({tomorrow_date}).
    - Your response must only be a JSON object.
    """

    # Modified 3: Build message to send to Gemini
    # Gemini's JSON mode doesn't work well with system_instruction,
    # so we use a complete prompt with system and user roles.
    full_prompt = f"{system_prompt}\n\n**User Input:**\n{user_input}"

    print(f"--- [Log] Connecting to Gemini API (JSON mode)... ---")

    try:
        # Modified 4: Call Gemini API
        response = model.generate_content(full_prompt)

        # Modified 5: Parse response
        ai_response_str = response.text
        print(f"--- [Log] Raw JSON returned by AI model: {ai_response_str} ---")

        parsed_data = json.loads(ai_response_str)
        events_list = parsed_data.get('events')

        if isinstance(events_list, list):
            print(f"--- [Log] Successfully parsed JSON containing {len(events_list)} events ---")
            return events_list
        else:
            raise ValueError("'events' list not found in JSON returned by AI.")

    except Exception as e:
        print(f"--- [Error] Error calling or parsing AI (JSON mode): {e} ---")
        raise

def execute_google_calendar_batch(events_list, credentials_dict):
    """
    Reusable function
    Receive event list and credentials dict, execute Google API batch creation.
    Return string with success/failure information.
    """
    if not isinstance(events_list, list) or not events_list:
        return "Error: No valid event list provided."

    print(f"--- [Tool Execution] === Starting Google Calendar batch creation... === ---")
    success_messages = []
    error_messages = []

    # New: Map ID and title correspondence for error display
    id_name_map = {} 

    try:
        credentials = Credentials(**credentials_dict)
        service = build('calendar', 'v3', credentials=credentials)

        def batch_callback(request_id, response, exception):
            # Modified: Get original title from map, use request_id if not found
            event_name = id_name_map.get(request_id, request_id)

            if exception:
                print(f"--- [Error] Batch request failed (ID: {request_id}, Event: {event_name}): {exception} ---")
                error_messages.append(f"<li>Failed: '{event_name}' - Error: {exception}</li>")
            else:
                event_link = response.get('htmlLink')
                print(f"--- [Log] Batch request successful (ID: {request_id}, Event: {event_name}) ---")
                success_messages.append(f"<li>Success: '{event_name}' <a href='{event_link}' target='_blank'>View</a></li>")

        batch = service.new_batch_http_request(callback=batch_callback)

        for index, event_data in enumerate(events_list):
            summary_original = event_data.get('summary', 'Unknown title')
            try:
                summary = event_data.get('summary')
                description = event_data.get('description')

                # Smart title generation logic
                if not summary and description:
                    generated_summary = re.split(r'[。；，,.!！?？\n]', description)[0]
                    summary = (generated_summary[:47] + '...') if len(generated_summary) > 50 else generated_summary
                    event_data['summary'] = summary

                if not all(event_data.get(key) for key in ['summary', 'start_time', 'end_time']):
                    raise ValueError("Event missing 'summary', 'start_time', or 'end_time' and other key information.")

                # Handle attendees
                attendee_emails = set()
                ai_attendees = event_data.get('attendees', [])
                if isinstance(ai_attendees, list):
                    for email in ai_attendees:
                        if is_valid_email(email):
                            attendee_emails.add(email)
                valid_attendees_list = [{'email': email} for email in attendee_emails]

                # Construct Event Body
                event_body = {
                    'summary': event_data['summary'],
                    'location': event_data.get('location', ''),
                    'description': event_data.get('description', ''),
                    'start': {'dateTime': event_data['start_time'], 'timeZone': config.TIMEZONE},
                    'end': {'dateTime': event_data['end_time'], 'timeZone': config.TIMEZONE},
                    'attendees': valid_attendees_list,
                    'reminders': {'useDefault': False, 'overrides': [{'method': 'popup', 'minutes': 10}]},
                }

                # Key modification: Generate unique Request ID
                unique_request_id = f"{index}_{int(time.time())}"

                # New: Store in map: "0_1706xxx" -> "Event Title"
                id_name_map[unique_request_id] = event_data['summary']

                batch.add(
                    service.events().insert(calendarId='primary', body=event_body, sendNotifications=True),
                    request_id=unique_request_id  # Use this line to replace original request_id=summary
                )

            except Exception as e:
                error_messages.append(f"<li>Failed: '{summary_original}' - Error (preparation phase): {e}</li>")
                print(f"--- [Error] Error preparing individual event: {e} ---")

        if len(events_list) > 0:
            print(f"--- [Log] === Executing batch request... === ---")
            batch.execute()
            print("--- [Log] === Batch request execution complete === ---")
        else:
            print("--- [Log] No valid events for batch processing ---")

    except Exception as e:
        print(f"--- [Tool Execution Error] {e} ---")
        return f"Event creation failed (during batch operation): {str(e)}"

    # Result summary and return
    num_success = len(success_messages)
    num_errors = len(error_messages)

    if num_errors == 0 and num_success > 0:
        final_message = f'All {num_success} events successfully created!'
    else:
        final_message = "<h3>Event Creation Results:</h3>"
        if success_messages:
            final_message += f"<h4>Success ({num_success}):</h4><ul>" + "".join(success_messages) + "</ul>"
        if error_messages:
            final_message += f"<h4>Failed ({num_errors}):</h4><ul>" + "".join(error_messages) + "</ul>"

    return final_message