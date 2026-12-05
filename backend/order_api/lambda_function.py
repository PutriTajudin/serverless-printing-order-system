"""REST API untuk metadata pesanan cetak."""
import base64
import hmac
import json
import logging
import os
import re
from datetime import datetime, timezone
from functools import lru_cache
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from backend.order_rules import MAX_FILE_SIZE, calculate_cost

LOGGER = logging.getLogger(__name__)
ORDER_PREFIX = "orders/"
ORDER_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,128}")
REQUIRED_FIELDS = {"customerName", "fileName", "paperSize", "printType", "copies"}
EDITABLE_FIELDS = REQUIRED_FIELDS | {"fileSize", "contentType"}
S3_NOT_FOUND = {"NoSuchKey", "NotFound", "404"}
S3_CONFLICT = {"PreconditionFailed", "ConditionalRequestConflict", "409", "412"}
SIGNED_URL_TTL = 300
STATUS_TRANSITIONS = {
    "Pending": ("Processing", "Cancelled"),
    "Processing": ("Ready",),
    "Ready": ("Completed",),
}


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


@lru_cache(maxsize=1)
def get_s3_client():
    return boto3.client("s3", config=Config(signature_version="s3v4"))


def require_api_key(event):
    expected = os.environ.get("API_KEY")
    if not expected:
        raise RuntimeError("API_KEY is not configured")
    headers = event.get("headers") or {}
    supplied = next((value for name, value in headers.items()
                     if name.lower() == "x-api-key"), "")
    if not isinstance(supplied, str) or not hmac.compare_digest(
        supplied.encode(), expected.encode()
    ):
        raise ApiError(401, "Invalid or missing API key")


def upload_key(order_id):
    return f"uploads/{order_id}.pdf"


def create_upload(s3, bucket, order_id):
    return s3.generate_presigned_post(
        Bucket=bucket,
        Key=upload_key(order_id),
        Fields={"Content-Type": "application/pdf"},
        Conditions=[
            {"Content-Type": "application/pdf"},
            ["content-length-range", 1, MAX_FILE_SIZE],
        ],
        ExpiresIn=SIGNED_URL_TTL,
    )


def check_processed_pdf(s3, bucket, order_id, order):
    if order.get("pdfStatus") != "Processed" or not order.get("pdfETag"):
        raise ApiError(409, "PDF is not ready for download")
    key = upload_key(order_id)
    try:
        s3.head_object(Bucket=bucket, Key=key, IfMatch=order["pdfETag"])
    except ClientError as error:
        if error.response["Error"]["Code"] in S3_NOT_FOUND | S3_CONFLICT:
            raise ApiError(409, "Processed PDF is no longer available") from error
        raise
    return key


def download_order(s3, bucket, order_id, order):
    key = check_processed_pdf(s3, bucket, order_id, order)
    url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": key, "IfMatch": order["pdfETag"]},
        ExpiresIn=SIGNED_URL_TTL,
    )
    return response(200, {
        "downloadUrl": url, "expiresIn": SIGNED_URL_TTL,
        "headers": {"If-Match": order["pdfETag"]},
    }, {"Cache-Control": "no-store"})


def change_status(order, data):
    status = data.get("status")
    if data.keys() != {"status"} or not isinstance(status, str) or status not in (
        "Pending", "Processing", "Ready", "Completed", "Cancelled"
    ):
        raise ApiError(400, "Provide a valid status")
    if status not in STATUS_TRANSITIONS.get(order["status"], ()):
        raise ApiError(409, "Invalid order status transition")
    if status == "Processing" and order.get("pdfStatus") != "Processed":
        raise ApiError(409, "PDF must be processed before printing")
    order["status"] = status


def response(status, data=None, headers=None):
    result = {"statusCode": status}
    if headers:
        result["headers"] = dict(headers)
    if data is not None:
        result.setdefault("headers", {})["Content-Type"] = "application/json"
        result["body"] = json.dumps(data, ensure_ascii=False)
    return result


def read_body(event):
    body = event.get("body")
    if not isinstance(body, str):
        raise ApiError(400, "Request body must be a JSON object")
    try:
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body, validate=True).decode("utf-8")
        data = json.loads(body)
    except (ValueError, RecursionError) as error:
        raise ApiError(400, "Invalid JSON body") from error
    if not isinstance(data, dict):
        raise ApiError(400, "Request body must be a JSON object")
    return data


def validate_fields(data, *, creating=False):
    unknown = data.keys() - EDITABLE_FIELDS
    if unknown:
        raise ApiError(400, "Unsupported fields: " + ", ".join(sorted(unknown)))
    if creating:
        missing = REQUIRED_FIELDS - data.keys()
        if missing:
            raise ApiError(400, "Required fields: " + ", ".join(sorted(missing)))
    if not data:
        raise ApiError(400, "Provide at least one editable field")

    for field in ("customerName", "fileName"):
        if field not in data:
            continue
        value = data[field]
        if not isinstance(value, str) or not value.strip():
            raise ApiError(400, f"{field} must be non-empty text")
        data[field] = value.strip()
        if not data[field].isprintable():
            raise ApiError(400, f"{field} contains invalid characters")

    if "fileName" in data:
        name = data["fileName"]
        if "/" in name or "\\" in name or len(name) <= 4 or not name.lower().endswith(".pdf"):
            raise ApiError(400, "fileName must be a PDF filename without a path")
    if "paperSize" in data and data["paperSize"] not in ("A4", "F4"):
        raise ApiError(400, "paperSize must be A4 or F4")
    if "printType" in data and data["printType"] not in ("BW", "Color"):
        raise ApiError(400, "printType must be BW or Color")
    if "copies" in data and (type(data["copies"]) is not int or data["copies"] < 1):
        raise ApiError(400, "copies must be a positive integer")
    if "fileSize" in data:
        size = data["fileSize"]
        if type(size) is not int or not 1 <= size <= MAX_FILE_SIZE:
            raise ApiError(400, "fileSize must be between 1 and 10485760 bytes")
    if "contentType" in data and data["contentType"] != "application/pdf":
        raise ApiError(400, "contentType must be application/pdf")
    return data


def order_key(order_id):
    return f"{ORDER_PREFIX}{order_id}.json"


def load_order(s3, bucket, key):
    try:
        result = s3.get_object(Bucket=bucket, Key=key)
    except ClientError as error:
        if error.response["Error"]["Code"] in S3_NOT_FOUND:
            raise ApiError(404, "Order not found") from error
        raise
    stream = result["Body"]
    try:
        order = json.loads(stream.read())
        if not isinstance(order, dict):
            raise ValueError("Stored order must be a JSON object")
        return order, result["ETag"]
    finally:
        stream.close()


def save_order(s3, bucket, key, order, **condition):
    return s3.put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps(order, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json",
        **condition,
    )


def list_orders(s3, bucket):
    orders = []
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=ORDER_PREFIX):
        for item in page.get("Contents", []):
            key = item["Key"]
            if not key.endswith(".json") or not ORDER_ID_PATTERN.fullmatch(
                key[len(ORDER_PREFIX):-len(".json")]
            ):
                continue
            try:
                order, _ = load_order(s3, bucket, key)
            except ApiError as error:
                if error.status == 404:
                    continue  # Pesanan dapat dihapus setelah hasil listing diterima.
                raise
            if not order.get("_deleting"):
                orders.append(order)
    return orders


def handle_request(event):
    require_api_key(event)
    method = event.get("requestContext", {}).get("http", {}).get("method")
    path = event.get("rawPath")
    if path == "/" and method == "GET":
        return response(200, {
            "message": "Printing Order API is running",
            "service": "OrderAPI",
            "status": "success",
        })

    order_id = None
    action = ""
    if path == "/orders":
        allowed = ("GET", "POST")
    elif isinstance(path, str) and path.startswith("/orders/"):
        order_id, separator, action = path[len("/orders/"):].partition("/")
        if separator and action not in ("status", "download"):
            raise ApiError(404, "Route not found")
        if not ORDER_ID_PATTERN.fullmatch(order_id):
            raise ApiError(400, "Invalid order ID")
        allowed = {"status": ("PATCH",), "download": ("GET",)}.get(
            action, ("GET", "PATCH", "DELETE")
        )
    else:
        raise ApiError(404, "Route not found")
    if method not in allowed:
        return response(405, {"error": "Method not allowed"}, {"Allow": ", ".join(allowed)})

    changes = {}
    if method in ("POST", "PATCH") and not action:
        changes = validate_fields(read_body(event), creating=method == "POST")
    bucket = os.environ.get("BUCKET_NAME")
    if not bucket:
        raise RuntimeError("BUCKET_NAME is not configured")
    s3 = get_s3_client()

    if method == "POST":
        order_id = str(uuid4())
        order = {
            "orderId": order_id,
            "fileSize": None,
            "contentType": "application/pdf",
            "pdfStatus": "WaitingUpload",
            "pageCount": None,
            "totalCost": None,
            "status": "Pending",
            "createdAt": datetime.now(timezone.utc).isoformat(),
            **changes,
        }
        upload = create_upload(s3, bucket, order_id)
        save_order(s3, bucket, order_key(order_id), order, IfNoneMatch="*")
        return response(201, {**order, "upload": upload}, {
            "Location": f"/orders/{order_id}", "Cache-Control": "no-store",
        })
    if order_id is None:
        return response(200, list_orders(s3, bucket))

    key = order_key(order_id)
    order, etag = load_order(s3, bucket, key)
    if order.get("_deleting") and method != "DELETE":
        raise ApiError(409, "Order deletion is in progress")
    if action == "download":
        return download_order(s3, bucket, order_id, order)
    if action == "status":
        change_status(order, read_body(event))
        if order["status"] == "Processing":
            check_processed_pdf(s3, bucket, order_id, order)
        save_order(s3, bucket, key, order, IfMatch=etag)
        return response(200, order)
    if method == "GET":
        return response(200, order)
    if method == "PATCH":
        if order["status"] != "Pending":
            raise ApiError(409, "Only pending orders can be edited")
        if order.get("pdfStatus") in ("Processing", "Processed") and (
            changes.keys() & {"fileName", "fileSize", "contentType"}
        ):
            raise ApiError(409, "PDF metadata cannot be edited after processing starts")
        order.update(changes)
        if order.get("pdfStatus") == "Processed":
            order["totalCost"] = calculate_cost(order)
        save_order(s3, bucket, key, order, IfMatch=etag)
        return response(200, order)

    if order["status"] != "Pending":
        raise ApiError(409, "Only pending orders can be deleted")
    if not order.get("_deleting"):
        order["_deleting"] = True
        etag = save_order(s3, bucket, key, order, IfMatch=etag)["ETag"]
    s3.delete_object(Bucket=bucket, Key=upload_key(order_id))
    s3.delete_object(Bucket=bucket, Key=key, IfMatch=etag)
    return response(204)


def lambda_handler(event, context):
    try:
        return handle_request(event)
    except ApiError as error:
        return response(error.status, {"error": str(error)})
    except ClientError as error:
        code = error.response["Error"]["Code"]
        if code in S3_CONFLICT:
            return response(409, {"error": "Order changed concurrently. Retry the request."})
        LOGGER.exception("S3 request failed")
    except (BotoCoreError, ValueError, RuntimeError, KeyError):
        LOGGER.exception("Order API request failed")
    return response(500, {"error": "Internal server error"})
