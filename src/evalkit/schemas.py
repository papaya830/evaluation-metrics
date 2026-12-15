"""The schema ids and versions of what evalkit writes and reads. A version is an integer; a change that only adds keys keeps it, a change that renames or removes a key raises it.

Four documents carry their own `schema` and `schema_version` keys, first in the document:
- report: every record of report.json (the file is a bare list, so it has no top-level object to carry a version);
- physics_ib: each physics block inside a record (`result.physics_ib.<controller>`);
- gap_curves: gap_curves.json;
- page_data: the data of the metrics page.
A document without them was written before this existed and is read as it always was; a document of a NEWER version than this evalkit reads, or of another schema, is refused with
the versions in the message."""
from __future__ import annotations

FAMILIES = {"report": ("interaction-eval.report", 1), "physics_ib": ("interaction-eval.physics-ib", 1), "gap_curves": ("interaction-eval.gap-curves", 1),
            "page_data": ("interaction-eval.page-data", 1)}
REPORT_SCHEMA, REPORT_VERSION = FAMILIES["report"]
REPORT_SCHEMA_ID = f"{REPORT_SCHEMA}.v{REPORT_VERSION}"
RULES_VERSION = 1            # the `rules_version` of a rules file (evalkit.rules)


def schema_id(family: str) -> str:
    name, version = FAMILIES[family]
    return f"{name}.v{version}"


def stamp(family: str) -> dict:
    """The two keys a document of this family starts with."""
    return {"schema": schema_id(family), "schema_version": FAMILIES[family][1]}


def check(doc: dict, family: str, where: str) -> None:
    """Raise ValueError when `doc` says it is another schema or a newer version than this evalkit reads; a document with neither key is a legacy document and passes."""
    if "schema" not in doc and "schema_version" not in doc:
        return
    name, supported = FAMILIES[family]
    sid, ver = doc.get("schema"), doc.get("schema_version")
    if not isinstance(sid, str) or not sid.startswith(name + ".v"):
        raise ValueError(f"{where}: a {family} document has schema {sid!r}, not {name}.vN")
    if not isinstance(ver, int) or isinstance(ver, bool) or sid != f"{name}.v{ver}":
        raise ValueError(f"{where}: a {family} document's schema {sid!r} and schema_version {ver!r} disagree")
    if ver > supported:
        raise ValueError(f"{where}: the {family} document is schema version {ver}, this evalkit reads up to version {supported}: update interaction-eval")


def report_stamp() -> dict:
    return stamp("report")


def check_report_record(rec: dict, where: str = "report.json") -> None:
    """A report.json record and the physics blocks inside it."""
    check(rec, "report", where)
    for ctl, block in ((rec.get("result") or {}).get("physics_ib") or {}).items():
        if isinstance(block, dict):
            check(block, "physics_ib", f"{where} (physics_ib {ctl})")
