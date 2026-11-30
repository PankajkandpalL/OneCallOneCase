import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, Field

Issue = Literal["garbage", "drain", "streetlight"]
Gate = Literal[2, 3]
Status = Literal["Reported", "In progress", "Resolved"]

ISSUES = {
    "garbage": ("Uncollected garbage", "Sanitation", "कचरा"),
    "drain": ("Blocked drain", "Drainage", "बंद नाली"),
    "streetlight": ("Broken streetlight", "Street Lighting", "खराब स्ट्रीट लाइट"),
}
SPOKEN_STATUSES = {
    "garbage": {
        "Reported": "कचरे की शिकायत दर्ज है।",
        "In progress": "कचरा उठाने का काम चल रहा है।",
        "Resolved": "कचरा उठा लिया गया है।",
    },
    "drain": {
        "Reported": "बंद नाली की शिकायत दर्ज है।",
        "In progress": "नाली की सफाई चल रही है।",
        "Resolved": "नाली साफ कर दी गई है।",
    },
    "streetlight": {
        "Reported": "स्ट्रीट लाइट की शिकायत दर्ज है।",
        "In progress": "स्ट्रीट लाइट की मरम्मत चल रही है।",
        "Resolved": "स्ट्रीट लाइट ठीक कर दी गई है।",
    },
}

ISSUE_PHRASES = {
    "garbage": r"(?:\b(?:kach(?:r|ar)a|garbage|trash|rubbish|overflowing bin)\b|कचरा|कूड़ा)",
    "drain": r"(?:\b(?:naa?l[ai]|drain|gutter)\b|नाली|नाला)",
    "streetlight": r"(?:\b(?:street[\s-]?lights?|pole lights?|batti)\b|स्ट्रीट\s*लाइट|बत्ती)",
}
REMOVAL = re.compile(
    r"\b(?:remove|delete|hata\s*do|hatao|nahin?\s+hai|not\s+(?:blocked|broken|overflowing)|no\s+(?:garbage|trash)|(?:light|batti)\s+(?:chal rahi hai|works|is working))\b"
    r"|हटा\s*(?:दो|दें)|नहीं\s+है|ठीक\s+है"
)
GATE_NUMBER = r"(?:[23]|two|three|do|teen|तीन|दो)"
GATE_NAMES = re.compile(rf"(?:\bgates?\b|गेट)\s*(?:number\s+|नंबर\s+)?({GATE_NUMBER})(?!\w)")
UNKNOWN_GATE = re.compile(r"(?:\bgates?\b|गेट)\s*(?:number\s+|नंबर\s+)?\d+(?!\w)")
GATE_SHORT = re.compile(rf"(?:^|\s)({GATE_NUMBER})(?:\s+(?:ke\s+peeche|के\s+पीछे))?[.!?।\s]*$")
GATE_VALUES = {"2": 2, "two": 2, "do": 2, "दो": 2, "3": 3, "three": 3, "teen": 3, "तीन": 3}
CORRECTION = re.compile(r"\b(?:nahin?|not|actually|instead|sorry)\b|नहीं|दरअसल")
CONFIRM = re.compile(r"(?:haan[, ]+)?submit(?: karo)?|confirm(?: and submit)?|हाँ[, ]+जमा करो|हाँ[, ]+सबमिट करो")
SEPARATORS = re.compile(r"[,;।\n]+|\b(?:aur|and|but|lekin)\b|\s(?:और|लेकिन)\s")


class Draft(BaseModel):
    gate: Gate | None = None
    issues: list[Issue] = Field(default_factory=list, max_length=3)


class InterpretationRequest(BaseModel):
    transcript: str = Field(min_length=1, max_length=1200)
    draft: Draft = Field(default_factory=Draft)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = text.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    return " ".join(text.split())


def find_gate(text: str) -> Gate | None:
    if any(mention.split()[-1] not in {"2", "3"} for mention in UNKNOWN_GATE.findall(text)):
        return None
    candidates = [GATE_VALUES[part] for part in GATE_NAMES.findall(text)]
    if not candidates:
        short = GATE_SHORT.fullmatch(text)
        return GATE_VALUES[short[1]] if short else None
    if len(set(candidates)) == 1 and CORRECTION.search(text):
        # A negated gate alone leaves the location unknown until the resident gives a replacement.
        if re.search(r"(?:\b(?:nahin?|not)\b|नहीं)\s+(?:\bgates?\b|गेट)|(?:\b(?:nahin?|not)\b|नहीं)[.!?।\s]*$", text):
            return None
    if len(set(candidates)) == 1 or CORRECTION.search(text):
        return candidates[-1]
    return None


def interpret(request: InterpretationRequest) -> dict:
    text = normalize(request.transcript)
    draft = request.draft
    if CONFIRM.fullmatch(text.strip(" .!?।")):
        return {
            "draft": draft,
            "confirm": bool(draft.gate and draft.issues),
            "message": draft_message(draft),
        }

    gate = find_gate(text)
    has_gate_mention = bool(GATE_NAMES.search(text) or UNKNOWN_GATE.search(text))
    merged_gate = gate if has_gate_mention or gate else draft.gate
    issues = set(draft.issues)
    recognized_issue = False
    for part in SEPARATORS.split(text):
        for category, pattern in ISSUE_PHRASES.items():
            if not re.search(pattern, part):
                continue
            recognized_issue = True
            # In this context “light nahi jal rahi” describes a broken light.
            if REMOVAL.search(part):
                issues.discard(category)
            else:
                issues.add(category)
    result = Draft(gate=merged_gate, issues=[key for key in ISSUES if key in issues])
    message = draft_message(result)
    if not (recognized_issue or has_gate_mention or gate):
        message = "I couldn’t match that to a change. Try saying the gate or issue again, or edit the draft below."
    return {"draft": result, "confirm": False, "message": message}


def draft_message(draft: Draft) -> str:
    if not draft.issues:
        return "What needs attention? You can report garbage, a blocked drain, or a broken streetlight."
    if not draft.gate:
        return "Gate 2 ya Gate 3 ke peeche wali gali?"
    return "Review the location and issues, then confirm to send the report."


def spoken_draft(draft: Draft) -> str:
    if not draft.issues:
        return "अपनी गली की दिक्कत बताइए। कचरा, बंद नाली, या खराब स्ट्रीट लाइट।"
    if not draft.gate:
        return "गेट दो या गेट तीन के पीछे वाली गली?"
    gate = "दो" if draft.gate == 2 else "तीन"
    issues = ", ".join(ISSUES[key][2] for key in draft.issues)
    return f"शिव पब्लिक स्कूल, गेट {gate} के पीछे। {issues}। क्या यह सही है?"
