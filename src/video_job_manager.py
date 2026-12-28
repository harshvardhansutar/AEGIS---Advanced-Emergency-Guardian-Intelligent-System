import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path


class VideoJobManager:
    """Owns uploaded-video metadata and runs analysis in a bounded queue."""

    def __init__(self, max_workers=1, data_file="data/video_jobs.json"):
        self._data_file = data_file
        self._lock = threading.RLock()
        self.jobs, self.uploads = self._load_state()
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="video-analysis"
        )

    @staticmethod
    def _timestamp():
        return datetime.now(timezone.utc).isoformat()

    def _load_state(self):
        try:
            with open(self._data_file, "r", encoding="utf-8") as file:
                state = json.load(file)
            jobs = state.get("jobs", {})
            uploads = state.get("uploads", {})
            # Recover any jobs interrupted by a prior server shutdown/restart
            for job in jobs.values():
                if job.get("status") in ("PROCESSING", "QUEUED"):
                    job["status"] = "FAILED"
                    job["error"] = "Interrupted by server restart - please re-run analysis."
            return jobs, uploads
        except (FileNotFoundError, json.JSONDecodeError):
            return {}, {}

    def _save_state(self):
        data_directory = Path(self._data_file).parent
        data_directory.mkdir(parents=True, exist_ok=True)
        temporary_file = data_directory / (
            f".{Path(self._data_file).name}.{uuid.uuid4().hex}.tmp"
        )
        with temporary_file.open("w", encoding="utf-8") as file:
            json.dump(
                {"jobs": self.jobs, "uploads": self.uploads},
                file,
                indent=2
            )
        temporary_file.replace(self._data_file)

    @staticmethod
    def _public_job(job):
        public_job = dict(job)
        public_job.pop("video_path", None)
        return public_job

    def register_upload(self, video_id, video_path, filename):
        with self._lock:
            self.uploads[video_id] = {
                "video_path": video_path,
                "filename": filename,
                "uploaded_at": self._timestamp()
            }
            self._save_state()

    def create_job(self, video_id):
        with self._lock:
            upload = self.uploads.get(video_id)
            if not upload:
                return None

            job_id = str(uuid.uuid4())
            job = {
                "job_id": job_id,
                "video_id": video_id,
                "video_path": upload["video_path"],
                "status": "QUEUED",
                "progress": 0,
                "created_at": self._timestamp(),
                "started_at": None,
                "completed_at": None,
                "result": None,
                "error": None
            }
            self.jobs[job_id] = job
            self._save_state()
            return self._public_job(job)

    def get_job(self, job_id):
        with self._lock:
            job = self.jobs.get(job_id)
            return self._public_job(job) if job else None

    def update_job(self, job_id, **updates):
        with self._lock:
            if job_id in self.jobs:
                self.jobs[job_id].update(updates)
                self._save_state()

    def run_job(self, job_id, processor_factory, processor_kwargs=None):
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                return
            video_path = job["video_path"]
            job.update(
                status="PROCESSING",
                progress=0,
                started_at=self._timestamp(),
                error=None
            )
            self._save_state()

        try:
            # Tracking and temporal state must belong to exactly one video.
            kwargs = processor_kwargs or {}
            processor = processor_factory(**kwargs) if kwargs else processor_factory()

            def update_progress(progress):
                self.update_job(job_id, progress=max(0, min(100, progress)))

            target_path = Path(video_path).resolve()
            output_dir = target_path.parent / "annotated"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_path = output_dir / f"{job['video_id']}_annotated.mp4"

            result = processor.process_video(str(target_path), update_progress, output_path=output_path)
            has_annotated = output_path.exists() and output_path.stat().st_size > 0
            annotated_str = str(output_path) if has_annotated else None

            self.update_job(
                job_id,
                result=result,
                annotated_video_path=annotated_str,
                progress=100,
                status="COMPLETED",
                completed_at=self._timestamp()
            )
            if has_annotated:
                with self._lock:
                    self.uploads[f"{job['video_id']}_annotated"] = {
                        "video_path": annotated_str,
                        "filename": f"{target_path.stem}_annotated.mp4",
                        "uploaded_at": self._timestamp()
                    }
                    self._save_state()
        except Exception as error:
            self.update_job(
                job_id,
                status="FAILED",
                error=str(error),
                completed_at=self._timestamp()
            )

    def start_job(self, job_id, processor_factory, processor_kwargs=None):
        self._executor.submit(self.run_job, job_id, processor_factory, processor_kwargs)
