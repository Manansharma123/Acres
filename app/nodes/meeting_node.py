"""Meeting Booking Node: schedule by saving to CSV and sending confirmation emails via SMTP."""

import asyncio
import hashlib
import smtplib
import csv
import os
from datetime import datetime, timedelta
from typing import Dict, Any, Optional
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path
import re

from app.core.config import get_settings
from app.utils.logger import setup_logger

logger = setup_logger(__name__)
settings = get_settings()


class MeetingNode:
    """Meeting booking node that saves meetings to CSV and sends confirmation emails via SMTP."""

    def __init__(self):
        # Legacy API configuration (kept for backwards compatibility if needed)
        self.api_base_url = getattr(settings, 'MEETING_API_BASE_URL', None)
        self.api_token = getattr(settings, 'MEETING_API_TOKEN', None)

        # No Google Calendar configuration anymore
        self.timezone = getattr(settings, 'DEFAULT_TIMEZONE', 'UTC')

        self.is_initialized = False
        self.booked_meetings = {}  # In-memory cache for idempotency

        # Email configuration - load from settings/environment
        self.smtp_server = getattr(settings, 'SMTP_SERVER', 'smtp.gmail.com')
        self.smtp_port = int(getattr(settings, 'SMTP_PORT', 587))
        self.smtp_email = getattr(settings, 'SMTP_EMAIL', None)
        self.smtp_password = getattr(settings, 'SMTP_PASSWORD', None)
        self.internal_bcc = getattr(settings, 'MEETING_INTERNAL_BCC', None)  # optional internal address

        # Spreadsheet configuration
        self.meetings_file = Path(getattr(settings, 'MEETINGS_FILE', 'meeting_schedules.csv'))
        self._initialize_spreadsheet()

        # Meeting flow state
        self.pending_meetings = {}  # Store partial meeting data during collection process

    def _initialize_spreadsheet(self):
        """Initialize the CSV file for meeting storage if it doesn't exist."""
        try:
            if not self.meetings_file.exists():
                with open(self.meetings_file, 'w', newline='', encoding='utf-8') as file:
                    writer = csv.writer(file)
                    writer.writerow([
                        'Meeting_ID', 'Date_Created', 'User_Email', 'Meeting_Date',
                        'Meeting_Time', 'Purpose', 'Reason', 'Status', 'Confirmation_Code',
                        'Property_Code', 'Additional_Notes'
                    ])
                logger.info("Meeting schedules spreadsheet initialized")
        except Exception as e:
            logger.error(f"Failed to initialize spreadsheet: {str(e)}")

    async def initialize(self):
        """Initialize the Meeting node (no external calendar init)."""
        try:
            logger.info("Initializing Meeting node (email-based booking)...")
            # Validate SMTP credentials presence (we don't attempt a connection here)
            if not (self.smtp_email and self.smtp_password):
                logger.warning("SMTP credentials not fully configured. Email sending may fail.")
            self.is_initialized = True
            logger.info("Meeting node initialization completed")
        except Exception as e:
            logger.error(f"Failed to initialize Meeting node: {str(e)}", exc_info=True)
            raise

    async def _send_meeting_confirmation_email(self, meeting_data: Dict[str, Any]) -> bool:
        """Send meeting confirmation email to the user (runs blocking SMTP in a thread)."""
        try:
            if not self.smtp_email or not self.smtp_password:
                logger.warning("SMTP credentials not configured, skipping email")
                return False

            user_email = meeting_data.get('user_email')
            if not user_email:
                logger.warning("No user email provided, cannot send confirmation")
                return False

            subject = f"Meeting Confirmation - {meeting_data.get('confirmation_code', 'N/A')}"

            html_content = f"""
            <html>
            <body>
                <h2>🗓️ Meeting Confirmation</h2>
                <p>Dear {meeting_data.get('user_name', 'Valued Customer')},</p>
                <p>Your meeting has been scheduled.</p>

                <div style="background-color: #f4f4f4; padding: 15px; border-radius: 5px; margin: 20px 0;">
                    <h3>📋 Meeting Details:</h3>
                    <ul>
                        <li><strong>Confirmation Code:</strong> {meeting_data.get('confirmation_code', 'N/A')}</li>
                        <li><strong>Date:</strong> {meeting_data.get('meeting_date', 'N/A')}</li>
                        <li><strong>Time:</strong> {meeting_data.get('meeting_time', 'N/A')}</li>
                        <li><strong>Purpose:</strong> {meeting_data.get('purpose', 'N/A')}</li>
                        <li><strong>Reason:</strong> {meeting_data.get('reason', 'N/A')}</li>
                        <li><strong>Property:</strong> {meeting_data.get('property_code', 'General Discussion')}</li>
                    </ul>
                </div>

                <p>If you need to reschedule or cancel, please reply to this email with your confirmation code.</p>

                <p>Thank you!<br><strong>PropTek Real Estate Team</strong></p>
            </body>
            </html>
            """

            msg = MIMEMultipart('alternative')
            msg['Subject'] = subject
            msg['From'] = self.smtp_email
            msg['To'] = user_email
            if self.internal_bcc:
                msg['Bcc'] = self.internal_bcc

            html_part = MIMEText(html_content, 'html')
            msg.attach(html_part)

            # Blocking SMTP operations in a thread to keep async loop responsive
            def send():
                server = smtplib.SMTP(self.smtp_server, self.smtp_port, timeout=30)
                try:
                    server.starttls()
                    server.login(self.smtp_email, self.smtp_password)
                    server.sendmail(self.smtp_email, [user_email] + ([self.internal_bcc] if self.internal_bcc else []), msg.as_string())
                finally:
                    server.quit()

            await asyncio.to_thread(send)
            logger.info(f"Meeting confirmation email sent to {user_email}")
            return True

        except Exception as e:
            logger.error(f"Failed to send meeting confirmation email: {str(e)}", exc_info=True)
            return False

    def _save_to_spreadsheet(self, meeting_data: Dict[str, Any]) -> bool:
        """Save meeting details to CSV spreadsheet."""
        try:
            with open(self.meetings_file, 'a', newline='', encoding='utf-8') as file:
                writer = csv.writer(file)
                writer.writerow([
                    meeting_data.get('meeting_id', 'N/A'),
                    datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    meeting_data.get('user_email', 'N/A'),
                    meeting_data.get('meeting_date', 'N/A'),
                    meeting_data.get('meeting_time', 'N/A'),
                    meeting_data.get('purpose', 'N/A'),
                    meeting_data.get('reason', 'N/A'),
                    meeting_data.get('status', 'Scheduled'),
                    meeting_data.get('confirmation_code', 'N/A'),
                    meeting_data.get('property_code', 'N/A'),
                    meeting_data.get('additional_notes', 'N/A')
                ])
            logger.info(f"Meeting saved to spreadsheet: {meeting_data.get('meeting_id')}")
            return True
        except Exception as e:
            logger.error(f"Failed to save meeting to spreadsheet: {str(e)}", exc_info=True)
            return False

    def _generate_idempotency_key(self, user_id: str, project_id: str, date: str, slot: str) -> str:
        """Generate idempotency key for meeting booking."""
        key_data = f"{user_id}_{project_id}_{date}_{slot}"
        return hashlib.sha256(key_data.encode()).hexdigest()

    def _extract_meeting_info(self, query: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Extract meeting details from natural language query with enhanced information collection."""
        query_lower = query.lower()

        # IMPORTANT: Don't treat standalone email addresses as meeting requests
        email_pattern = r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}$'
        if re.match(email_pattern, query.strip()):
            logger.info(f"Query '{query}' is just an email address, not a meeting request")
            return {'is_meeting_request': False}

        # Check if this is a meeting scheduling request
        meeting_keywords = ['schedule', 'book', 'meeting', 'appointment', 'call', 'discuss']
        is_meeting_request = any(keyword in query_lower for keyword in meeting_keywords)

        if not is_meeting_request:
            return {'is_meeting_request': False}

        # Extract property code if mentioned
        property_code = None
        property_match = re.search(r'\b[pP]-?\d+\b', query)
        if property_match:
            property_code = property_match.group().upper()
            if not property_code.startswith('P-'):
                # normalize to P-###
                digits = re.sub(r'\D', '', property_code)
                property_code = f"P-{digits}"

        # Extract time information
        time_patterns = {
            'morning': '09:00AM',
            'afternoon': '02:00PM',
            'evening': '06:00PM',
            'noon': '12:00PM'
        }

        slot = "morning"  # Default
        time_value = "09:00AM"
        for time_word, time_val in time_patterns.items():
            if time_word in query_lower:
                slot = time_word
                time_value = time_val
                break

        # Extract date information
        date_str = self._extract_date(query_lower)

        # Extract initial purpose from query
        purpose = "General Meeting"
        if "seller" in query_lower:
            purpose = "Meeting with Seller"
        elif "buyer" in query_lower:
            purpose = "Meeting with Buyer"
        elif "agent" in query_lower:
            purpose = "Meeting with Agent"
        elif "property" in query_lower or property_code:
            purpose = "Property Discussion"
        elif "consultation" in query_lower:
            purpose = "Consultation Meeting"

        return {
            'is_meeting_request': True,
            'slot': slot,
            'time': time_value,
            'date': date_str,
            'purpose': purpose,
            'property_code': property_code,
            'original_query': query,
            'needs_reason': True,  # Always ask for reason
            'needs_email': True,   # Always ask for email
            'status': 'incomplete'  # Needs more information
        }

    def _extract_date(self, query: str) -> str:
        """Extract date from query text. Defaults to tomorrow if unclear."""
        today = datetime.now()

        # Handle relative dates
        if "tomorrow" in query:
            target_date = today + timedelta(days=1)
        elif "today" in query:
            target_date = today
        elif "next week" in query:
            target_date = today + timedelta(days=7)
        else:
            # Default to tomorrow if no specific date mentioned
            target_date = today + timedelta(days=1)

        return target_date.strftime("%d-%m-%Y")

    async def _book_meeting_via_email(self, meeting_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        "Book" the meeting by generating IDs, saving to CSV, and sending confirmation email.
        Returns a booking result dict.
        """
        try:
            # Generate IDs
            meeting_id = meeting_data.get('meeting_id') or f"MTG_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            confirmation_code = meeting_data.get('confirmation_code') or f"CONF_{hashlib.sha256(meeting_id.encode()).hexdigest()[:8]}"

            # Populate meeting_data fields
            meeting_data['meeting_id'] = meeting_id
            meeting_data['confirmation_code'] = confirmation_code
            meeting_data['status'] = 'confirmed'
            meeting_data['meeting_date'] = meeting_data.get('date', meeting_data.get('meeting_date'))
            meeting_data['meeting_time'] = meeting_data.get('time', meeting_data.get('meeting_time'))

            # Save to CSV
            spreadsheet_saved = self._save_to_spreadsheet(meeting_data)

            # Send confirmation email (async-friendly)
            email_sent = await self._send_meeting_confirmation_email(meeting_data)

            booking_result = {
                'booking_id': meeting_id,
                'status': 'confirmed' if spreadsheet_saved else 'partial',
                'meeting_date': meeting_data['meeting_date'],
                'meeting_time': meeting_data['meeting_time'],
                'purpose': meeting_data.get('purpose', 'General Meeting'),
                'reason': meeting_data.get('reason', 'N/A'),
                'confirmation_code': confirmation_code,
                'email_sent': email_sent,
            }

            logger.info(f"Meeting booked (email flow): {booking_result}")
            return booking_result

        except Exception as e:
            logger.error(f"Error in email-based booking: {str(e)}", exc_info=True)
            return {'error': str(e)}

    async def process_async(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Process meeting booking request with interactive flow for reason and email collection."""
        try:
            query = input_data.get('query', '')
            meta = input_data.get('meta', {})
            context = input_data.get('context', {})
            session_id = context.get('session_id', 'default')

            logger.info(f"Meeting node processing query: '{query}' for session: {session_id}")

            if not query:
                return {
                    'booking_result': None,
                    'error': 'No query provided',
                    'needs_interaction': False
                }

            # Clean up old sessions (older than 1 hour)
            self._cleanup_old_sessions()

            # Check if this is follow-up information (reason or email)
            if self._is_follow_up_info(query, session_id):
                logger.info(f"Processing follow-up for session {session_id}")
                return await self._handle_follow_up_info(query, session_id, context)

            # Extract initial meeting information
            meeting_info = self._extract_meeting_info(query, context)
            logger.info(f"Extracted meeting info: {meeting_info}")

            # Check if this is a meeting request
            if not meeting_info.get('is_meeting_request', False):
                logger.info(f"Not a meeting request for session {session_id}")
                return {
                    'booking_result': None,
                    'message': 'This does not appear to be a meeting scheduling request.',
                    'needs_interaction': False
                }

            # Store partial meeting data and ask for reason
            self.pending_meetings[session_id] = {
                'basic_info': meeting_info,
                'step': 'awaiting_reason',
                'created_at': datetime.now().isoformat(),
                'context': context
            }

            logger.info(f"Created new meeting session {session_id} - MUST collect reason and email")

            # Generate response asking for meeting reason
            response_message = self._generate_reason_request(meeting_info)

            return {
                'booking_result': None,
                'message': response_message,
                'needs_interaction': True,
                'interaction_type': 'reason_collection',
                'meeting_info': meeting_info,
                'session_id': session_id,
                'next_step': 'awaiting_reason'
            }

        except Exception as e:
            logger.error(f"Error in Meeting process_async: {str(e)}", exc_info=True)
            return {
                'booking_result': None,
                'error': str(e),
                'needs_interaction': False
            }

    def _is_follow_up_info(self, query: str, session_id: str) -> bool:
        """Check if this query is providing follow-up information for a pending meeting."""
        is_follow_up = session_id in self.pending_meetings
        logger.info(f"Session {session_id} follow-up check: {is_follow_up}")
        return is_follow_up

    def _cleanup_old_sessions(self):
        """Clean up old meeting sessions to prevent memory leaks."""
        try:
            cutoff_time = datetime.now() - timedelta(hours=1)  # 1 hour cutoff
            sessions_to_remove = []
            for session_id, meeting_data in list(self.pending_meetings.items()):
                created_time = datetime.fromisoformat(meeting_data.get('created_at', '2000-01-01T00:00:00'))
                if created_time < cutoff_time:
                    sessions_to_remove.append(session_id)

            for session_id in sessions_to_remove:
                logger.info(f"Cleaning up old meeting session: {session_id}")
                del self.pending_meetings[session_id]

        except Exception as e:
            logger.error(f"Error cleaning up old sessions: {str(e)}", exc_info=True)

    async def _handle_follow_up_info(self, query: str, session_id: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Handle follow-up information (reason, email) for pending meeting."""
        pending_meeting = self.pending_meetings[session_id]
        current_step = pending_meeting['step']

        if current_step == 'awaiting_reason':
            # Store the reason and ask for email
            pending_meeting['reason'] = query.strip()
            pending_meeting['step'] = 'awaiting_email'

            response_message = (
                f"Thank you for providing the meeting reason: '{query}'\n\n"
                "Please provide your email address to complete the booking."
            )

            return {
                'booking_result': None,
                'message': response_message,
                'needs_interaction': True,
                'interaction_type': 'email_collection',
                'session_id': session_id,
                'next_step': 'awaiting_email'
            }

        elif current_step == 'awaiting_email':
            # Validate email and complete booking
            email = self._extract_email(query)
            if not email:
                return {
                    'booking_result': None,
                    'message': 'Please provide a valid email address.',
                    'needs_interaction': True,
                    'interaction_type': 'email_collection',
                    'session_id': session_id,
                    'next_step': 'awaiting_email'
                }

            # Complete the booking
            pending_meeting['user_email'] = email
            booking_result = await self._complete_meeting_booking(pending_meeting, context)

            # Clean up pending meeting
            del self.pending_meetings[session_id]

            return booking_result

        else:
            return {
                'booking_result': None,
                'error': f'Unknown step: {current_step}',
                'needs_interaction': False
            }

    def _generate_reason_request(self, meeting_info: Dict[str, Any]) -> str:
        """Generate a message asking for the meeting reason."""
        property_context = ""
        if meeting_info.get('property_code'):
            property_context = f" regarding property {meeting_info['property_code']}"

        return (
            f"I'd be happy to schedule a {meeting_info['purpose'].lower()}{property_context} "
            f"for {meeting_info['date']} at {meeting_info['time']}.\n\n"
            "Why do you need this meeting? Please tell me the specific reason."
        )

    def _extract_email(self, text: str) -> Optional[str]:
        """Extract email address from text."""
        email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
        match = re.search(email_pattern, text)
        return match.group() if match else None

    async def _complete_meeting_booking(self, pending_meeting: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        """Complete the meeting booking with all collected information."""
        try:
            basic_info = pending_meeting['basic_info']
            reason = pending_meeting['reason']
            user_email = pending_meeting['user_email']

            # Prepare complete meeting data
            meeting_data = {
                'purpose': basic_info['purpose'],
                'reason': reason,
                'slot': basic_info['slot'],
                'date': basic_info['date'],
                'time': basic_info['time'],
                'user_email': user_email,
                'user_id': context.get('user_id', getattr(settings, 'DEFAULT_USER_ID', 'default_user')),
                'project_id': context.get('project_id', getattr(settings, 'DEFAULT_PROJECT_ID', 'default_project')),
                'property_code': basic_info.get('property_code', ''),
                'additional_notes': f"Meeting scheduled via system. Reason: {reason}",
                'guests': []
            }

            # Add property context if available
            if context.get('sql_result'):
                sql_data = context['sql_result']
                if isinstance(sql_data, dict) and sql_data.get('data'):
                    meeting_data['additional_notes'] += " | Property context available"

            # Book the meeting via email & CSV
            booking_result = await self._book_meeting_via_email(meeting_data)

            if 'error' not in booking_result:
                success_message = (
                    f"✅ Meeting Successfully Scheduled!\n\n"
                    f"📅 Date: {meeting_data['date']}\n"
                    f"🕒 Time: {meeting_data['time']}\n"
                    f"🎯 Purpose: {meeting_data['purpose']}\n"
                    f"📝 Reason: {reason}\n"
                    f"🏠 Property: {meeting_data.get('property_code', 'General Discussion')}\n"
                    f"🔗 Confirmation Code: {meeting_data.get('confirmation_code')}\n\n"
                )

                if booking_result.get('email_sent'):
                    success_message += f"📧 A confirmation email has been sent to {user_email}\n"
                else:
                    success_message += f"⚠️ Email confirmation could not be sent, but the meeting was saved.\n"

                return {
                    'booking_result': booking_result,
                    'message': success_message,
                    'needs_interaction': False,
                    'meeting_data': meeting_data,
                    'confirmation_code': meeting_data.get('confirmation_code'),
                    'email_sent': booking_result.get('email_sent', False)
                }
            else:
                return {
                    'booking_result': booking_result,
                    'message': f"❌ Meeting booking failed: {booking_result.get('error', 'Unknown error')}",
                    'needs_interaction': False,
                    'error': booking_result.get('error')
                }

        except Exception as e:
            logger.error(f"Error completing meeting booking: {str(e)}", exc_info=True)
            return {
                'booking_result': None,
                'message': f"❌ An error occurred while booking your meeting: {str(e)}",
                'needs_interaction': False,
                'error': str(e)
            }

    def _get_time_for_slot(self, slot: str) -> str:
        """Convert slot to specific time."""
        slot_times = {
            'morning': '09:00AM',
            'afternoon': '02:00PM',
            'evening': '06:00PM',
            'noon': '12:00PM'
        }
        return slot_times.get(slot, '09:00AM')

    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Synchronous wrapper for process_async."""
        return asyncio.run(self.process_async(input_data))

    async def cancel_meeting(self, booking_id: str) -> Dict[str, Any]:
        """Cancel a previously booked meeting (local CSV record only)."""
        try:
            # For now, just mark as cancelled in-memory and log (implement CSV update if needed)
            logger.info(f"Cancelling meeting {booking_id} (local record)")
            return {
                'booking_id': booking_id,
                'status': 'cancelled',
                'cancelled_at': datetime.now().isoformat()
            }
        except Exception as e:
            logger.error(f"Error cancelling meeting: {str(e)}", exc_info=True)
            return {'error': str(e)}

    async def reschedule_meeting(self, booking_id: str, new_date: str, new_time: str) -> Dict[str, Any]:
        """Reschedule a previously booked meeting (local-only)."""
        try:
            # For now, just return success (implement CSV update or datastore update if needed)
            logger.info(f"Rescheduling meeting {booking_id} to {new_date} {new_time} (local record)")
            return {
                'booking_id': booking_id,
                'status': 'rescheduled',
                'new_date': new_date,
                'new_time': new_time,
                'rescheduled_at': datetime.now().isoformat()
            }
        except Exception as e:
            logger.error(f"Error rescheduling meeting: {str(e)}", exc_info=True)
            return {'error': str(e)}
