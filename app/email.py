import os
import base64
from email.message import EmailMessage
from jinja2 import select_autoescape
from dotenv import load_dotenv
from googleapiclient.discovery import build
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from jinja2 import Environment, FileSystemLoader

# Load .env values
load_dotenv()

GMAIL_CLIENT_ID = os.getenv("GMAIL_CLIENT_ID")
GMAIL_CLIENT_SECRET = os.getenv("GMAIL_CLIENT_SECRET")
GMAIL_REFRESH_TOKEN = os.getenv("GMAIL_REFRESH_TOKEN")
EMAIL_SENDER = os.getenv("EMAIL_SENDER") or "no-reply@WIMIA.com"
EMAIL_SENDER_NAME = "WIMIA Team"  # or os.getenv("EMAIL_SENDER_NAME")

env = Environment(loader=FileSystemLoader(os.path.join(os.path.dirname(__file__), "email_templates")), autoescape=select_autoescape(["html"]))

def render_email_template(template_name, **kwargs):
    try:
        template = env.get_template(template_name)
        return template.render(**kwargs)
    except Exception as e:
        print(f"Template rendering error: {e}")
        raise

def send_email(to_email, subject, template_name, reply_to=None, **kwargs):
    # Staging never contacts Gmail or sends external email.
    if os.getenv("WIMIA_PREVIEW_MODE") == "1":
        print("Preview mode: outgoing email is disabled.")
        return False
    creds = Credentials(
        token=None,
        client_id=GMAIL_CLIENT_ID,
        client_secret=GMAIL_CLIENT_SECRET,
        refresh_token=GMAIL_REFRESH_TOKEN,
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/gmail.send"]
    )

    # Refresh the access token if it's expired
    if creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception as e:
            print(f"❌ Failed to refresh token: {e}")
            return False

    try:
        service = build("gmail", "v1", credentials=creds)

        html_body = render_email_template(template_name, **kwargs)
        subject = subject.replace("\n", "").replace("\r", "")

        message = EmailMessage()
        message["From"] = f"{EMAIL_SENDER_NAME} <{EMAIL_SENDER}>"
        message["To"] = to_email
        message["Subject"] = subject
        if reply_to:
            message["Reply-To"] = reply_to
        message.set_content("Open this message in an HTML-capable email client to view your itinerary.")
        message.add_alternative(html_body, subtype="html")
        raw_message = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")

        service.users().messages().send(userId="me", body={"raw": raw_message}).execute()
        print(f"✅ Email sent to {to_email}")
        return True

    except Exception as e:
        print(f"❌ Error sending email: {e}")
        return False