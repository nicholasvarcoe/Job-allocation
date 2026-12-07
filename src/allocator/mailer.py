"""Sends the proposal by SMTP. Credentials come from environment variables, never from config files."""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage


class MailNotConfigured(RuntimeError):
    pass


def build_message(email_cfg: dict, subject: str, html: str, text: str) -> EmailMessage:
    if not email_cfg.get("to"):
        raise MailNotConfigured("No recipients: set email.to in config/settings.local.yaml")
    if not email_cfg.get("from"):
        raise MailNotConfigured("No sender: set email.from in config/settings.local.yaml")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = email_cfg["from"]
    msg["To"] = ", ".join(email_cfg["to"])
    if email_cfg.get("cc"):
        msg["Cc"] = ", ".join(email_cfg["cc"])
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    return msg


def build_draft(email_cfg: dict, subject: str, html: str, text: str) -> EmailMessage:
    """The same message as build_message, saved as an unsent draft (.eml). Recipients and sender are optional.

    The X-Unsent header makes Outlook open the file as a draft that can be checked, edited and sent by hand.
    """
    msg = EmailMessage()
    msg["Subject"] = subject
    if email_cfg.get("from"):
        msg["From"] = email_cfg["from"]
    if email_cfg.get("to"):
        msg["To"] = ", ".join(email_cfg["to"])
    if email_cfg.get("cc"):
        msg["Cc"] = ", ".join(email_cfg["cc"])
    msg["X-Unsent"] = "1"
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    return msg


def send(email_cfg: dict, msg: EmailMessage) -> None:
    smtp = email_cfg.get("smtp") or {}
    if not smtp.get("host"):
        raise MailNotConfigured("No mail server: set email.smtp.host in config/settings.local.yaml")
    user = os.environ.get(smtp.get("username_env", ""), "")
    password = os.environ.get(smtp.get("password_env", ""), "")
    with smtplib.SMTP(smtp["host"], int(smtp.get("port", 587)), timeout=30) as server:
        if smtp.get("starttls", True):
            server.starttls()
        if user:
            server.login(user, password)
        server.send_message(msg)
