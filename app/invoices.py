from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
import unicodedata


LABELS = {
    "number": r"invoice\s*(?:number|no\.?|#|id)",
    "date": r"(?:invoice\s*)?date(?:\s+of\s+issue)?|issue\s+date",
    "supplier": r"supplier|vendor|seller|from",
    "customer": r"customer|bill(?:ed)?\s*to|buyer|client",
    "subtotal": r"sub[ -]?total|net\s*amount",
    "tax": r"(?:total\s+)?(?:tax|vat|gst)(?:\s*\(?\d{1,2}(?:\.\d+)?\s*%\)?)?(?:\s+(?:total|amount))?",
    "total": r"(?:grand\s+|invoice\s+)?total(?:\s+amount)?(?:\s+due)?|(?:amount|balance)\s+due",
    "currency": r"currency",
}
MONEY = ("subtotal", "tax", "total")
IDENTITY = ("number", "date", "supplier", "customer")
ITEM_KEYS = ("description", "quantity", "unit_price", "amount")
CURRENCIES = r"USD|EUR|GBP|BDT|CAD|AUD|INR|JPY|CHF|SGD|AED|CNY"
# Free-text parties need an explicit separator: "From the desk of ..." is not a supplier.
STRICT_LABELS = {"supplier", "customer"}


def amount(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float):
        # Spreadsheet formulas produce binary artifacts such as 121.00000000000001.
        value = format(value, ".15g") if value == value and abs(value) != float("inf") else ""
    value = re.sub(rf"(?<![A-Za-z])(?:{CURRENCIES})(?![A-Za-z])", "", str(value), flags=re.I)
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
    value = " ".join(str(value or "").split()).rstrip(".")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?", value):
        value = value[:10]
    for pattern in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%B-%Y",
                    "%d %b, %Y", "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y"):
        try:
            return datetime.strptime(value, pattern).date().isoformat()
        except ValueError:
            continue
    # Numeric day/month order is only accepted when one part cannot be a month.
    match = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", value)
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


def usable(key, value):
    """Keep scanning when a labeled line does not hold a value of the expected kind."""
    if key in MONEY:
        return amount(value) is not None
    if key == "date":
        return normalize_date(value) is not None
    if key == "currency":
        return re.fullmatch(r"[A-Za-z]{3}", value.strip()) is not None
    return bool(re.search(r"[^\W_]", value))


def label_match(line):
    for key, pattern in LABELS.items():
        separator = r"\s*[:#=]\s*" if key in STRICT_LABELS else r"(?:\s*[:#=]\s*|\s+)"
        match = re.match(r"^(?:" + pattern + r")" + separator + r"(\S.*)$", line, re.I)
        if match:
            return key, match[1].strip()
        if key in STRICT_LABELS and re.fullmatch(r"(?:" + pattern + r")\s*:", line, re.I):
            return key, None
    return None, None


def from_text(content):
    raw = {}
    items = []
    pending = None
    codes = set()
    for line in content.splitlines():
        line = line.strip().replace("：", ":")
        if not line:
            continue
        codes.update(code.upper() for code in re.findall(rf"(?<![A-Za-z])({CURRENCIES})(?![A-Za-z])", line))
        item = re.match(r"^(?:item|line item)\s*[:|]\s*(.+)$", line, re.I)
        columns = [column.strip() for column in (item[1] if item else line).split("|")]
        if len(columns) == 4 and (item or all(amount(value) is not None for value in columns[1:])):
            items.append(dict(zip(ITEM_KEYS, columns)))
            pending = None
            continue
        key, value = label_match(line)
        if key is None and pending:
            # "Bill to:" on its own line names the party on the following line.
            key, value, pending = pending, line, None
        elif key is not None:
            pending = key if value is None and key not in raw else None
        if key is None or value is None or key in raw or not usable(key, value):
            continue
        if key in MONEY and not raw.get("currency"):
            code = re.search(rf"(?<![A-Za-z])({CURRENCIES})(?![A-Za-z])", value, re.I)
            if code:
                raw["currency"] = code[1]
        raw[key] = value
    if not raw.get("currency") and len(codes) == 1:
        # A single explicit ISO code in the document is evidence; several codes stay ambiguous.
        raw["currency"] = codes.pop()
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
