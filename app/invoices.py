from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
import unicodedata


LABELS = {
    "number": r"invoice\s*(?:number|no\.?|#|id)",
    "date": r"(?:invoice\s+)?date",
    "supplier": r"supplier|vendor|seller|from",
    "customer": r"customer|bill\s+to|buyer|client",
    "subtotal": r"sub[ -]?total|net amount",
    "tax": r"tax(?:\s+(?:total|amount))?|vat|gst",
    "total": r"(?:grand\s+|invoice\s+)?total|amount due",
    "currency": r"currency",
}
MONEY = ("subtotal", "tax", "total")
IDENTITY = ("number", "date", "supplier", "customer")
ITEM_KEYS = ("description", "quantity", "unit_price", "amount")


def amount(value):
    if value is None or isinstance(value, bool):
        return None
    value = re.sub(r"\b(?:USD|EUR|GBP|BDT|CAD|AUD|INR|JPY|CHF|SGD|AED|CNY)\b", "", str(value), flags=re.I)
    value = value.strip().strip("$€£৳₹¥").strip()
    value = re.sub(r"^\((.+)\)$", r"-\1", value)
    if not re.fullmatch(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,4})?", value):
        return None
    try:
        number = Decimal(value.replace(",", ""))
        return format(number, "f") if abs(number) <= Decimal("999999999999") else None
    except InvalidOperation:
        return None


def clean(value, limit=200):
    return str(value).strip()[:limit] or None if isinstance(value, (str, int, float)) and not isinstance(value, bool) else None


def normalize_date(value):
    if isinstance(value, (date, datetime)):
        return value.strftime("%Y-%m-%d")
    value = str(value or "").strip()
    for pattern in ("%Y-%m-%d", "%Y/%m/%d", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            continue
    match = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", value)
    if match:
        first, second, year = map(int, match.groups())
        if first > 12 or second > 12:
            try:
                month, day = sorted((first, second))
                return date(year, month, day).isoformat()
            except ValueError:
                pass
    return None


def normalize(data):
    result = {key: clean(data.get(key)) for key in IDENTITY}
    result["date"] = normalize_date(data.get("date"))
    result.update({key: amount(data.get(key)) for key in MONEY})
    currency = str(data.get("currency") or "").strip().upper()
    result["currency"] = currency if re.fullmatch(r"[A-Z]{3}", currency) else None
    items = data.get("line_items") or []
    result["line_items"] = [
        {"description": clean(item.get("description"), 300),
         **{key: amount(item.get(key)) for key in ITEM_KEYS[1:]}}
        for item in items[:200] if isinstance(item, dict)
    ] if isinstance(items, list) else []
    return result


def field_name(label):
    label = re.sub(r"[_\s]+", " ", str(label)).strip().rstrip(":")
    return next((key for key, pattern in LABELS.items() if re.fullmatch(pattern, label, re.I)), None)


def from_text(content):
    raw = {}
    items = []
    for line in content.splitlines():
        line = line.strip().replace("：", ":")
        item = re.match(r"^(?:item|line item)\s*[:|]\s*(.+)$", line, re.I)
        columns = (item[1] if item else line).split("|")
        if len(columns) == 4 and (item or all(amount(value) is not None for value in columns[1:])):
            items.append(dict(zip(ITEM_KEYS, columns)))
            continue
        for key, pattern in LABELS.items():
            match = re.match(r"^(?:" + pattern + r")(?:\s*[:#=]\s*|\s+)(\S.*)$", line, re.I)
            if not match:
                continue
            value = match[1].strip()
            if key in MONEY and not raw.get("currency"):
                code = re.search(r"\b(USD|EUR|GBP|BDT|CAD|AUD|INR|JPY|CHF|SGD|AED|CNY)\b", value, re.I)
                if code:
                    raw["currency"] = code[1]
            if key not in raw:
                raw[key] = value
            break
    return normalize({**raw, "line_items": items})


def key_for(invoice):
    def key(value):
        return " ".join(unicodedata.normalize("NFKC", value or "").casefold().split())

    serial, supplier = key(invoice["number"]), key(invoice["supplier"])
    return (serial, supplier) if serial and supplier else None


def issue(code, message, field=None):
    return {"code": code, "message": message, "field": field}


def validate(invoice):
    issues = []
    for field in LABELS:
        if invoice[field] is None:
            issues.append(issue("missing_or_invalid", f"{field.title()} is missing or could not be verified.", field))
    decimals = {key: Decimal(invoice[key]) for key in MONEY if invoice[key] is not None}
    for key, value in decimals.items():
        if value < 0:
            issues.append(issue("negative_amount", f"{key.title()} is negative. Verify whether this is a credit note.", key))
    tolerance = Decimal("0.01")
    if len(decimals) == 3 and abs(decimals["subtotal"] + decimals["tax"] - decimals["total"]) > tolerance:
        issues.append(issue("total_mismatch", "Subtotal plus tax does not match the total.", "total"))
    items = invoice["line_items"]
    if not items:
        issues.append(issue("missing_items", "No line items could be verified.", "line_items"))
    amounts = []
    for index, item in enumerate(items, 1):
        if any(item[key] is None for key in ITEM_KEYS):
            issues.append(issue("incomplete_item", f"Line {index} has a missing or invalid value.", "line_items"))
        if item["amount"] is not None:
            amounts.append(Decimal(item["amount"]))
        if all(item[key] is not None for key in ITEM_KEYS[1:]):
            if abs(Decimal(item["quantity"]) * Decimal(item["unit_price"]) - Decimal(item["amount"])) > tolerance:
                issues.append(issue("item_mismatch", f"Line {index} quantity × unit price does not match its amount.", "line_items"))
    if amounts and len(amounts) == len(items) and "subtotal" in decimals:
        if abs(sum(amounts) - decimals["subtotal"]) > tolerance:
            issues.append(issue("subtotal_mismatch", "Line items do not add up to the subtotal.", "subtotal"))
    return issues
