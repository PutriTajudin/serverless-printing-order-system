"""Proses notifikasi upload S3 dan simpan hasil pada pesanan terkait."""
import json
import logging
import os
import re
from functools import lru_cache
from io import BytesIO
from urllib.parse import unquote_plus

import boto3
from botocore.exceptions import ClientError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from backend.order_rules import MAX_FILE_SIZE, MAX_PAGES, calculate_cost

LOGGER = logging.getLogger(__name__)
UPLOAD_KEY = re.compile(r"uploads/([A-Za-z0-9_-]{1,128})\.pdf")
MISSING = {"NoSuchKey", "NotFound", "404"}
STALE = MISSING | {"PreconditionFailed", "412"}


@lru_cache(maxsize=1)
def get_s3_client():
    return boto3.client("s3")


def save_order(s3, bucket, key, order, etag):
    return s3.put_object(
        Bucket=bucket, Key=key, IfMatch=etag,
        Body=json.dumps(order, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json",
    )["ETag"]


def validate_pdf(document, size):
    if not 1 <= size <= MAX_FILE_SIZE:
        raise ValueError("PDF size must be between 1 byte and 10 MiB")
    if not document.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF header")
    try:
        reader = PdfReader(BytesIO(document))
        if reader.is_encrypted:
            raise ValueError("Encrypted PDF is not supported")
        pages = len(reader.pages)
    except (PdfReadError, RecursionError, OverflowError, TypeError, KeyError, IndexError) as error:
        raise ValueError("Invalid PDF structure") from error
    if not 1 <= pages <= MAX_PAGES:
        raise ValueError("PDF must have between 1 and 200 pages")
    return pages


def process_record(s3, bucket, record):
    source = record["s3"]
    obj = source["object"]
    match = UPLOAD_KEY.fullmatch(unquote_plus(obj["key"]))
    if source["bucket"]["name"] != bucket or not match:
        return "Skipped"

    upload = match[0]
    order_id = match[1]
    key = f"orders/{order_id}.json"
    pdf_etag = '"' + obj["eTag"].strip('"') + '"'
    sequence = obj["sequencer"]
    try:
        stored = s3.get_object(Bucket=bucket, Key=key)
    except ClientError as error:
        if error.response["Error"]["Code"] in MISSING:
            return "Skipped"
        raise
    with stored["Body"] as body:
        order = json.load(body)
    if order["status"] != "Pending" or order.get("_deleting"):
        return "Skipped"
    previous = int(order.get("pdfSequencer", "0"), 16)
    current = int(sequence, 16)
    if current < previous or (
        current == previous and order.get("pdfStatus") in ("Processed", "Rejected")
    ):
        return "Skipped"

    try:
        metadata = s3.head_object(Bucket=bucket, Key=upload, IfMatch=pdf_etag)
    except ClientError as error:
        if error.response["Error"]["Code"] in STALE:
            return "Skipped"
        raise

    etag = stored["ETag"]
    if current != previous or order.get("pdfStatus") != "Processing":
        order.update(
            pdfStatus="Processing", pdfSequencer=sequence, pdfETag=pdf_etag,
            pageCount=None, totalCost=None,
        )
        order.pop("pdfError", None)
        etag = save_order(s3, bucket, key, order, etag)

    size = metadata["ContentLength"]
    document = b""
    if 1 <= size <= MAX_FILE_SIZE:
        try:
            downloaded = s3.get_object(Bucket=bucket, Key=upload, IfMatch=pdf_etag)
        except ClientError as error:
            if error.response["Error"]["Code"] in STALE:
                return "Skipped"
            raise
        with downloaded["Body"] as body:
            document = body.read(MAX_FILE_SIZE + 1)
        size = len(document)
    order.update(fileSize=size, contentType="application/pdf")
    try:
        pages = validate_pdf(document, size)
    except ValueError as error:
        order.update(pdfStatus="Rejected", pageCount=None, totalCost=None, pdfError=str(error))
    else:
        order.update(pdfStatus="Processed", pageCount=pages)
        order["totalCost"] = calculate_cost(order)
    save_order(s3, bucket, key, order, etag)
    LOGGER.info("Order %s PDF status: %s", order_id, order["pdfStatus"])
    return order["pdfStatus"]


def lambda_handler(event, context):
    if event.get("Event") == "s3:TestEvent":
        return {"results": []}
    bucket = os.environ["BUCKET_NAME"]
    s3 = get_s3_client()
    # Exception penyimpanan diteruskan agar invokasi asinkron dapat dicoba ulang.
    return {"results": [process_record(s3, bucket, record) for record in event["Records"]]}
