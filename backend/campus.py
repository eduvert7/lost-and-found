"""The frontend form sends free-text location and has no category field,
but the report requires a fixed campus location list and categories.
This module bridges the two without touching the frontend."""
from difflib import get_close_matches

LOCATIONS = [
    "Central Library", "CSE Lab 2", "Computer Lab", "Block A", "Block B",
    "Block C", "Block D", "Cafeteria", "Auditorium", "Parking Area",
    "Hostel", "Sports Ground", "Classroom", "Other",
]
CATEGORIES = ["Electronics", "Accessories", "Documents", "Stationery",
              "Bags", "Clothing", "Other"]

_LOC_ALIASES = {
    "library": "Central Library", "central library": "Central Library",
    "canteen": "Cafeteria", "cafeteria": "Cafeteria", "mess": "Cafeteria",
    "parking": "Parking Area", "parking lot": "Parking Area",
    "ground": "Sports Ground", "playground": "Sports Ground",
    "audi": "Auditorium", "hostel": "Hostel",
    "cse lab": "CSE Lab 2", "cse lab 2": "CSE Lab 2", "lab": "Computer Lab",
    "classroom": "Classroom", "class": "Classroom",
}

_CAT_KEYWORDS = {
    "Electronics": ["calculator", "earbud", "airpod", "headphone", "earphone",
                    "charger", "phone", "laptop", "mouse", "pendrive", "usb",
                    "power bank", "cable", "watch", "tablet"],
    "Accessories": ["wallet", "bottle", "flask", "glasses", "spectacle", "keys",
                    "key", "umbrella", "ring", "bracelet", "purse", "belt"],
    "Documents": ["id card", "card", "licence", "license", "certificate",
                  "passport", "document", "marksheet", "ticket"],
    "Stationery": ["pen", "notebook", "book", "diary", "file", "folder",
                   "pencil", "register"],
    "Bags": ["bag", "backpack", "pouch", "lunchbox", "tiffin"],
    "Clothing": ["jacket", "hoodie", "sweater", "scarf", "cap", "shawl", "shirt"],
}


def normalize_location(text):
    t = (text or "").strip().lower()
    if not t:
        return "Other"
    for loc in LOCATIONS:
        if loc.lower() == t:
            return loc
    if t in _LOC_ALIASES:
        return _LOC_ALIASES[t]
    for alias, loc in sorted(_LOC_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if alias in t:
            return loc
    for loc in LOCATIONS:                       # "block c, 2nd floor"
        if loc.lower() != "other" and loc.lower() in t:
            return loc
    close = get_close_matches(t, [l.lower() for l in LOCATIONS], n=1, cutoff=0.75)
    if close:
        return next(l for l in LOCATIONS if l.lower() == close[0])
    return "Other"


def infer_category(name, description=""):
    text = f"{name} {description}".lower()
    name_l = (name or "").lower()
    for source in (name_l, text):               # trust the item name first
        for cat, words in _CAT_KEYWORDS.items():
            if any(w in source for w in words):
                return cat
    return "Other"
