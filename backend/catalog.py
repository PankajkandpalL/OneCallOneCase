from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Category:
    name: str
    team: str
    hindi: str
    id: int | None = None


# Swachhata API v2.2, category list. Local-only categories have no official ID.
CATEGORIES = {
    "garbage": Category("Garbage dump", "Sanitation", "कचरा", 3),
    "dustbin": Category("Uncleaned dustbin", "Sanitation", "भरा हुआ कूड़ादान", 2),
    "collection": Category("Missed garbage collection", "Sanitation", "कचरा गाड़ी नहीं आई", 4),
    "sweeping": Category("Street sweeping needed", "Sanitation", "सड़क की सफाई", 5),
    "animal": Category("Dead animal removal", "Sanitation", "मृत पशु", 1),
    "toilet_power": Category("Public toilet without electricity", "Sanitation", "सार्वजनिक शौचालय में बिजली नहीं", 6),
    "toilet_water": Category("Public toilet without water", "Sanitation", "सार्वजनिक शौचालय में पानी नहीं", 7),
    "toilet_blocked": Category("Blocked public toilet", "Sanitation", "बंद सार्वजनिक शौचालय", 8),
    "toilet_dirty": Category("Dirty public toilet", "Sanitation", "गंदा सार्वजनिक शौचालय", 9),
    "open_drain": Category("Open manhole or drain", "Drainage", "खुली नाली या मैनहोल", 10),
    "overflow": Category("Sewerage or stormwater overflow", "Drainage", "नाली का पानी बह रहा है", 11),
    "stagnant_water": Category("Stagnant water in a public area", "Drainage", "जमा पानी", 12),
    "septage": Category("Improper sewage waste disposal", "Drainage", "सीवेज का गलत निपटान", 13),
    "debris": Category("Construction debris", "Sanitation", "निर्माण का मलबा", 14),
    "burning": Category("Garbage burning", "Sanitation", "कचरा जलाना", 15),
    "open_defecation": Category("Open defecation", "Sanitation", "खुले में शौच", 16),
    "septic_overflow": Category("Septic tank overflow", "Drainage", "सेप्टिक टैंक का पानी बह रहा है", 26),
    "urination": Category("Public urination spot", "Sanitation", "सार्वजनिक पेशाब स्थल", 27),
    "dirty_spot": Category("Dirty public spot", "Sanitation", "गंदा सार्वजनिक स्थल", 28),
    "unsafe_manhole": Category("Unsafe manhole entry", "Drainage", "असुरक्षित मैनहोल प्रवेश", 29),
    "drain_debris": Category("Garbage in drain", "Drainage", "नाली में कूड़ा"),
    "drain": Category("Blocked drain", "Drainage", "बंद नाली"),
    "streetlight": Category("Broken streetlight", "Street Lighting", "खराब स्ट्रीट लाइट"),
}


def public_catalog():
    return [
        {"key": key, **{k: v for k, v in asdict(category).items() if k != "hindi"}}
        for key, category in CATEGORIES.items()
    ]
