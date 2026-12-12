"""Milestone 6: Application tracker interface and idempotent Excel (openpyxl) backend."""

from datetime import date, timedelta
from enum import Enum
from pathlib import Path
from typing import Protocol

from openpyxl import Workbook, load_workbook
from pydantic import BaseModel, Field


class ApplicationStatus(str, Enum):
    SAVED = "Saved"
    APPLIED = "Applied"
    INTERVIEW = "Interview"
    REJECTED = "Rejected"
    OFFER = "Offer"


class ApplicationRecord(BaseModel):
    """Single tracked job application row."""

    date: str = Field(default_factory=lambda: date.today().isoformat())
    company: str
    role: str
    jd_link: str
    location: str = ""
    match_score: float = Field(ge=0.0, le=100.0)
    verdict: str
    resume_file: str = ""
    status: ApplicationStatus = ApplicationStatus.SAVED
    follow_up_date: str = Field(
        default_factory=lambda: (date.today() + timedelta(days=7)).isoformat()
    )
    notes: str = ""


class ApplicationTracker(Protocol):
    """Interface for application trackers (Excel now, Google Sheets swappable)."""

    def upsert(self, record: ApplicationRecord) -> ApplicationRecord:
        ...

    def update_status(
        self, jd_link: str, status: ApplicationStatus, notes: str | None = None
    ) -> ApplicationRecord:
        ...

    def list_records(self) -> list[ApplicationRecord]:
        ...


_COLUMNS = [
    "date",
    "company",
    "role",
    "jd_link",
    "location",
    "match_score",
    "verdict",
    "resume_file",
    "status",
    "follow_up_date",
    "notes",
]


class ExcelApplicationTracker:
    """Idempotent Excel-backed application tracker using openpyxl."""

    def __init__(self, path: Path | str = Path("outputs/applications.xlsx")) -> None:
        self.path = Path(path)

    def _load_or_create(self) -> Workbook:
        if self.path.exists():
            return load_workbook(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        wb = Workbook()
        ws = wb.active
        ws.title = "Applications"
        ws.append(_COLUMNS)
        return wb

    def _save(self, wb: Workbook) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            wb.save(self.path)
        except OSError as exc:
            raise RuntimeError(f"Failed to write tracker workbook '{self.path}': {exc}") from exc

    def _row_values(self, record: ApplicationRecord) -> list[object]:
        return [
            record.date,
            record.company,
            record.role,
            record.jd_link,
            record.location,
            round(record.match_score, 2),
            record.verdict,
            record.resume_file,
            record.status.value,
            record.follow_up_date,
            record.notes,
        ]

    def upsert(self, record: ApplicationRecord) -> ApplicationRecord:
        """Insert a new row or update the existing row matching jd_link."""
        wb = self._load_or_create()
        ws = wb.active
        link_col = _COLUMNS.index("jd_link") + 1
        values = self._row_values(record)

        target_row: int | None = None
        for r in range(2, ws.max_row + 1):
            if str(ws.cell(row=r, column=link_col).value or "").strip() == record.jd_link.strip():
                target_row = r
                break

        if target_row is None:
            ws.append(values)
        else:
            for c_idx, val in enumerate(values, start=1):
                ws.cell(row=target_row, column=c_idx, value=val)

        self._save(wb)
        return record

    def update_status(
        self, jd_link: str, status: ApplicationStatus, notes: str | None = None
    ) -> ApplicationRecord:
        """Update status (and optionally notes) for an existing jd_link."""
        wb = self._load_or_create()
        ws = wb.active
        link_col = _COLUMNS.index("jd_link") + 1
        status_col = _COLUMNS.index("status") + 1
        notes_col = _COLUMNS.index("notes") + 1

        for r in range(2, ws.max_row + 1):
            if str(ws.cell(row=r, column=link_col).value or "").strip() == jd_link.strip():
                ws.cell(row=r, column=status_col, value=status.value)
                if notes is not None:
                    ws.cell(row=r, column=notes_col, value=notes)
                self._save(wb)
                return self._row_to_record(ws, r)

        raise KeyError(f"No application found with jd_link='{jd_link}'")

    def _row_to_record(self, ws: object, row_idx: int) -> ApplicationRecord:
        data = {
            col: ws.cell(row=row_idx, column=c_idx).value  # type: ignore[attr-defined]
            for c_idx, col in enumerate(_COLUMNS, start=1)
        }
        return ApplicationRecord(
            date=str(data["date"] or ""),
            company=str(data["company"] or ""),
            role=str(data["role"] or ""),
            jd_link=str(data["jd_link"] or ""),
            location=str(data["location"] or ""),
            match_score=float(data["match_score"] or 0.0),
            verdict=str(data["verdict"] or ""),
            resume_file=str(data["resume_file"] or ""),
            status=ApplicationStatus(str(data["status"] or ApplicationStatus.SAVED.value)),
            follow_up_date=str(data["follow_up_date"] or ""),
            notes=str(data["notes"] or ""),
        )

    def list_records(self) -> list[ApplicationRecord]:
        if not self.path.exists():
            return []
        wb = load_workbook(self.path)
        ws = wb.active
        return [self._row_to_record(ws, r) for r in range(2, ws.max_row + 1)]
