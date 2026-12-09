"""Shared conservative horse/pedigree matching for historical reconciliation.

Normalize formatting only. Different explicit countries, conflicting pedigree
or different canonical provider IDs remain conflicts. Missing IDs can be
linked only using an exact name and both parents; never by name alone.
"""
import re
import unicodedata

POLICY_VERSION = "horse-identity-v2"
_CODES = "IRE|GB|FR|USA|GER|AUS|NZ|IT|ITY|JPN|CAN|POL|SPA|ARG|BRZ|SAF|CHI|UAE|DEN|SWE|NOR|CZE|HUN|AUT|BEL|SUI|SWI|NED|IND|HK|URU|PER|KOR|QA|TUR"
_SUFFIX = re.compile(r"(?:\s*\((" + _CODES + r")\)|\s+(" + _CODES + r"))\s*$", re.I)

def split(value):
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii","ignore").decode().strip().upper()
    match = _SUFFIX.search(text)
    country = (match.group(1) or match.group(2)) if match else ""
    if country == "SWI":
        country = "SUI"
    if country == "IT":
        country = "ITY"
    # A bare trailing IT is ambiguous English text, not sufficient country
    # evidence. Explicit (IT) and unambiguous ITY remain valid country tags.
    if match and match.group(2) and match.group(2).upper() == "IT":
        match = None
        country = ""
    if match:
        text = text[:match.start()]
    return re.sub(r"[^A-Z0-9]", "", text), country

def key(value):
    return split(value)[0]

def conflict_value(a,b):
    na,ca=split(a); nb,cb=split(b)
    return bool(na and nb and (na!=nb or (ca and cb and ca!=cb)))

def pedigree_key(h):
    fields=tuple(key(h.get(k)) for k in ("horse","sire","dam"))
    return fields if all(fields) else None

def identifier(h):
    return str(h.get("horse_id") or h.get("horse_source_id") or "").strip()

def conflict(a,b):
    ia,ib=identifier(a),identifier(b)
    return any(conflict_value(a.get(k),b.get(k)) for k in ("sire","dam")) or bool(ia.startswith("hrs_") and ib.startswith("hrs_") and ia!=ib)

def exact(a,b):
    name=key(a.get("horse")); other=key(b.get("horse"))
    if not name or name!=other or conflict_value(a.get("horse"),b.get("horse")) or conflict(a,b):
        return False
    ia,ib=identifier(a),identifier(b)
    if ia and ia==ib:
        return True
    pa,pb=pedigree_key(a),pedigree_key(b)
    return bool(pa and pa==pb)

def selftest():
    blue={"horse":"Blue Eyed Girl","horse_id":"hrs_412653108","sire":"Blue Bresil","dam":"Atomic Tangerine"}
    archived={"horse":"Blue Eyed Girl (GB)","sire":"Blue Bresil (FR)","dam":"Atomic Tangerine GB"}
    assert exact(blue,archived)
    assert exact(blue,{**archived,"horse_id":"kaggle_12"})
    assert not exact(blue,{**archived,"horse_id":"hrs_999"})
    assert not exact(blue,{**archived,"sire":"Other Sire"})
    assert not exact(blue,{**archived,"dam":None})
    assert not exact(blue,{**archived,"horse":"Other Horse"})
    assert not exact({**blue,"dam":"Atomic Tangerine (IRE)"},archived)
    assert not exact({"horse":""},{"horse":"","horse_id":"hrs_1"})
    assert exact(blue,{"horse":"Blue Eyed Girl","horse_id":blue["horse_id"]})
    assert key("Sergei Prokofiev CAN")==key("Sergei Prokofiev (CAN)")==key("Sergei Prokofiev")
    assert key("Fast Company (IRE)")==key("Fast Company IRE")
    assert key("The Singing Hills GB")==key("The Singing Hills (GB)")
    assert key("D’jo Dela Barriere")==key("D'jo Dela Barriere")
    assert split("Gianetta (SWI)")==split("Gianetta SUI")
    assert key("Gianetta (SWI)")==key("Gianetta")
    assert conflict_value("Gianetta (SWI)","Gianetta (GB)")
    assert key("Moe's Legacy")==key("Moes Legacy")
    assert key("A New Beginning")=="ANEWBEGINNING"
    assert conflict_value("Father (IRE)","Father GB")
    assert not conflict_value("Father","Father GB")
    assert key("Now U Have It")==key("Now U Have It (IRE)")=="NOWUHAVEIT"
    assert split("Example (IT)")==("EXAMPLE","ITY")
    assert exact({"horse":"Now U Have It","horse_id":"hrs_46265422","sire":"Phoenix Of Spain","dam":"Minionette"},{"horse":"Now U Have It (IRE)","sire":"Phoenix Of Spain (IRE)","dam":"Minionette (IRE)"})
    print("HORSE_IDENTITY_POLICY_REGRESSION_OK",POLICY_VERSION,20,flush=True)

if __name__=="__main__":selftest()
