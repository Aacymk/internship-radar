"""AWS Lambda entry point. The state file lives in S3 between runs.

Each run copies it to /tmp (the only writable folder), runs the tracker
against that copy, and uploads the result.
"""
import json
import os
from pathlib import Path

import boto3  # provided by the Lambda runtime
from botocore.exceptions import ClientError

from radar.cli import main

LOCAL_STATE = Path("/tmp/state.json")

s3 = boto3.client("s3")


def lambda_handler(event, context):
    bucket = os.environ["STATE_BUCKET"]
    key = os.environ.get("STATE_KEY", "state.json")

    # A reused Lambda environment can still hold the previous run's copy.
    LOCAL_STATE.unlink(missing_ok=True)

    try:
        obj = s3.get_object(Bucket=bucket, Key=key)
    except ClientError as e:
        # Only "no such file" means a first run. Anything else must fail,
        # or an empty state would overwrite the real history.
        if e.response["Error"]["Code"] != "NoSuchKey":
            raise
        unchanged = {"IfNoneMatch": "*"}
    else:
        body = obj["Body"].read()
        json.loads(body)  # fail on a damaged file rather than replace it
        LOCAL_STATE.write_bytes(body)
        unchanged = {"IfMatch": obj["ETag"]}

    code = main(["--no-readme", "--state", str(LOCAL_STATE)])
    if code not in (0, 10):  # 10 means "found new postings"
        raise RuntimeError(f"radar failed with exit code {code}")

    # The condition makes S3 reject this if another run wrote in between.
    s3.put_object(Bucket=bucket, Key=key, Body=LOCAL_STATE.read_bytes(),
                  ContentType="application/json", **unchanged)
    return {"exit_code": code}
