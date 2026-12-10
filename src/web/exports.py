import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import UUID, uuid4

from src.models.recipe import Conflict, CookbookError, NotFound
from src.repositories.files import atomic_write, filename_slug, within


@dataclass(frozen=True)
class Export:
    id: UUID
    status: Literal["rendering", "ready", "failed"]
    filename: str
    message: str | None = None

    def document(self) -> dict:
        return {**asdict(self), "id": str(self.id)}


class ExportQueue:
    def __init__(self, directory: Path):
        self.directory = directory
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cookbook-pdf")
        self._lock = Lock()
        self._jobs: dict[UUID, Export] = {}

    def start(self, title: str, build: Callable[[], bytes]) -> Export:
        with self._lock:
            if any(job.status == "rendering" for job in self._jobs.values()):
                raise Conflict("An export is already running. Wait for it to finish.")
            if len(self._jobs) >= 32:
                del self._jobs[next(iter(self._jobs))]
            job_id = uuid4()
            name = filename_slug(title, fallback="cookbook")[:65]
            job = Export(job_id, "rendering", f"{name}--{job_id.hex[:12]}.pdf")
            self._jobs[job_id] = job
            self._executor.submit(self._run, job, build)
            return job

    def _run(self, job: Export, build: Callable[[], bytes]) -> None:
        try:
            content = build()
            atomic_write(within(self.directory, job.filename), content, replace=False)
        except (ValueError, OSError, RuntimeError) as exc:
            result = replace(job, status="failed", message=str(exc))
        except Exception:
            logging.getLogger(__name__).exception("PDF export failed")
            result = replace(job, status="failed", message="PDF export failed. See the server log for details.")
        else:
            result = replace(job, status="ready")
        with self._lock:
            self._jobs[job.id] = result

    def get(self, job_id: UUID) -> Export:
        with self._lock:
            if job_id not in self._jobs:
                raise NotFound("This export is outside the current app session.")
            return self._jobs[job_id]

    def file(self, job_id: UUID) -> Path:
        job = self.get(job_id)
        if job.status != "ready":
            raise CookbookError("The PDF is available when the export finishes.")
        path = within(self.directory, job.filename)
        if not path.is_file():
            raise NotFound("The exported PDF was moved or removed.")
        return path

    def close(self) -> None:
        self._executor.shutdown(wait=True)
