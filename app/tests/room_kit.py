"""A model server that behaves as meshpool's gateway may: it takes any max_tokens, counts thinking and answer together and
stops at its own limit, saying so ("length"), saying nothing (no finish reason) or just closing the stream. The model behind
it writes one long script and runs it, as a small model does: in one call unless it was told that a reply is too short for
that, and going on from the last line when it is told what was kept. What it has written it reads from the chat it is sent,
never from its own memory, so a Stop, a new message or a restart is no different to it."""
import http.server
import json
import re
import threading

FILE = '"$TMPDIR/build.py"'


class Gateway:
    def __init__(self, script: str, final: str, limit=16384, says="length", thinks=4000, usage=True, before_line=None, listens=True):
        self.lines, self.final = script.splitlines(), final
        self.limit, self.says, self.thinks, self.usage, self.before_line = limit, says, thinks, usage, before_line
        self.listens = listens                  # it thinks less when it is asked to
        self.reqs, self.used, self.cut, self.sent_lines = [], [], 0, 0
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_error(404)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                outer.answer(self, body)

            def log_message(self, *a):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()

    # ---- the model
    def written(self, messages) -> tuple:
        """(lines of the script that are in the file, whether it was run) as the chat tells it."""
        got, ran = 0, False
        results = {m.get("tool_call_id"): str(m.get("content")) for m in messages if m["role"] == "tool"}
        for m in messages:
            for c in m.get("tool_calls") or []:
                said = results.get(c["id"], "")
                script = str((json.loads(c["function"]["arguments"]).get("command") or [""])[-1])
                kept = re.search(r"now has (\d+) line", said)
                if kept:
                    got = int(kept.group(1))
                elif "<<'EOF'" in script and "not run" not in said and "Stopped" not in said:
                    got += len(script.split("\n")) - 2
                elif script.startswith("python3") and "[exit 0]" in said:
                    ran = True
        return got, ran

    def next(self, body) -> dict:
        tools = {t["function"]["name"]: t["function"]["description"] for t in body.get("tools") or []}
        if "shell" not in tools or body.get("tool_choice") == "none":
            return {"content": self.final}
        got, ran = self.written(body["messages"])
        if ran:
            last = body["messages"][-2:]
            begun = str(last[0].get("content")) if "Your reply was cut off" in str(last[-1].get("content")) else ""
            return {"content": self.final[len(begun):]}
        if got >= len(self.lines):
            return {"command": f"python3 {FILE}"}
        told = re.search(r"more than (\d+) lines in parts|about (\d+) lines a call", tools["shell"] + str(body["messages"][-1].get("content")))
        n = int(told.group(1) or told.group(2)) if told else len(self.lines)
        part = self.lines[got:got + n]
        return {"command": f"cat {'>>' if got else '>'} {FILE} <<'EOF'\n" + "\n".join(part) + "\nEOF"}

    # ---- the gateway
    def answer(self, h, body):
        self.reqs.append(body)
        do = self.next(body)
        thinks = self.thinks // 5 if self.listens and body.get("reasoning_effort") == "low" else self.thinks
        room, think = self.limit * 4, "I weigh the case. " * (thinks * 4 // 18)       # four letters a token
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.end_headers()

        def send(delta, finish=None, usage=None):
            ev = {"id": "r", "choices": [{"index": 0, "delta": delta, "finish_reason": finish}] if usage is None else [], **({"usage": usage} if usage else {})}
            h.wfile.write(b"data: " + json.dumps(ev).encode() + b"\n\n")
            h.wfile.flush()
        think = think[:room]
        send({"role": "assistant", "reasoning_content": think})
        left, cut = room - len(think), False
        if "command" in do:
            args = json.dumps({"command": ["bash", "-lc", do["command"]]})
            cut = len(args) > left
            if left:
                send({"tool_calls": [{"index": 0, "id": f"c{len(self.reqs)}", "type": "function", "function": {"name": "shell", "arguments": ""}}]})
            for i in range(0, min(len(args), left), 4000):
                if self.before_line:
                    self.before_line(i)
                send({"tool_calls": [{"index": 0, "function": {"arguments": args[i:min(i + 4000, left)]}}]})
            self.sent_lines += max(0, args[:left].count("\\n") - 1)
            out = min(len(args), left)
        else:
            cut = len(do["content"]) > left
            send({"content": do["content"][:left]})
            out = min(len(do["content"]), left)
        used = self.limit if cut else (len(think) + out) // 4
        self.used.append(used)
        self.cut += cut
        if cut and self.says == "closes":
            return
        send({}, "length" if cut and self.says == "length" else None if cut else "tool_calls" if "command" in do else "stop")
        if self.usage:
            send({}, usage={"prompt_tokens": len(json.dumps(body)) // 4, "completion_tokens": used})
        h.wfile.write(b"data: [DONE]\n\n")
