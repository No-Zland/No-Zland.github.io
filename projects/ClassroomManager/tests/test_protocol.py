"""Protocol unit tests - no GUI, no screen capture, no fixed ports."""

from __future__ import annotations

import json
import os
import socket
import struct
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import protocol as P  # noqa: E402


class FramingTests(unittest.TestCase):
    def test_roundtrip_header_and_payload(self) -> None:
        header = {"type": "frame", "seq": 7, "width": 1280, "height": 800}
        payload = b"\xff\xd8" + b"jpeg-bytes" * 100
        raw = P.encode_message(header, payload)

        header_len = struct.unpack("!I", raw[:4])[0]
        decoded = json.loads(raw[4:4 + header_len].decode("utf-8"))
        self.assertEqual(decoded["payload_len"], len(payload))
        self.assertEqual(decoded["seq"], 7)
        self.assertEqual(raw[4 + header_len:], payload)

    def test_payload_len_is_always_rewritten(self) -> None:
        raw = P.encode_message({"type": "ping", "payload_len": 999}, b"1234")
        header_len = struct.unpack("!I", raw[:4])[0]
        decoded = json.loads(raw[4:4 + header_len].decode("utf-8"))
        self.assertEqual(decoded["payload_len"], 4)

    def test_header_must_be_json_object_with_type(self) -> None:
        with self.assertRaises(P.ProtocolError):
            P.encode_message({"seq": 1})  # type: ignore[arg-type]
        with self.assertRaises(P.ProtocolError):
            P.encode_message("not a dict")  # type: ignore[arg-type]

    def test_oversized_header_rejected(self) -> None:
        with self.assertRaises(P.ProtocolError):
            P.encode_message({"type": "hello", "blob": "x" * (P.MAX_HEADER_BYTES + 1)})

    def test_oversized_payload_rejected(self) -> None:
        with self.assertRaises(P.ProtocolError):
            P.encode_message({"type": "frame"}, b"x" * (P.MAX_PAYLOAD_BYTES + 1))

    def test_read_message_over_socketpair(self) -> None:
        left, right = socket.socketpair()
        try:
            P.send_message(left, {"type": "hello", "version": 2}, b"payload")
            header, payload = P.read_message(right)
            self.assertEqual(header["type"], "hello")
            self.assertEqual(header["version"], 2)
            self.assertEqual(payload, b"payload")
        finally:
            left.close()
            right.close()

    def test_partial_reads_are_buffered(self) -> None:
        left, right = socket.socketpair()
        raw = P.encode_message({"type": "frame", "width": 8, "height": 8}, b"\xff\xd8abc")

        def sender() -> None:
            for i in range(0, len(raw), 3):
                left.sendall(raw[i:i + 3])

        thread = threading.Thread(target=sender)
        thread.start()
        try:
            header, payload = P.read_message(right)
            self.assertEqual(payload, b"\xff\xd8abc")
        finally:
            thread.join(timeout=2)
            left.close()
            right.close()

    def test_truncated_stream_raises_connection_closed(self) -> None:
        left, right = socket.socketpair()
        left.sendall(b"\x00\x00\x00\x20" + b"{}")
        left.close()
        try:
            with self.assertRaises(P.ConnectionClosed):
                P.read_message(right)
        finally:
            right.close()

    def test_invalid_json_header_rejected(self) -> None:
        left, right = socket.socketpair()
        raw = struct.pack("!I", 3) + b"{x}"
        left.sendall(raw)
        try:
            with self.assertRaises(P.ProtocolError):
                P.read_message(right)
        finally:
            left.close()
            right.close()

    def test_payload_len_above_limit_rejected(self) -> None:
        left, right = socket.socketpair()
        body = json.dumps({"type": "frame", "payload_len": P.MAX_PAYLOAD_BYTES + 1}).encode()
        left.sendall(struct.pack("!I", len(body)) + body)
        try:
            with self.assertRaises(P.ProtocolError):
                P.read_message(right)
        finally:
            left.close()
            right.close()

    def test_poll_returns_buffered_messages_without_blocking(self) -> None:
        left, right = socket.socketpair()
        try:
            P.send_message(left, {"type": "config", "fps": 15})
            P.send_message(left, {"type": "stop"})
            stream = P.MessageStream(right)
            first = stream.poll(1.0)
            self.assertIsNotNone(first)
            self.assertEqual(first[0]["type"], "config")  # type: ignore[index]
            second = stream.poll(1.0)
            self.assertIsNotNone(second)
            self.assertEqual(second[0]["type"], "stop")  # type: ignore[index]
            self.assertIsNone(stream.poll(0.0))
        finally:
            left.close()
            right.close()


class FrameValidationTests(unittest.TestCase):
    def test_valid_frame(self) -> None:
        width, height = P.validate_frame_header(
            {"type": "frame", "width": 960, "height": 540}, b"\xff\xd8rest"
        )
        self.assertEqual((width, height), (960, 540))

    def test_non_jpeg_payload_rejected(self) -> None:
        with self.assertRaises(P.ProtocolError):
            P.validate_frame_header(
                {"type": "frame", "width": 10, "height": 10}, b"not-a-jpeg"
            )

    def test_bad_dimensions_rejected(self) -> None:
        for width, height in ((0, 10), (10, -1), ("10", 10), (99999, 10)):
            with self.subTest(width=width, height=height):
                with self.assertRaises(P.ProtocolError):
                    P.validate_frame_header(
                        {"type": "frame", "width": width, "height": height},
                        b"\xff\xd8x",
                    )

    def test_wrong_type_rejected(self) -> None:
        with self.assertRaises(P.ProtocolError):
            P.validate_frame_header({"type": "hello", "width": 1, "height": 1}, b"\xff\xd8")


class TokenTests(unittest.TestCase):
    def test_empty_token_disables_auth(self) -> None:
        self.assertTrue(P.token_matches("", "anything"))
        self.assertTrue(P.token_matches(None, None))

    def test_token_comparison(self) -> None:
        self.assertTrue(P.token_matches("s3cret", "s3cret"))
        self.assertFalse(P.token_matches("s3cret", "S3cret"))
        self.assertFalse(P.token_matches("s3cret", None))
        self.assertFalse(P.token_matches("s3cret", 123))


class ClassroomMessageTests(unittest.TestCase):
    def test_command_roundtrip(self) -> None:
        left, right = socket.socketpair()
        try:
            P.send_message(left, {"type": P.CMD, "cmd": "input_lock", "id": "7-3", "ttl": 600})
            header, payload = P.read_message(right)
            self.assertEqual(header["type"], P.CMD)
            self.assertEqual(header["cmd"], "input_lock")
            self.assertEqual(header["id"], "7-3")
            self.assertEqual(header["ttl"], 600)
            self.assertEqual(payload, b"")
        finally:
            left.close()
            right.close()

    def test_ack_carries_state(self) -> None:
        left, right = socket.socketpair()
        try:
            P.send_message(left, {
                "type": P.ACK, "cmd": "input_lock", "id": "1-1", "ok": True,
                "state": {"locked": True, "net_blocked": False, "viewing": False},
            })
            header, _ = P.read_message(right)
            self.assertTrue(header["ok"])
            self.assertTrue(header["state"]["locked"])
        finally:
            left.close()
            right.close()

    def test_version_is_v3(self) -> None:
        self.assertEqual(P.PROTOCOL_VERSION, 3)
        self.assertEqual(P.DEFAULT_PORT, 10062)


if __name__ == "__main__":
    unittest.main(verbosity=2)
