"""Research consent text. Replace with the version approved by your ethics board
and bump CONSENT_VERSION - participants will be asked to consent again."""
import hashlib

CONSENT_VERSION = "1.0"

# Short consent used by the quick Christmas reading-and-summary activity.
QUICK_CONSENT_VERSION = "xmas-1.0"
QUICK_CONSENT_TEXT = (
    "I agree that my typing in the summary box (key presses, timing, pauses, corrections) and my summary are "
    "recorded for research under a random ID, without my name. If I am under 18, my parent or teacher has said "
    "it is OK. I can stop at any time."
)
VALID_CONSENT_VERSIONS = {CONSENT_VERSION, QUICK_CONSENT_VERSION}

CONSENT_TITLE = "Consent to take part in the Enablid writing study"

CONSENT_BODY = """\
**Purpose.** This study examines how students write (the writing process) and what they write (the
written text). It is a research study; it is not an assessment of you and does not diagnose anything.

**What we record.** Only while you are inside an Enablid writing box, we record each key press and
release with its timing, edits you make (insertions and deletions), pauses, and the text you submit.
We do not record keyboard activity anywhere else, on other pages, or in other applications.
Passwords are never recorded.

**How your data is identified.** Your research data is linked to a random participant ID
(for example ENB-7K3Q9X). Your email address is stored separately, only for logging in, and is not
included in research datasets.

**Who can see it.** You can see your own results. Authorised researchers can see anonymised data.
Data is kept for the retention period approved for this study and then deleted.

**Voluntary participation.** Taking part is voluntary. You can withdraw at any time from your
dashboard, and ask for your data to be deleted, according to the approved research protocol.

**Interpretation.** Results describe patterns in writing behaviour and text features. They are not
measures of intelligence, cognitive ability or mental state.
"""

CONSENT_ITEMS = {
    "read_information": "I have read and understood the information above.",
    "voluntary": "I understand that participation is voluntary and that I can withdraw at any time.",
    "keystroke_recording": "I agree that my keystrokes and their timing are recorded inside the writing tasks.",
    "text_analysis": "I agree that my submitted texts are analysed with language-analysis software.",
    "anonymised_use": "I agree that my anonymised data may be used in research publications and datasets.",
}

REQUIRED_ITEMS = ["read_information", "voluntary", "keystroke_recording", "text_analysis"]


def consent_hash() -> str:
    payload = CONSENT_VERSION + CONSENT_BODY + "".join(f"{k}:{v}" for k, v in CONSENT_ITEMS.items())
    return hashlib.sha256(payload.encode()).hexdigest()
