"""The schema ids and versions of what evalkit writes and reads. A version is an integer; a change that only adds keys keeps it, a change that renames or removes a key raises it.

report.json is a list of run records (it has no top-level object to carry a version), so each record carries its own `schema` and `schema_version`. A record without them was
written before this existed and is read as it always was; a record of a NEWER version than this evalkit reads is refused, with the versions in the message."""
from __future__ import annotations

REPORT_SCHEMA = "interaction-eval.report"
REPORT_VERSION = 1
REPORT_SCHEMA_ID = f"{REPORT_SCHEMA}.v{REPORT_VERSION}"
RULES_VERSION = 1            # the `rules_version` of a rules file (evalkit.rules)


def report_stamp() -> dict:
    """The two keys every report.json record starts with."""
    return {"schema": REPORT_SCHEMA_ID, "schema_version": REPORT_VERSION}


def check_report_record(rec: dict, where: str = "report.json") -> None:
    """Raise ValueError when `rec` says it is another schema or a newer version than this evalkit reads; a record with neither key is a legacy record and passes."""
    if "schema" not in rec and "schema_version" not in rec:
        return
    sid, ver = rec.get("schema"), rec.get("schema_version")
    if not isinstance(sid, str) or not sid.startswith(REPORT_SCHEMA + ".v"):
        raise ValueError(f"{where}: a record has schema {sid!r}, not {REPORT_SCHEMA}.vN")
    if not isinstance(ver, int) or isinstance(ver, bool) or sid != f"{REPORT_SCHEMA}.v{ver}":
        raise ValueError(f"{where}: a record's schema {sid!r} and schema_version {ver!r} disagree")
    if ver > REPORT_VERSION:
        raise ValueError(f"{where}: the report is schema version {ver}, this evalkit reads up to version {REPORT_VERSION}: update interaction-eval")
