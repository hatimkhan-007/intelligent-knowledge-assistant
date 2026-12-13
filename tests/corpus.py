"""A small test knowledge base written to disk (TXT + multi-page PDF)."""
from pathlib import Path

from tests.pdf_builder import make_pdf

SUPPORT = ("Support Policy\n\nOur support team is available Monday to Friday from 9 AM to 5 PM. "
           "The support team is closed on weekends.\n\nEmail requests are answered within one business day.")
ACCOUNT = ("Account Guide\n\nTo reset a password, open the login page and click Forgot password. "
           "The password reset link is emailed to you and expires after one hour.\n\n"
           "Two-factor authentication is optional. Turn it on under Settings, then Security.")
BILLING = ("Billing Policy\n\nYou can request a refund within 14 days of your first payment. "
           "Refunds are returned to the original payment method within five business days.\n\n"
           "The Pro plan costs 12 dollars per month.")
HANDBOOK_PAGES = [
    ["Student Handbook introduction.", "This handbook explains portal rules for students."],
    ["Late submissions are accepted for up to 48 hours.", "A penalty of 10 percent per day applies to late submissions.",
     "The maximum upload size for assignments is 25 MB."],
    ["Grade appeals must be filed within 7 days of grade publication.",
     "A second teacher reviews every appeal and the decision is final."],
]
# One long document whose facts sit in different chunks (needs chunk_size ~300).
MANUAL = "\n\n".join([
    "Installation. Download the installer from the downloads page and run it as administrator. "
    "The setup wizard checks for free disk space and installs the required drivers. "
    "Restart the computer when the wizard asks you to, otherwise the drivers will not load.",
    "Licensing. Each license key activates exactly two devices and renews every twelve months. "
    "To move a license to a new computer, deactivate the old device in the account dashboard first. "
    "Expired licenses keep read-only access to existing projects for sixty days.",
    "Backups. Automatic backups run every night at 02:00 and are kept for thirty days. "
    "You can also start a manual backup from the Tools menu at any time. "
    "Restoring a backup replaces the current project, so export your latest changes before restoring.",
])


def write_corpus(kb: Path) -> Path:
    kb.mkdir(parents=True, exist_ok=True)
    (kb / "support_policy.txt").write_text(SUPPORT)
    (kb / "account_guide.txt").write_text(ACCOUNT)
    (kb / "billing_policy.txt").write_text(BILLING)
    (kb / "long_manual.txt").write_text(MANUAL)
    (kb / "handbook.pdf").write_bytes(make_pdf(HANDBOOK_PAGES, header="Student Handbook 2026", footer=True))
    return kb
