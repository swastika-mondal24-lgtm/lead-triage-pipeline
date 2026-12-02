"""Reading uploaded CSV files and writing safe CSV exports."""
import csv
import io

from app.core.errors import ApiError
from app.services.intake import MAX_RAW_TEXT_CHARS, normalize_source

MAX_UPLOAD_BYTES = 1_000_000
MAX_DATA_ROWS = 100
REQUIRED_COLUMNS = {"source", "raw_text"}
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def decode_upload(data: bytes) -> str:
    if not data.strip():
        raise ApiError(400, "empty_file", "The CSV file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ApiError(413, "file_too_large", f"CSV must be under {MAX_UPLOAD_BYTES // 1000} KB.")
    try:
        text = data.decode("utf-8-sig")  # utf-8-sig also removes Excel's invisible BOM
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")  # older Excel exports on Windows
    return text.replace("\x00", "")


def parse_leads_csv(data: bytes) -> list[dict]:
    """Return one dict per data row: row_number, source, raw_text, external_id, valid, error.

    The whole file is refused (400) only when it cannot be a leads file at all
    (empty, unreadable, missing columns, too many rows). Otherwise every bad row is
    isolated and reported, and the good rows still go through.
    """
    reader = csv.reader(io.StringIO(decode_upload(data), newline=""))
    try:
        header = next(reader)
    except StopIteration:
        raise ApiError(400, "empty_file", "The CSV file is empty.") from None
    except csv.Error as exc:
        raise ApiError(400, "invalid_csv", f"Could not read the CSV header: {exc}") from None

    columns = [h.strip().lower() for h in header]
    missing = REQUIRED_COLUMNS - set(columns)
    if missing:
        raise ApiError(400, "missing_columns",
                       f"Missing required column(s): {', '.join(sorted(missing))}. "
                       "Expected headers: source, raw_text, optional external_id.", "header")
    index = {name: columns.index(name) for name in ("source", "raw_text", "external_id") if name in columns}

    rows: list[dict] = []
    line = 1
    while True:
        try:
            cells = next(reader)
        except StopIteration:
            break
        except csv.Error as exc:
            line += 1
            rows.append({"row_number": line, "source": None, "raw_text": None, "external_id": None,
                         "valid": False, "error": f"unreadable row: {exc}"})
            continue
        line = reader.line_num
        if not any(cell.strip() for cell in cells):
            continue  # skip blank lines silently
        if len(rows) >= MAX_DATA_ROWS:
            raise ApiError(400, "too_many_rows", f"A file may hold at most {MAX_DATA_ROWS} leads. Split it into smaller files.")

        def cell(name: str) -> str:
            i = index.get(name)
            return cells[i].strip() if i is not None and i < len(cells) else ""

        raw_text = cell("raw_text")
        row = {"row_number": line, "source": normalize_source(cell("source")), "raw_text": raw_text,
               "external_id": cell("external_id")[:200] or None, "valid": True, "error": None}
        if len(cells) > len(columns):
            row.update(valid=False, error=f"row has {len(cells)} cells but the header has {len(columns)} "
                                          "(probably an unquoted comma)")
        elif not raw_text:
            row.update(valid=False, error="raw_text is empty")
        elif len(raw_text) > MAX_RAW_TEXT_CHARS:
            row.update(valid=False, error=f"raw_text is longer than {MAX_RAW_TEXT_CHARS} characters")
        rows.append(row)

    if not rows:
        raise ApiError(400, "no_rows", "The CSV has a header but no lead rows.")
    return rows


def safe_cell(value) -> str:
    """Stop spreadsheet formula injection: a cell starting with = + - @ is shown as text, not run."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(FORMULA_PREFIXES) else text


def to_csv(header: list[str], rows: list[list]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        writer.writerow([safe_cell(v) for v in row])
    return buffer.getvalue()