import base64
import binascii
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .catalog import CATEGORIES

Status = Literal["Reported", "In progress", "Resolved"]

SPECIALIZED = {
    "dustbin": r"overflowing bin|dust\s*bin|kachre? daan|कूड़ादान|डस्टबिन",
    "collection": r"garbage (?:truck|vehicle)|kachra gaadi|कचरा गाड़ी",
    "sweeping": r"(?:street )?sweeping|jhaadu|झाड़ू",
    "animal": r"dead animal|mara hua jaanwar|मृत पशु",
    "toilet_power": r"(?:public toilet|सार्वजनिक शौचालय).*(?:no electricity|bijli nahi|बिजली नहीं)",
    "toilet_water": r"(?:public toilet|सार्वजनिक शौचालय).*(?:no water|paani nahi|पानी नहीं)",
    "toilet_blocked": r"(?:public toilet|सार्वजनिक शौचालय).*(?:block|band|बंद)|blocked public toilet",
    "toilet_dirty": r"(?:public toilet|सार्वजनिक शौचालय).*(?:dirty|ganda|गंद)|dirty public toilet",
    "unsafe_manhole": r"unsafe manhole|dangerous manhole|असुरक्षित मैनहोल",
    "open_drain": r"open (?:manhole|drain)|(?:naali|manhole).*(?:khul[ai]|खुल)|खुली नाली|खुला मैनहोल",
    "septic_overflow": r"(?:septic tank|सेप्टिक टैंक).*(?:overflow|बह|bah)",
    "overflow": r"(?:sew(?:age|erage)|storm\s*water|drain|naali|nala|नाली|सीवर).*(?:overflow|bah raha|bah rahi|bahar aa|bhar gaya|(?:road|sadak) (?:par|pe) aa|बह रहा|बह रही|बाहर आ|सड़क पर आ)|sewage on (?:the )?road",
    "stagnant_water": r"stagnant water|standing water|paani jam[aa]*|jama paani|पानी जमा|जमा पानी",
    "septage": r"improper sewage|(?:septic|fecal|faecal) waste|सीवेज का गलत निपटान",
    "debris": r"construction debris|malba|मलबा",
    "burning": r"garbage burning|burning garbage|kachra jal|कचरा जल",
    "open_defecation": r"open defecation|khule me(?:in)? shauch|खुले में शौच",
    "urination": r"public urination|pee spot|सार्वजनिक पेशाब",
    "dirty_spot": r"dirty public spot|गंदा सार्वजनिक स्थल",
}
WASTE = r"(?:\b(?:kach(?:r|ar)a|k(?:u|oo)dh?a|garbage|trash|rubbish)\b|कचरा|क[ूु]ड[़]?ा)"
DRAIN = r"(?:\b(?:naa?l(?:i|ee|a)|drain|gutter)\b|नाली|नाला)"
WASTE_IN_DRAIN = re.compile(
    rf"{DRAIN}\s+(?:me(?:in)?|में)\s+.*{WASTE}|{WASTE}\s+(?:(?:is\s+)?(?:stuck\s+)?in\s+(?:the\s+)?){DRAIN}"
)
BLOCKED_DRAIN = re.compile(rf"(?:blocked|clogged)\s+{DRAIN}|{DRAIN}\s+(?:is\s+)?(?:blocked|clogged|band\b|jam\b|बंद|जाम)")
GENERAL = {
    "garbage": WASTE,
    "drain": DRAIN,
    "streetlight": r"\b(?:street[\s-]?lights?|pole lights?|batti)\b|स्ट्रीट\s*लाइट|बत्ती",
}
REMOVAL = re.compile(
    r"\b(?:remove|delete|hata\s*do|hatao|nahin?\s+hai|not\s+(?:blocked|broken|overflowing)|no\s+(?:garbage|trash)|(?:light|batti)\s+(?:chal rahi hai|works|is working))\b"
    r"|हटा\s*(?:दो|दें)|नहीं\s+है|ठीक\s+है"
)
CORRECTION = re.compile(r"\b(?:nahin?|no|not|actually|instead|sorry|matlab)\b|नहीं|दरअसल|मतलब")
NEGATED_GATE = re.compile(r"^\s*(?:nahin?\b|no\b|नहीं)")
CONFIRM = re.compile(r"(?:haa[nm]?[,. ]+)?submit(?: karo)?|confirm(?: and submit)?|हाँ[, ]+(?:जमा|सबमिट)\s+करो")
SEPARATORS = re.compile(r"[,;।!]+|\b(?:aur|and|but|lekin)\b|\s(?:और|लेकिन)\s")
WORD_NUMBERS = {"ek": 1, "do": 2, "two": 2, "teen": 3, "three": 3, "char": 4, "chaar": 4,
                "four": 4, "paanch": 5, "panch": 5, "five": 5, "das": 10,
                "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5, "पांच": 5, "दस": 10}
NUM = rf"(?:\d{{1,3}}|{'|'.join(WORD_NUMBERS)})"
GATE_NAMES = re.compile(rf"(?:\bgates?\b|गेट)\s*(?:(?:number|नंबर)\s+)?({NUM})(?!\w)")
GATE_SHORT = re.compile(rf"({NUM})(?:\s+(?:ke\s+peeche|के\s+पीछे))?[.!?।\s]*$")
DURATION = re.compile(rf"({NUM})\s*(?:din|days?|दिन)\s*(?:se|से)?(?=\s|[,.।!?]|$)")
SCHOOL = re.compile(r"shiv public school|शिव\s*पब्लिक\s*स्कूल")
EXPLICIT_LANDMARK = re.compile(
    r"(?:\b(?:paa?s\s+ka\s+(?:koi\s+)?nishaa?n(?:i)?|(?:nearby\s+)?landmark)\b"
    r"|पास\s+का\s+(?:कोई\s+)?निशान(?:ी)?|लैंडमार्क)"
    r"(?:\s*[:=]\s*|\s+(?:hai|is|है)\s+|\s+)([^,;.!?।]{2,180}?)"
    r"(?=\s+(?:aur|and|और)\s|[,;.!?।]|$)",
    re.IGNORECASE,
)
LANDMARK = re.compile(
    r"\b(?:near|opposite)\s+([^,.;।]{2,80})(?=[,.;।]|$)"
    r"|(?:^|[,;]\s*)([^,;।]{2,60}?)\s+(?:ke (?:paas|saamne|peeche)|के (?:पास|सामने|पीछे))",
    re.IGNORECASE,
)
LANE_SIDES = {
    "Lane in front of the landmark": (r"saamne|samne|सामने|in front(?: of)?", "सामने वाली गली"),
    "Lane behind the landmark": (r"peeche|piche|पीछे|behind", "पीछे वाली गली"),
}
NAMED_STREET = re.compile(
    r"(?:[^,;.!?।]{1,80}\s+(?:road|street|lane|gali|marg|मार्ग|रोड|गली)"
    r"|(?:road|street|lane|gali|गली)\s+(?:no\.?|number|नंबर)\s+\d{1,3})",
    re.IGNORECASE,
)
VAGUE_STREET = re.compile(r"\b(?:my|this|that|meri|aage|wali|mein|paas)\b|(?:^|\s)(?:मेरी|आगे|वाली|में|पास)(?:\s|$)")
STREET_PREFIX = re.compile(r"^(?:gali ka naam|गली का नाम|(?:the\s+)?street name)\s+(?:(?:is|hai|है)\s+)?", re.IGNORECASE)
MAX_FILE_BYTES = 6 * 1024 * 1024
MAX_EVIDENCE_BYTES = 10 * 1024 * 1024


class FormFields(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)


class Complainant(FormFields):
    full_name: str = Field("", max_length=120)
    mobile: str = Field("", pattern=r"^(?:\+91[ -]?)?(?:[0-9]{10})?$", max_length=14)
    email: str = Field("", max_length=254)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        if value and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address.")
        return value


class Location(FormFields):
    city: str = Field("", max_length=120)
    ward: str = Field("", max_length=40)
    locality: str = Field("", max_length=120)
    street: str = Field("", max_length=180)
    landmark: str = Field("", max_length=180)
    pin: str = Field("", pattern=r"^(?:[0-9]{6})?$")
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    address_attribution: str = Field("", max_length=200)
    address_from_lookup: bool = False

    @model_validator(mode="after")
    def complete_coordinates(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Provide both GPS coordinates or leave both blank.")
        return self


class Details(FormFields):
    title: str = Field("", max_length=180)
    description: str = Field("", max_length=400)
    duration: str = Field("", max_length=100)
    impact: str = Field("", max_length=400)
    requested_action: str = Field("", max_length=400)


class Draft(BaseModel):
    gate: int | None = Field(None, ge=1, le=999)
    issues: list[str] = Field(default_factory=list, max_length=len(CATEGORIES))
    location: Location = Field(default_factory=Location)
    details: dict[str, Details] = Field(default_factory=dict, max_length=len(CATEGORIES))

    @field_validator("issues")
    @classmethod
    def valid_issues(cls, values):
        if any(value not in CATEGORIES for value in values):
            raise ValueError("Choose one of the listed complaint categories.")
        return list(dict.fromkeys(values))

    @model_validator(mode="after")
    def valid_details(self):
        if set(self.details).difference(self.issues):
            raise ValueError("Complaint details must match a selected issue.")
        return self


class Evidence(FormFields):
    name: str = Field(min_length=1, max_length=160)
    media_type: Literal["image/jpeg", "image/png", "image/webp", "video/mp4", "video/webm"]
    data: str = Field(min_length=1, max_length=8 * 1024 * 1024)

    def decode(self):
        try:
            payload = base64.b64decode(self.data, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("Invalid attachment data.") from exc
        signatures = {
            "image/jpeg": payload.startswith(b"\xff\xd8\xff"),
            "image/png": payload.startswith(b"\x89PNG\r\n\x1a\n"),
            "image/webp": payload.startswith(b"RIFF") and payload[8:12] == b"WEBP",
            "video/mp4": payload[4:8] == b"ftyp",
            "video/webm": payload.startswith(b"\x1a\x45\xdf\xa3"),
        }
        if not signatures[self.media_type] or len(payload) > MAX_FILE_BYTES:
            raise ValueError("Attachments must match their file type and be at most 6 MB each.")
        return payload


class InterpretationRequest(BaseModel):
    transcript: str = Field(min_length=1, max_length=1200)
    draft: Draft = Field(default_factory=Draft)


def number(value: str) -> int:
    return int(value) if value.isdigit() else WORD_NUMBERS[value]


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = text.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    return " ".join(text.split())


def find_gate(text: str) -> tuple[int | None, bool]:
    mentions = list(GATE_NAMES.finditer(text))
    if not mentions:
        short = GATE_SHORT.fullmatch(text)
        return (number(short[1]) or None, True) if short else (None, False)
    candidates = [match for match in mentions if not NEGATED_GATE.match(text[match.end():])]
    values = {number(match[1]) for match in candidates}
    if not values:
        return None, True
    if len(values) == 1:
        return values.pop() or None, True
    if CORRECTION.search(text) and not re.search(
        r"\b(?:and|aur)\b|और", text[candidates[-2].end():candidates[-1].start()]
    ):
        return number(candidates[-1][1]) or None, True
    return None, True


def location_ready(draft: Draft) -> bool:
    return bool(draft.location.street or (draft.gate and draft.location.landmark)
                or (draft.location.latitude is not None and draft.location.longitude is not None))


def extract_issue(part: str) -> list[str]:
    specialized = next((key for key, pattern in SPECIALIZED.items() if re.search(pattern, part)), None)
    general = [key for key, pattern in GENERAL.items() if re.search(pattern, part)]
    if WASTE_IN_DRAIN.search(part):
        drain_issue = "drain" if BLOCKED_DRAIN.search(part) else "drain_debris"
        if specialized and CATEGORIES[specialized].team == "Drainage":
            drain_issue = specialized
        return [drain_issue, *[key for key in general if key not in {"garbage", "drain"}]]
    if specialized:
        team = CATEGORIES[specialized].team
        return [specialized, *[key for key in general if CATEGORIES[key].team != team]]
    return general


def relative_lane(text: str, landmark: str) -> str | None:
    reference = rf"(?:{re.escape(normalize(landmark))}|mandir|temple|landmark|मंदिर|वहीं)"
    for lane, (side, _) in LANE_SIDES.items():
        if re.fullmatch(
            rf"(?:{reference}\s+(?:(?:ke|के)\s+)?)?(?:{side})(?:\s+(?:waali|wali|वाली))?"
            rf"(?:\s+(?:gali|गली|lane))?(?:\s+(?:hai|है|mein|में))?[.।!]*",
            text,
        ):
            return lane
        if re.fullmatch(rf"(?:{side})\s+{reference}(?:\s+(?:lane|gali|गली))?[.।!]*", text):
            return lane
    return None


def interpret(request: InterpretationRequest) -> dict:
    text = normalize(request.transcript)
    draft = request.draft
    if CONFIRM.fullmatch(text.strip(" .!?।")):
        return {"draft": draft, "confirm": bool(location_ready(draft) and draft.issues),
                "message": draft_message(draft), "repeat": False}

    gate, has_gate_mention = find_gate(text)
    location = draft.location.model_copy(deep=True)
    raw = " ".join(request.transcript.split())
    if match := EXPLICIT_LANDMARK.search(raw):
        landmark = match[1].strip()
        if landmark and not extract_issue(normalize(landmark)):
            if normalize(landmark) != normalize(location.landmark) and location.street in LANE_SIDES:
                location.street = ""
            location.landmark = landmark
    elif SCHOOL.search(text):
        location.landmark = "Shiv Public School"
    elif not location.landmark and (match := LANDMARK.search(raw)):
        landmark = next(group for group in match.groups() if group)
        if not any(key in normalize(landmark) for key in ("gate", "गेट")) and not extract_issue(normalize(landmark)):
            location.landmark = landmark.strip()
    if location.landmark and (lane := relative_lane(text, location.landmark)):
        location.street = lane
    elif draft.issues and not location_ready(draft) and not has_gate_mention and not extract_issue(text):
        candidate = STREET_PREFIX.sub("", raw.strip(" .!?।"))
        candidate = re.sub(r"\s+(?:hai|है)$", "", candidate, flags=re.IGNORECASE)
        if NAMED_STREET.fullmatch(candidate) and not VAGUE_STREET.search(normalize(candidate)):
            location.street = candidate
    merged_gate = gate if has_gate_mention else draft.gate
    issues = set(draft.issues)
    details = {key: value.model_copy() for key, value in draft.details.items()}
    recognized_issue = False
    mentioned = set()
    durations_by_issue = {}
    for part in SEPARATORS.split(text):
        keys = extract_issue(part)
        if not keys and (mentioned == {"drain"} or issues == {"drain"}) and re.search(
            r"(?:paani|पानी).*(?:bahar aa|overflow|बाहर आ)", part
        ):
            keys = ["overflow"]
            issues.discard("drain")
            details.pop("drain", None)
            mentioned.discard("drain")
        for key in keys:
            recognized_issue = True
            if REMOVAL.search(part):
                issues.discard(key)
                details.pop(key, None)
            else:
                issues.add(key)
                mentioned.add(key)
                if key not in details:
                    details[key] = Details(title=CATEGORIES[key].name, description=part.strip()[:400])
                if len(keys) == 1 and (local_durations := DURATION.findall(part)):
                    if len(set(local_durations)) == 1 or CORRECTION.search(part):
                        durations_by_issue[key] = number(local_durations[-1])
    durations = DURATION.findall(text)
    if durations and (len(set(durations)) == 1 or CORRECTION.search(text)):
        target = mentioned or issues
        if len(target) == 1:
            durations_by_issue[next(iter(target))] = number(durations[-1])
    for key, days in durations_by_issue.items():
        if key in issues:
            entry = details.setdefault(key, Details(title=CATEGORIES[key].name))
            entry.duration = "1 day" if days == 1 else f"{days} days"

    result = Draft(gate=merged_gate, issues=[key for key in CATEGORIES if key in issues],
                   location=location, details=details)
    message = draft_message(result)
    repeat = not (recognized_issue or has_gate_mention or durations or location != draft.location)
    if repeat:
        message = ("I didn’t catch that detail. " + message if result.issues else
                   "I couldn’t identify the issue. Try a short phrase like “naali mein kooda” or choose a category.")
    elif has_gate_mention and gate is None:
        message = "I heard more than one possible gate. Which single gate should this report use?"
    return {"draft": result, "confirm": False, "message": message, "repeat": repeat}


def draft_message(draft: Draft) -> str:
    if not draft.issues:
        return "Describe what needs attention or choose a complaint category."
    if not location_ready(draft):
        if draft.location.landmark == "Shiv Public School" and not draft.gate:
            return "Gate 2 ya Gate 3 ke peeche wali gali?"
        if draft.location.landmark:
            return f"I’ve noted the issue. Is the lane in front of or behind {draft.location.landmark}? You can also enter its name."
        return "Confirm the affected street, landmark and gate, or GPS location."
    return "Review the captured details and confirm the declaration before submitting."


def spoken_draft(draft: Draft, *, repeat: bool = False) -> str:
    if not draft.issues:
        if repeat:
            return "मैं दिक्कत समझ नहीं पाया। छोटे वाक्य में बताइए, जैसे नाली में कूड़ा है।"
        return "अपनी गली की दिक्कत और पास का कोई निशान बताइए।"
    issues = ", ".join(CATEGORIES[key].hindi for key in draft.issues)
    intro = "मैं यह जानकारी समझ नहीं पाया। " if repeat else ""
    landmark = draft.location.landmark
    if not location_ready(draft):
        if landmark == "Shiv Public School":
            return intro + "गेट दो या गेट तीन के पीछे वाली गली?"
        if landmark:
            return f"{intro}{issues}। मैंने नोट कर लिया है। गली {landmark} के सामने है या पीछे? आप गली का नाम भी बता सकते हैं।"
        return f"{intro}{issues}। मैंने नोट कर लिया है। कृपया गली का नाम या पास की कोई पहचान बताइए।"
    gate = f"गेट {draft.gate}। " if draft.gate else ""
    street = draft.location.street
    if landmark and street in LANE_SIDES:
        place = f"{landmark} के {LANE_SIDES[street][1]}"
    else:
        place = ", ".join(filter(None, [street, landmark]))
    address = f"{place}। " if place else ""
    return f"{intro}{address}{gate}{issues}। क्या ये जानकारी सही है?"


def spoken_status(order: dict) -> str:
    label = CATEGORIES[order["issue"]].hindi
    if order["status"] == "Resolved":
        return f"{label} की शिकायत का समाधान हो गया है।"
    if order["status"] == "In progress":
        return f"{label} की शिकायत पर काम चल रहा है।"
    return f"{label} की शिकायत दर्ज है।"
