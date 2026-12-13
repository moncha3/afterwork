"""Exercise real hook commands against a disposable project without a model or session."""

import argparse
import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path


def demo(program, interactive=False):
    with tempfile.TemporaryDirectory(prefix="afterwork-demo-") as temp:
        base = Path(temp).resolve()
        project = base / "studio"
        project.mkdir()
        aw = [sys.executable, "-I", "-B", str(program), "--home", str(base / "local")]

        def command(*args):
            return json.loads(subprocess.check_output([*aw, *args], cwd=project))

        commands = command("codex-hooks")["hooks"]
        turn = 0

        def send(name, prompt=None):
            payload = {
                "hook_event_name": name,
                "session_id": "sample",
                "cwd": str(project),
                "turn_id": str(turn),
                "prompt": prompt,
            }
            invocation = commands[name][0]["hooks"][0]["command"]
            reply = subprocess.check_output(
                ["/bin/sh", "-c", invocation], input=json.dumps(payload).encode(), cwd=project
            )
            if reply:
                assert name == "UserPromptSubmit"
                return json.loads(reply)["hookSpecificOutput"]["additionalContext"]
            return ""

        def run(text, action=None, interrupted=False):
            nonlocal turn
            turn += 1
            context = send("UserPromptSubmit", text)
            if action:
                action()
            finished = send("Interrupt" if interrupted else "Stop")
            assert not finished
            if interactive:
                if context:
                    print("本次会递给模型的短句（实验未联网）")
                    print(context)
                    if interrupted:
                        print("本轮中断，保留当前阶段。")
                    else:
                        print("仅在本机查看的待判断清单")
                        for row in command("review")["items"]:
                            print("  ", row["path"])
                else:
                    print("本次没有附加上下文。")
            return context

        def sound(number):
            with wave.open(str(project / f"take-{number}.wav"), "wb") as file:
                file.setparams((1, 2, 8000, 0, "NONE", ""))
                file.writeframes(bytes(1600 * number))

        if interactive:
            print("同一对话里的两次收工 · 本机模拟，不连接 AI")
            print("先放入一段虚构试音。可以输入「先别收工」「收工是什么意思」「收工」。")
            print("输入 1 增加试音，2 模拟收工时中断，回车退出。")
            print("收工后继续输入 1，再说一次「收工」，看看旧文件会不会重来。")
            run("试音", lambda: sound(1))
            while True:
                try:
                    line = input("\n你想试哪句话？  ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
                if not line:
                    break
                if line == "1":
                    num = turn + 1
                    run("试音", lambda: sound(num))
                    print(f"新增 take-{num}.wav")
                elif line == "2":
                    run("收工", interrupted=True)
                else:
                    run(line)
            return

        assert not run("试音", lambda: sound(1))
        assert not run("收工是什么意思？")
        assert not run("先别收工", lambda: (project / "proof.tmp").touch())
        assert run("收工", interrupted=True)
        assert command("review")["state"] == "no-review"
        print("1.", run("好啦，收工！"))
        first = command("review")
        assert {row["path"] for row in first["items"]} == {"take-1.wav", "proof.tmp"}
        assert not run("收工")
        assert not run("下一版", lambda: sound(2))
        print("2.", run("收工"))
        last = command("review")
        assert [row["path"] for row in last["items"]] == ["take-2.wav"]
        assert last["id"] != first["id"]
        assert len(list(project.iterdir())) == 3
        print("Two stages. Three files retained. No model requests.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "program", type=Path, nargs="?", default=Path(__file__).resolve().parents[1] / "aw"
    )
    parser.add_argument("--interactive", action="store_true")
    args = parser.parse_args()
    demo(args.program.resolve(strict=True), args.interactive)
