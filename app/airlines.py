"""Official carrier check-in destinations. HTTPS links allow OS-supported app handoff."""
import re
from urllib.parse import urlsplit

# Exact normalized aliases avoid guessing a carrier from a partial match.
CARRIERS = (
    (("american", "american airlines", "aa", "aal"), "https://www.aa.com/reservation/flightCheckInViewReservationsAccess.do"),
    (("delta", "delta air lines", "delta airlines", "dl", "dal"), "https://www.delta.com/my-trips/search"),
    (("united", "united airlines", "ua", "ual"), "https://www.united.com/en/us/checkin"),
    (("southwest", "southwest airlines", "wn", "swa"), "https://www.southwest.com/air/check-in/"),
    (("jetblue", "jet blue", "jetblue airways", "b6"), "https://checkin.jetblue.com/"),
    (("alaska", "alaska airlines", "as", "asa"), "https://www.alaskaair.com/content/about-us/help-contact"),
    (("spirit", "spirit airlines", "nk"), "https://www.spirit.com/"),
    (("frontier", "frontier airlines", "f9"), "https://www.flyfrontier.com/travel/my-trips/manage-trip?mobile=true"),
    (("air canada", "ac"), "https://www.aircanada.com/home/ca/en/aco/checkin"),
    (("qantas", "qantas airways", "qf"), "https://www.qantas.com/en-au/manage-booking/check-in"),
    (("virgin australia", "va"), "https://www.virginaustralia.com/au/en/travel-info/bookings/check-in/"),
    (("british airways", "ba"), "https://www.britishairways.com/travel/olcilandingpageauthreq/public/en_us"),
)
LINKS = {alias: url for aliases, url in CARRIERS for alias in aliases}


def valid_checkin_url(value):
    """Only HTTPS links without embedded credentials or control characters."""
    if not value or len(value) > 500 or any(c.isspace() or ord(c) < 32 for c in value) or "\\" in value:
        return False
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and bool(url.hostname) and "." in url.hostname
                and not url.username and not url.password and url.port in (None, 443))
    except ValueError:
        return False


def airline_checkin(flight):
    custom = (flight.checkin_url or "").strip()
    if valid_checkin_url(custom):
        return custom
    name = re.sub(r"[^a-z0-9]+", " ", (flight.flight_airline or "").casefold()).strip()
    return LINKS.get(name)
