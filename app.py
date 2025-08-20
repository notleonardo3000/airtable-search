import os, urllib.parse, requests
from typing import List, Dict, Any, Optional
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

# --- ENV ---
AIRTABLE_TOKEN = os.getenv("AIRTABLE_TOKEN")
BASE_ID = os.getenv("AIRTABLE_BASE_ID")
RAW_TABLES = os.getenv("AIRTABLE_TABLES", "")
API_BASE = f"https://api.airtable.com/v0/{BASE_ID}"

# --- CREATE THE APP ---
app = FastAPI(title="Airtable Search Assistant")

# --- API KEY GATE ---
API_KEY = os.getenv("SEARCH_API_KEY", "")
def check_key(key: str):
    if not API_KEY or key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")

# --- HELPERS ---
def _escape_single_quotes(val: str) -> str:
    return val.replace("'", "\\'")

def get_all_table_names() -> List[str]:
    url = f"https://api.airtable.com/v0/meta/bases/{BASE_ID}/tables"
    headers = {"Authorization": f"Bearer {AIRTABLE_TOKEN}"}
    r = requests.get(url, headers=headers, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"Could not fetch schema. Status {r.status_code}: {r.text}")
    return [t["name"] for t in r.json().get("tables", [])]

def get_table_fields(table: str) -> List[str]:
    """Return all searchable text fields in a table."""
    url = f"https://api.airtable.com/v0/meta/bases/{BASE_ID}/tables"
    headers = {"Authorization": f"Bearer {AIRTABLE_TOKEN}"}
    r = requests.get(url, headers=headers, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"Schema fetch failed. {r.status_code}: {r.text}")
    tables = r.json().get("tables", [])
    for t in tables:
        if t["name"] == table:
            return [
                f["name"] for f in t.get("fields", [])
                if f["type"] in ["singleLineText", "multilineText", "richText", "url", "phoneNumber", "email"]
            ]
    return []

if RAW_TABLES.strip() == "*":
    if not AIRTABLE_TOKEN or not BASE_ID:
        raise RuntimeError("Set AIRTABLE_TOKEN and AIRTABLE_BASE_ID env vars.")
    TABLES = get_all_table_names()
else:
    TABLES = [t.strip() for t in RAW_TABLES.split(",") if t.strip()]

if not AIRTABLE_TOKEN or not BASE_ID or not TABLES:
    raise RuntimeError("Set AIRTABLE_TOKEN, AIRTABLE_BASE_ID, and AIRTABLE_TABLES env vars.")

# --- Formula builders ---
def build_fulltext_formula(q: str, fields: List[str]) -> str:
    q_esc = _escape_single_quotes(q)
    clauses = [f"SEARCH('{q_esc}', {{{f}}})>0" for f in fields]
    return f"OR({', '.join(clauses)})" if clauses else ""

def build_field_filters(filters: Dict[str, str]) -> str:
    parts = []
    for k, v in (filters or {}).items():
        k = k.strip(); v = v.strip()
        if v.startswith("'") and v.endswith("'"):
            parts.append(f"{{{k}}} = {v}")
        else:
            v_esc = _escape_single_quotes(v)
            parts.append(f"SEARCH('{v_esc}', {{{k}}})>0")
    return "AND(" + ", ".join(parts) + ")" if parts else ""

def combine_formula(a: str, b: str) -> str:
    if a and b:
        return f"AND({a}, {b})"
    return a or b

# --- Data fetcher ---
def fetch_all(table: str, formula: Optional[str], fields: Optional[List[str]], limit: int = 100) -> List[Dict[str, Any]]:
    url = f"{API_BASE}/{urllib.parse.quote(table)}"
    headers = {"Authorization": f"Bearer {AIRTABLE_TOKEN}"}
    params: Dict[str, Any] = {"pageSize": 100}
    if formula:
        params["filterByFormula"] = formula
    if fields:
        for f in fields:
            params.setdefault("fields[]", []).append(f)

    out, seen = [], set()
    while True:
        r = requests.get(url, headers=headers, params=params, timeout=30)
        if r.status_code != 200:
            raise HTTPException(status_code=r.status_code, detail=r.text)
        data = r.json()
        for rec in data.get("records", []):
            if rec["id"] not in seen:
                out.append({"table": table, **rec})
                seen.add(rec["id"])
                if len(out) >= limit:
                    return out
        if "offset" in data and len(out) < limit:
            params["offset"] = data["offset"]
        else:
            break
    return out

# --- API schema ---
class AdvancedQuery(BaseModel):
    q: Optional[str] = None
    tables: Optional[List[str]] = None
    fields: Optional[List[str]] = None
    filters: Optional[Dict[str, str]] = None
    limit: int = 100

# --- FastAPI routes ---
@app.get("/health")
def health(key: str = Query(...)):
    check_key(key)
    return {"ok": True, "tables": TABLES}

@app.get("/search")
def search(q: str, table: str, key: str):
    check_key(key)
    url = f"{API_BASE}/{urllib.parse.quote(table)}"
    headers = {"Authorization": f"Bearer {AIRTABLE_TOKEN}"}
    params = {"filterByFormula": f"FIND('{q}', {{Name}})"}
    r = requests.get(url, headers=headers, params=params)
    r.raise_for_status()
    data = r.json()
    results = [{"id": rec["id"], "fields": rec["fields"]} for rec in data.get("records", [])]
    return {"count": len(results), "results": results}

@app.post("/advanced")
def advanced(body: AdvancedQuery, key: str = Query(...)):
    check_key(key)

    tables = body.tables or TABLES
    all_results = []

    for table in tables:
        # auto-discover fields if none specified
        fields = body.fields or get_table_fields(table)
        formula = ""
        if body.q:
            formula = build_fulltext_formula(body.q, fields)
        if body.filters:
            formula = combine_formula(formula, build_field_filters(body.filters))

        recs = fetch_all(table, formula, fields, limit=body.limit)
        all_results.extend(recs)

    return {"count": len(all_results), "results": all_results}
