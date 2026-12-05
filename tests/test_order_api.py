import base64
import io
import json
import unittest
from unittest.mock import patch

from botocore.exceptions import ClientError
from pypdf import PdfWriter

from backend.order_api import lambda_function as api
from backend.pdf_processor import lambda_function as processor


class InMemoryS3:
    def __init__(self):
        self.objects = {}
        self.writes = 0

    def put_object(self, *, Bucket, Key, Body, ContentType, IfMatch=None, IfNoneMatch=None):
        current = self.objects.get((Bucket, Key))
        if (IfNoneMatch == "*" and current is not None) or (
            IfMatch is not None and (current is None or current[1] != IfMatch)
        ):
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        self.writes += 1
        self.objects[Bucket, Key] = (Body, f'"{self.writes}"')
        return {"ETag": self.objects[Bucket, Key][1]}

    def get_object(self, *, Bucket, Key, IfMatch=None):
        if (Bucket, Key) not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        body, etag = self.objects[Bucket, Key]
        if IfMatch is not None and IfMatch != etag:
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "GetObject")
        return {"Body": io.BytesIO(body), "ETag": etag, "ContentLength": len(body)}

    def head_object(self, **params):
        result = self.get_object(**params)
        result["Body"].close()
        return {"ContentLength": result["ContentLength"]}

    def generate_presigned_post(self, **params):
        return {"url": "https://example.test/upload", "fields": {"key": params["Key"]}}

    def generate_presigned_url(self, operation, **params):
        return "https://example.test/download"

    def get_paginator(self, operation):
        if operation != "list_objects_v2":
            raise AssertionError(operation)
        return self

    def paginate(self, *, Bucket, Prefix):
        yield {}
        for bucket, key in sorted(self.objects):
            if bucket == Bucket and key.startswith(Prefix):
                yield {"Contents": [{"Key": key}]}

    def delete_object(self, *, Bucket, Key, IfMatch=None):
        current = self.objects.get((Bucket, Key))
        if IfMatch is not None and (current is None or current[1] != IfMatch):
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "DeleteObject")
        self.objects.pop((Bucket, Key), None)


class OrderApiTests(unittest.TestCase):
    def setUp(self):
        self.s3 = InMemoryS3()
        self.enterContext(patch.dict("os.environ", {
            "BUCKET_NAME": "test-bucket", "API_KEY": "local-test-key",
        }))
        self.enterContext(patch.object(api, "get_s3_client", return_value=self.s3))
        self.enterContext(patch.object(processor, "get_s3_client", return_value=self.s3))
        self.order_data = {
            "customerName": "Pelanggan Uji",
            "fileName": "dummy.pdf",
            "paperSize": "A4",
            "printType": "BW",
            "copies": 1,
        }

    def request(self, method, path, data=None, *, body=None, encoded=False,
                api_key="local-test-key"):
        return api.lambda_handler({
            "version": "2.0",
            "rawPath": path,
            "requestContext": {"http": {"method": method}},
            "headers": {"X-API-Key": api_key} if api_key is not None else {},
            "body": json.dumps(data) if data is not None else body,
            "isBase64Encoded": encoded,
        }, None)

    def create_order(self):
        result = self.request("POST", "/orders", self.order_data)
        self.assertEqual(result["statusCode"], 201)
        order = json.loads(result["body"])
        upload = order.pop("upload")
        self.assertEqual(upload["fields"]["key"], f"uploads/{order['orderId']}.pdf")
        return result, order

    def test_crud_round_trip(self):
        self.assertEqual(json.loads(self.request("GET", "/orders")["body"]), [])
        created, order = self.create_order()
        path = f"/orders/{order['orderId']}"
        self.assertEqual(created["headers"]["Location"], path)
        self.assertEqual(order["pdfStatus"], "WaitingUpload")
        self.assertEqual(order["status"], "Pending")
        self.assertIsNone(order["totalCost"])
        self.assertIsNone(order["pageCount"])
        self.assertIsNone(order["fileSize"])
        self.assertEqual(order["contentType"], "application/pdf")
        self.assertIn(("test-bucket", f"orders/{order['orderId']}.json"), self.s3.objects)
        self.assertEqual(json.loads(self.request("GET", path)["body"]), order)

        patched = self.request("PATCH", path, {"copies": 3, "paperSize": "F4"})
        self.assertEqual(patched["statusCode"], 200)
        self.assertEqual(json.loads(patched["body"]), {**order, "copies": 3, "paperSize": "F4"})
        self.assertEqual(json.loads(self.request("GET", "/orders")["body"]), [json.loads(patched["body"])])

        self.assertEqual(self.request("DELETE", path), {"statusCode": 204})
        self.assertEqual(self.request("GET", path)["statusCode"], 404)
        self.assertEqual(self.request("DELETE", path)["statusCode"], 404)
        self.assertEqual(json.loads(self.request("GET", "/orders")["body"]), [])

    def test_list_multiple_pages_and_legacy_record(self):
        self.create_order()
        legacy_order = {"orderId": "test-001", "copies": 1, "status": "Pending"}
        self.s3.put_object(Bucket="test-bucket", Key="orders/test-001.json",
                           Body=json.dumps(legacy_order).encode(), ContentType="application/json")
        self.s3.put_object(Bucket="test-bucket", Key="orders/nested/ignored.json",
                           Body=b"{}", ContentType="application/json")
        orders = json.loads(self.request("GET", "/orders")["body"])
        self.assertEqual(len(orders), 2)
        self.assertIn(legacy_order, orders)
        self.assertEqual(self.request("PATCH", "/orders/test-001", {"copies": 2})["statusCode"], 200)

    def test_validation(self):
        invalid = [
            {}, {"customerName": "   "}, {"fileName": "../test.pdf"},
            {"fileName": "test.exe"}, {"copies": True}, {"copies": 1.5}, {"copies": 0},
            {"paperSize": "A3"}, {"printType": "RGB"}, {"fileSize": 0},
            {"fileSize": 10485761}, {"contentType": "text/plain"},
            {"orderId": "replacement"}, {"status": "Completed"}, {"totalCost": 10},
        ]
        for fields in invalid:
            with self.subTest(fields=fields):
                data = {**self.order_data, **fields} if fields else {}
                self.assertEqual(self.request("POST", "/orders", data)["statusCode"], 400)
        self.assertEqual(self.s3.objects, {})
        _, order = self.create_order()
        path = f"/orders/{order['orderId']}"
        self.assertEqual(self.request("PATCH", path, {"pdfStatus": "Processed"})["statusCode"], 400)
        self.assertEqual(self.request("PATCH", path, {})["statusCode"], 400)
        self.assertEqual(json.loads(self.request("GET", path)["body"]), order)

    def test_json_and_base64_bodies(self):
        for body in ("[]", "null", "{"):
            self.assertEqual(self.request("POST", "/orders", body=body)["statusCode"], 400)
        self.assertEqual(self.request("POST", "/orders", body="%%%", encoded=True)["statusCode"], 400)
        data = {**self.order_data, "fileSize": 10485760, "printType": "Color"}
        body = base64.b64encode(json.dumps(data).encode()).decode()
        self.assertEqual(self.request("POST", "/orders", body=body, encoded=True)["statusCode"], 201)

    def test_routing_and_missing_orders(self):
        self.assertEqual(self.request("GET", "/")["statusCode"], 200)
        self.assertEqual(self.request("GET", "/dashboard")["statusCode"], 404)
        self.assertEqual(self.request("GET", "/orders/id/status")["statusCode"], 405)
        self.assertEqual(self.request("GET", "/orders/..")["statusCode"], 400)
        self.assertEqual(self.request("PATCH", "/orders/missing", {"copies": 2})["statusCode"], 404)
        result = self.request("PUT", "/orders")
        self.assertEqual(result["statusCode"], 405)
        self.assertEqual(result["headers"]["Allow"], "GET, POST")

    def test_storage_conflicts_and_internal_errors(self):
        _, order = self.create_order()
        path = f"/orders/{order['orderId']}"
        with patch.object(self.s3, "put_object", side_effect=ClientError(
            {"Error": {"Code": "PreconditionFailed"}}, "PutObject"
        )):
            self.assertEqual(self.request("PATCH", path, {"copies": 2})["statusCode"], 409)
        with patch.object(self.s3, "delete_object", side_effect=ClientError(
            {"Error": {"Code": "PreconditionFailed"}}, "DeleteObject"
        )):
            self.assertEqual(self.request("DELETE", path)["statusCode"], 409)
        with patch.object(self.s3, "get_object", side_effect=ClientError(
            {"Error": {"Code": "AccessDenied", "Message": "private details"}}, "GetObject"
        )), self.assertLogs(api.LOGGER, level="ERROR"):
            result = self.request("GET", path)
        self.assertEqual(result["statusCode"], 500)
        self.assertEqual(json.loads(result["body"]), {"error": "Internal server error"})

    def make_pdf(self, pages=2, *, encrypted=False):
        writer = PdfWriter()
        for _ in range(pages):
            writer.add_blank_page(width=72, height=72)
        if encrypted:
            writer.encrypt("test-password")
        stream = io.BytesIO()
        writer.write(stream)
        return stream.getvalue()

    def upload_pdf(self, order, content, sequence="A"):
        key = f"uploads/{order['orderId']}.pdf"
        uploaded = self.s3.put_object(Bucket="test-bucket", Key=key, Body=content,
                                       ContentType="application/pdf")
        return {"Records": [{"s3": {
            "bucket": {"name": "test-bucket"},
            "object": {"key": key, "eTag": uploaded["ETag"].strip('"'), "sequencer": sequence},
        }}]}

    def test_api_key_and_upload_policy(self):
        for key in (None, "incorrect"):
            self.assertEqual(self.request("GET", "/orders", api_key=key)["statusCode"], 401)
        with patch.dict("os.environ", {"API_KEY": ""}), self.assertLogs(api.LOGGER, level="ERROR"):
            self.assertEqual(self.request("GET", "/orders")["statusCode"], 500)
        with patch.object(self.s3, "generate_presigned_post",
                          wraps=self.s3.generate_presigned_post) as signer:
            _, order = self.create_order()
        policy = signer.call_args.kwargs
        self.assertEqual(policy["Key"], f"uploads/{order['orderId']}.pdf")
        self.assertEqual(policy["ExpiresIn"], 300)
        self.assertIn(["content-length-range", 1, 10485760], policy["Conditions"])
        self.assertIn({"Content-Type": "application/pdf"}, policy["Conditions"])

    def test_process_download_reprice_and_complete(self):
        _, order = self.create_order()
        path = f"/orders/{order['orderId']}"
        status = f"{path}/status"
        download = f"{path}/download"
        self.assertEqual(self.request("GET", download)["statusCode"], 409)
        self.assertEqual(self.request("PATCH", status, {"status": "Processing"})["statusCode"], 409)
        event = self.upload_pdf(order, self.make_pdf())
        self.assertEqual(processor.lambda_handler(event, None), {"results": ["Processed"]})
        self.assertEqual(processor.lambda_handler(event, None), {"results": ["Skipped"]})
        updated = json.loads(self.request("GET", path)["body"])
        self.assertEqual((updated["pageCount"], updated["totalCost"]), (2, 1000))
        for paper, kind, rate in (("A4", "BW", 500), ("A4", "Color", 1500),
                                  ("F4", "BW", 600), ("F4", "Color", 1800)):
            res = self.request("PATCH", path, {"copies": 3, "paperSize": paper, "printType": kind})
            self.assertEqual(json.loads(res["body"])["totalCost"], 6 * rate)
        with patch.object(self.s3, "generate_presigned_url",
                          wraps=self.s3.generate_presigned_url) as signer:
            result = json.loads(self.request("GET", download)["body"])
        self.assertEqual(result["downloadUrl"], "https://example.test/download")
        self.assertEqual(result["headers"]["If-Match"], updated["pdfETag"])
        self.assertEqual(signer.call_args.kwargs["Params"]["IfMatch"], updated["pdfETag"])
        self.assertEqual(self.request("PATCH", status, {"status": "Ready"})["statusCode"], 409)
        for new_status in ("Processing", "Ready", "Completed"):
            self.assertEqual(self.request("PATCH", status, {"status": new_status})["statusCode"], 200)
            self.assertEqual(self.request("PATCH", status, {"status": "Cancelled"})["statusCode"], 409)
            self.assertEqual(self.request("PATCH", path, {"copies": 5})["statusCode"], 409)
            self.assertEqual(self.request("DELETE", path)["statusCode"], 409)

    def test_rejected_pdf_can_be_replaced_while_pending(self):
        _, order = self.create_order()
        path = f"/orders/{order['orderId']}"
        old = None
        for index, document in enumerate((
            b"%PDF-broken", self.make_pdf(encrypted=True), self.make_pdf(201),
            b"x" * (10485760 + 1),
        ), 1):
            event = self.upload_pdf(order, document, sequence=f"{index:X}")
            self.assertEqual(processor.lambda_handler(event, None), {"results": ["Rejected"]})
            stored = json.loads(self.request("GET", path)["body"])
            self.assertEqual(stored["pdfStatus"], "Rejected")
            self.assertIsNone(stored["totalCost"])
            old = event
        latest = self.upload_pdf(order, self.make_pdf(), sequence="5")
        self.assertEqual(processor.lambda_handler(latest, None), {"results": ["Processed"]})
        self.assertEqual(processor.lambda_handler(old, None), {"results": ["Skipped"]})

    def test_pdf_processing_resumes_after_storage_failure(self):
        _, order = self.create_order()
        path = f"/orders/{order['orderId']}"
        event = self.upload_pdf(order, self.make_pdf())
        put = self.s3.put_object

        def fail_final_write(**params):
            if json.loads(params["Body"])["pdfStatus"] == "Processed":
                raise ClientError({"Error": {"Code": "InternalError"}}, "PutObject")
            return put(**params)

        with patch.object(self.s3, "put_object", side_effect=fail_final_write):
            with self.assertRaises(ClientError):
                processor.lambda_handler(event, None)
        self.assertEqual(json.loads(self.request("GET", path)["body"])["pdfStatus"], "Processing")
        self.assertEqual(processor.lambda_handler(event, None), {"results": ["Processed"]})

    def test_delete_can_resume_after_pdf_or_json_failure(self):
        for failed_prefix in ("uploads/", "orders/"):
            with self.subTest(failed_prefix=failed_prefix):
                _, order = self.create_order()
                path = f"/orders/{order['orderId']}"
                event = self.upload_pdf(order, self.make_pdf())
                delete = self.s3.delete_object

                def fail_delete(**params):
                    if params["Key"].startswith(failed_prefix):
                        raise ClientError({"Error": {"Code": "InternalError"}}, "DeleteObject")
                    return delete(**params)

                with patch.object(self.s3, "delete_object", side_effect=fail_delete):
                    with self.assertLogs(api.LOGGER, level="ERROR"):
                        self.assertEqual(self.request("DELETE", path)["statusCode"], 500)
                self.assertEqual(processor.lambda_handler(event, None), {"results": ["Skipped"]})
                self.assertEqual(self.request("PATCH", path, {"copies": 2})["statusCode"], 409)
                self.assertEqual(self.request("DELETE", path)["statusCode"], 204)
                self.assertFalse(self.s3.objects)

    def test_cancel_keeps_order_and_pdf_and_stale_upload_blocks_download(self):
        _, order = self.create_order()
        path = f"/orders/{order['orderId']}"
        event = self.upload_pdf(order, self.make_pdf())
        processor.lambda_handler(event, None)
        replacement = self.upload_pdf(order, self.make_pdf(3), sequence="B")
        self.assertEqual(self.request("GET", f"{path}/download")["statusCode"], 409)
        self.assertEqual(self.request("PATCH", f"{path}/status", {"status": "Processing"})["statusCode"], 409)
        status = self.request("PATCH", f"{path}/status", {"status": "Cancelled"})
        self.assertEqual(json.loads(status["body"])["status"], "Cancelled")
        self.assertEqual(processor.lambda_handler(replacement, None), {"results": ["Skipped"]})
        self.assertEqual(self.request("DELETE", path)["statusCode"], 409)
        self.assertEqual(len(self.s3.objects), 2)
