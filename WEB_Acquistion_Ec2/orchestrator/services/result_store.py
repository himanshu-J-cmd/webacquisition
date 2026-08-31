import json
import gzip
from datetime import datetime, timedelta
from typing import Tuple
from logging import Logger


class ResultStore:
    """Store crawl results in S3 with pre-signed URLs."""

    def __init__(self, s3_client, bucket_name: str, logger: Logger):
        self.s3 = s3_client
        self.bucket = bucket_name
        self.logger = logger

    async def store_results(
        self, job_id: str, results: dict, expiry_hours: int = 24
    ) -> Tuple[str, str]:
        """
        Store results in S3 and return pre-signed URL + expiry time.

        Args:
            job_id: Unique job identifier
            results: Dictionary of crawl results
            expiry_hours: How long the pre-signed URL is valid

        Returns:
            Tuple of (pre_signed_url, expiry_datetime)
        """
        key = f"crawl-{job_id}/results.json.gz"

        # Compress results to reduce storage
        results_json = json.dumps(results, default=str).encode("utf-8")
        compressed = gzip.compress(results_json)

        try:
            # Upload to S3
            self.s3.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=compressed,
                ContentType="application/json",
                ContentEncoding="gzip",
            )

            # Generate pre-signed URL
            expiry = datetime.utcnow() + timedelta(hours=expiry_hours)
            url = self.s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": key},
                ExpiresIn=int(expiry_hours * 3600),
            )

            self.logger.info(
                f"Stored results for {job_id} in S3 (key: {key}, size: {len(compressed)} bytes)"
            )
            return url, expiry.isoformat() + "Z"

        except Exception as e:
            self.logger.error(f"Failed to store results for {job_id}: {e}")
            raise

    async def delete_results(self, job_id: str) -> bool:
        """
        Delete expired results from S3.

        Args:
            job_id: Unique job identifier

        Returns:
            True if successful, False otherwise
        """
        key = f"crawl-{job_id}/results.json.gz"

        try:
            self.s3.delete_object(Bucket=self.bucket, Key=key)
            self.logger.info(f"Deleted results for {job_id}")
            return True
        except Exception as e:
            self.logger.error(f"Failed to delete results for {job_id}: {e}")
            return False
