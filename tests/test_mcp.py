import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from afterwork import mcp
from afterwork.jobs import Problem


def request(key, method, **params):
    return {"jsonrpc": "2.0", "id": key, "method": method, "params": params}


def init(version="2025-11-25"):
    return request(
        0,
        "initialize",
        protocolVersion=version,
        capabilities={},
        clientInfo={"name": "local-test", "version": "1"},
    )


READY = {"jsonrpc": "2.0", "method": "notifications/initialized"}
TEXT = {
    "name": "两版/旧地图.txt",
    "role": "draft",
    "text": "旧地图航线\n用作船尾白浪",
    "purpose": "对照",
}


def call(key, tool, **args):
    return request(key, "tools/call", name="afterwork_" + tool, arguments=args)


def encode(value):
    return json.dumps(value, ensure_ascii=False).encode() + b"\n"


class MCPTests(unittest.TestCase):
    def setUp(self):
        self.dispatch = Mock(return_value={"id": "local", "说明": "成功\n已登记"})

    def exchange(self, *messages):
        raw = b"".join(msg if isinstance(msg, bytes) else encode(msg) for msg in messages)
        source, sink = io.BytesIO(raw), io.BytesIO()
        with (
            patch.object(mcp.sys, "stdin", SimpleNamespace(buffer=source)),
            patch.object(mcp.sys, "stdout", SimpleNamespace(buffer=sink)),
        ):
            mcp.serve(self.dispatch)
        lines = sink.getvalue().split(b"\n")
        self.assertEqual(lines[-1], b"")
        return [json.loads(line) for line in lines[:-1]]

    def test_handshake_is_required(self):
        responses = self.exchange(
            request(1, "ping"),
            call(2, "finish"),
            request(3, "initialize"),
            init(),
            call(4, "finish"),
            READY,
            request(5, "initialize"),
            request(6, "tools/list"),
        )
        self.assertEqual(responses[0]["result"], {})
        self.assertEqual(responses[3]["result"]["capabilities"], {"tools": {}})
        for index in (1, 2, 4, 5):
            self.assertIn("error", responses[index])
        tools = {tool["name"]: tool for tool in responses[-1]["result"]["tools"]}
        self.assertEqual(
            set(tools),
            {"afterwork_start", "afterwork_write", "afterwork_preview", "afterwork_finish"},
        )
        self.assertTrue(tools["afterwork_preview"]["annotations"]["readOnlyHint"])
        self.assertTrue(tools["afterwork_finish"]["annotations"]["destructiveHint"])
        self.assertFalse(tools["afterwork_write"]["inputSchema"]["additionalProperties"])
        self.dispatch.assert_not_called()

    def test_recovery_and_cleanup_are_not_exposed_to_the_agent(self):
        listing, *replies = self.exchange(
            init(),
            READY,
            request(1, "tools/list"),
            call(2, "restore"),
            call(3, "gc"),
            call(4, "verify"),
        )[1:]
        for tool in listing["result"]["tools"]:
            if tool["name"] in ("afterwork_preview", "afterwork_finish"):
                self.assertIn("recycle.zip", tool["description"])
                self.assertIn("archive.zip", tool["description"])
        for reply in replies:
            self.assertEqual(reply["error"]["code"], -32602)
        self.dispatch.assert_not_called()

    def test_negotiates_protocol_and_passes_only_validated_arguments(self):
        for version in ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05", "future"):
            with self.subTest(version=version):
                self.dispatch.reset_mock()
                greeting, start, write, preview, finish = self.exchange(
                    init(version),
                    READY,
                    request("a", "tools/call", name="afterwork_start"),
                    request("b", "tools/call", name="afterwork_write", arguments=TEXT, _meta={}),
                    call("c", "preview"),
                    call("d", "finish"),
                )
                expected = "2025-11-25" if version == "future" else version
                self.assertEqual(greeting["result"]["protocolVersion"], expected)
                self.assertEqual(
                    [item["id"] for item in (start, write, preview, finish)], list("abcd")
                )
                result = write["result"]
                self.assertFalse(result["isError"])
                self.assertEqual(
                    json.loads(result["content"][0]["text"]), self.dispatch.return_value
                )
                self.assertEqual("structuredContent" in result, expected >= "2025-06-18")
                self.assertEqual(
                    [c.args for c in self.dispatch.call_args_list],
                    [
                        ("afterwork_start", {}),
                        ("afterwork_write", TEXT),
                        ("afterwork_preview", {}),
                        ("afterwork_finish", {}),
                    ],
                )

    def test_no_finish_on_notification_eof_or_partial_line(self):
        notification = {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"name": "afterwork_finish"},
        }
        result = self.exchange(
            init(), READY, call(1, "start"), notification, encode(call(2, "finish")).rstrip(b"\n")
        )
        self.assertEqual(len(result), 2)
        self.dispatch.assert_called_once_with("afterwork_start", {})
        self.assertEqual(self.exchange(), [])

    def test_invalid_tool_inputs_never_reach_dispatch(self):
        bad = [
            dict(TEXT, name=n)
            for n in (
                "../private",
                "/abs",
                "a//b",
                "a/..",
                ".",
                "",
                "a\\b",
                "~/x",
                "C:/x",
                33,
                "a\nb",
            )
        ]
        bad += [
            dict(TEXT, role=[]),
            dict(TEXT, role="exec"),
            dict(TEXT, text=0),
            dict(TEXT, text="x\0y"),
            dict(TEXT, purpose="one\ntwo"),
            dict(TEXT, purpose="x" * 241),
            dict(TEXT, extra=True),
            {},
        ]
        requests = [call(i + 1, "write", **args) for i, args in enumerate(bad)]
        requests.extend(
            [
                call(50, "start", project="/"),
                call(51, "preview", path="anything"),
                call(52, "finish", job="other"),
            ]
        )
        responses = self.exchange(init(), READY, *requests)[1:]
        self.assertEqual(len(responses), len(requests))
        for response in responses:
            self.assertTrue(response["result"]["isError"])
        self.dispatch.assert_not_called()

    def test_invalid_protocol_or_unknown_tool(self):
        result = self.exchange(
            init(),
            READY,
            request(1, "resources/read"),
            call(2, "read"),
            request(3, "tools/call", name="afterwork_finish", arguments=None),
            request(4, "tools/call", name="afterwork_finish", task={}),
            call(None, "finish"),
            call(True, "finish"),
            call(0, "finish"),
            [call(5, "finish")],
        )
        self.assertEqual(
            [item["error"]["code"] for item in result[1:]],
            [-32601, -32602, -32602, -32602, -32600, -32600, -32600, -32600],
        )
        self.dispatch.assert_not_called()

    def test_only_march_2025_batches_and_notifications_silent(self):
        result = self.exchange(
            init("2025-03-26"), READY, [call(1, "start"), READY, call(2, "preview")], [READY]
        )
        self.assertEqual(len(result), 2)
        self.assertEqual([item["id"] for item in result[1]], [1, 2])
        self.assertEqual(self.dispatch.call_count, 2)

    def test_parse_errors_and_oversized_lines_leave_stream_usable(self):
        duplicate = encode(call(1, "finish")).replace(b'"id": 1', b'"id": 1,"id": 2')
        oversized = b" " * (2 * (mcp._LINE_LIMIT + 1)) + encode(call(3, "finish"))
        messages = (
            b"\xff\n",
            b"NaN\n",
            b'"\\ud800"\n',
            b"{\n",
            duplicate,
            b"[" * 2000 + b"]" * 2000 + b"\n",
            oversized,
        )
        replies = self.exchange(init(), READY, *messages, request(4, "ping"))[1:]
        self.assertEqual(len(replies), len(messages) + 1)
        for reply in replies[:-1]:
            self.assertIn("error", reply)
        self.assertEqual(replies[-1]["result"], {})
        self.dispatch.assert_not_called()

    def test_tool_errors_hide_internal_exceptions(self):
        self.dispatch.side_effect = [
            Problem("文件名已用过"),
            RuntimeError("secret"),
            {"ok": True},
        ]
        replies = self.exchange(
            init(), READY, call(1, "write", **TEXT), call(2, "preview"), call(3, "preview")
        )[1:]
        self.assertEqual([r["result"]["isError"] for r in replies], [True, True, False])
        self.assertIn("文件名已用过", str(replies))
        self.assertNotIn("secret", str(replies))
        self.assertNotIn("Traceback", str(replies))

    def test_tool_call_burst_is_bounded(self):
        with patch.object(mcp.time, "monotonic", return_value=1):
            replies = self.exchange(init(), READY, *(call(i, "preview") for i in range(1, 62)))
        self.assertTrue(replies[-1]["result"]["isError"])
        self.assertEqual(self.dispatch.call_count, 60)
