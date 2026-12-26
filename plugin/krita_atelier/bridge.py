"""Local-only command bridge, loaded as a Krita Extension."""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import traceback
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

from krita import Extension
from PyQt5.QtCore import QTimer
from PyQt5.QtGui import QIcon
from PyQt5.QtNetwork import QLocalServer
from PyQt5.QtWidgets import QApplication

from . import mask_bounds
from .brush import Batch
from .geometry import Fault, integer, require
from .studio import Studio, png_preview, uid, writable


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def changes(tool, a):
    if tool == "transaction":
        return True
    if tool == "reference" or (tool == "guides" and a.get("action") != "draw"):
        return False
    if tool in ("brushes", "palette", "selection", "layers") and not a.get("action"):
        return False
    return tool not in ("preview", "studio_state") and a.get("action") not in (
        "list",
        "get",
        "sample",
        "inspect",
        "batches",
    )


class Atelier(Extension):
    def __init__(self, app, config):
        super().__init__(app)
        self.studio = Studio(config["output"], config.get("managedOnly", False))
        self.full_journal = config.get("journal") == "full"
        self.recorded = set()
        self.home = Path(config["home"])
        self.run = self.home / ".local" / "run"
        self.run.mkdir(parents=True, exist_ok=True)
        self.journal = self.home / ".local" / "history"
        self.journal.mkdir(parents=True, exist_ok=True)
        self.active = self.run / "bridge.json"
        self.session = secrets.token_hex(8)
        self.secret = secrets.token_hex(32)
        self.pipe = "KritaAtelier-" + self.session
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self.accept)
        self.clients = {}
        self.busy = False
        self.paused = False
        self.cancel = False
        self.job = None
        self.receipts = OrderedDict()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.pump)

    def setup(self):
        if self.server.isListening():
            return
        if not self.server.listen(self.pipe):
            raise RuntimeError(self.server.errorString())
        tmp = self.run / (self.session + ".tmp")
        tmp.write_bytes(encode(dict(pipe=self.pipe, token=self.secret, pid=os.getpid(), version=1)))
        tmp.replace(self.active)
        QApplication.instance().aboutToQuit.connect(self.shutdown)

    def shutdown(self):
        self.timer.stop()
        self.server.close()
        try:
            if json.loads(self.active.read_text("utf-8"))["pipe"] == self.pipe:
                self.active.unlink()
        except (OSError, ValueError, KeyError):
            pass

    def createActions(self, window):
        action = window.createAction(
            "krita_atelier_pause", "Atelier · Pause / Resume Painting", "tools/scripts"
        )
        action.setCheckable(True)
        action.setChecked(self.paused)
        action.triggered.connect(lambda state: self.control("pause" if state else "resume"))
        stop = window.createAction(
            "krita_atelier_stop", "Atelier · Stop Current Batch", "tools/scripts"
        )
        stop.triggered.connect(lambda _: self.control("stop"))
        for cmd, caption in (("undo_batch", "Undo Paint Batch"), ("redo_batch", "Redo Paint Batch")):
            item = window.createAction("krita_atelier_" + cmd, "Atelier · " + caption, "tools/scripts")
            item.triggered.connect(lambda _, op=cmd: self.local_history(op))

    def local_history(self, action):
        doc = self.studio.app.activeDocument()
        if doc:
            opts = dict(doc=self.studio.record(doc)["doc"], action=action)
            try:
                self.handle(None, "history", opts, secrets.token_hex(12))
            except Exception as exc:
                self.reply(None, dict(ok=False, message=str(exc)))

    def accept(self):
        while self.server.hasPendingConnections():
            client = self.server.nextPendingConnection()
            if len(self.clients) >= 12:
                client.abort()
                client.deleteLater()
                continue
            self.clients[client] = bytearray()
            client.disconnected.connect(lambda c=client: self.drop(c))
            client.readyRead.connect(lambda c=client: self.read(c))
            deadline = QTimer(client)
            deadline.setSingleShot(True)
            deadline.timeout.connect(
                lambda c=client: c.abort() if self.clients.get(c) is not None else None
            )
            deadline.start(8000)
            if client.bytesAvailable():
                QTimer.singleShot(0, lambda c=client: self.read(c))

    def drop(self, sock):
        self.clients.pop(sock, None)
        sock.deleteLater()

    def reply(self, sock, body):
        if sock is None:
            win = self.studio.app.activeWindow()
            view = win.activeView() if win else None
            if view:
                if body["ok"]:
                    message = (
                        "Undid" if body.get("action") == "undo_batch" else "Redid"
                    ) + f" {body.get('completed', 0)} " + ("transaction steps" if body.get("transaction") else "strokes")
                else:
                    message = body.get("message", "No batch available")
                view.showFloatingMessage("Atelier · " + message, QIcon(), 2600, 1)
            return
        if sock not in self.clients:
            return
        sock.write(encode(body) + b"\n")
        sock.flush()
        sock.disconnectFromServer()

    def failure(self, error):
        if isinstance(error, Fault):
            return {"code": error.code, "message": str(error)[:512]}
        with (self.run / "errors.log").open("a", encoding="utf-8") as f:
            f.write(traceback.format_exc() + "\n")
        return {"code": "KRITA", "message": str(error)[:512]}

    def read(self, sock):
        buf = self.clients.get(sock)
        if buf is None:
            return
        buf.extend(bytes(sock.readAll()))
        if len(buf) > 2000000:
            sock.abort()
            return
        if b"\n" not in buf:
            return
        self.clients[sock] = None
        try:
            req = json.loads(buf)
            token = req.get("token")
            require(
                isinstance(token, str) and hmac.compare_digest(self.secret, token),
                "Invalid session",
                "AUTH",
            )
            tool, opts, key = req["tool"], req["args"], req["id"]
            require(
                isinstance(opts, dict)
                and isinstance(tool, str)
                and isinstance(key, str)
                and re.fullmatch(r"[-a-zA-Z0-9_.:]{1,100}", key),
                "Malformed request",
            )
            self.handle(sock, tool, opts, key)
        except Exception as e:
            self.reply(sock, {"ok": False, **self.failure(e)})

    def control(self, action):
        if action in ("pause", "resume"):
            self.paused = action == "pause"
            toggle = self.studio.app.action("krita_atelier_pause")
            if toggle:
                toggle.setChecked(self.paused)
        elif action == "stop" and self.job:
            self.cancel = True
        b = self.job["batch"] if self.job else None
        return dict(
            busy=self.busy,
            paused=self.paused,
            active_op=self.job["id"] if self.job else None,
            completed=b.done if b else 0,
            requested=len(b.jobs) if b else 0,
        )

    def handle(self, sock, tool, opts, key):
        if tool == "studio_state":
            action = opts.get("action", "get")
            if action == "receipt":
                receipt = self.receipts.get(opts.get("lookup"))
                require(receipt, "No completed receipt in this session", "NO_RECEIPT")
                self.reply(sock, {"ok": True, "receipt": receipt[1]})
            else:
                state = self.control(action)
                if not self.busy and action == "get":
                    state.update(self.studio.state())
                    state["journal"] = "full" if self.full_journal else "frames"
            self.reply(sock, {"ok": True, "session": self.session, **state})
            return
        digest = hashlib.sha256(encode([tool, opts])).hexdigest()
        if key in self.receipts:
            old, previous = self.receipts[key]
            require(old == digest, "op_id already used with different input", "DUPLICATE")
            self.reply(sock, {**previous, "replayed_receipt": True})
            return
        require(not self.busy, "Another operation is in progress. Read studio_state.", "BUSY")
        require(not (self.paused and changes(tool, opts)), "Atelier paused", "PAUSED")
        require(not QApplication.activeModalWidget(), "Dismiss the modal dialog in Krita", "DIALOG")
        self.busy = True
        self.cancel = False
        self.job = dict(
            sock=sock, id=key, digest=digest, tool=tool, opts=opts, start=time.monotonic(), batch=None
        )
        # Krita's layer docker has a delayed node update queue. waitForDone() only
        # waits for image jobs. Closing too soon can crash KisNodeModel in 5.3.5.
        if tool == "canvas" and opts.get("action") == "close":
            QTimer.singleShot(950, self.execute)
        else:
            self.execute()

    def execute(self):
        tool, opts = self.job["tool"], self.job["opts"]
        try:
            require(not QApplication.activeModalWidget(), "Krita opened a dialog", "DIALOG")
            require(not self.paused or not changes(tool, opts), "Atelier paused", "PAUSED")
            if "preview" in opts:
                require(isinstance(opts["preview"], dict), "preview must be a region/options object")
            if tool in ("paint", "fill"):
                integer(opts.get("delay_ms", 0), 0, 100)
            if tool == "transaction":
                from .transaction import execute
                result, steps = execute(self.studio, opts, self.job["id"])
                self.job["opts"] = {**opts, "steps": steps}
                self.finish(result)
                return
            result = self.studio.dispatch(tool, opts)
            if isinstance(result, Batch):
                self.job["record"] = self.studio.record(result.doc)
                self.studio.ledger.begin(result, opts.get("batch_history", True))
                self.job["batch"] = result
                result.suspend()
                self.timer.start(0)
            elif tool == "canvas" and "closed" in result:
                QTimer.singleShot(180, lambda: self.finish(result))
            else:
                self.finish(result)
        except Exception as e:
            failure = self.failure(e)
            if tool == "transaction":
                failure.update(rolled_back=getattr(e, "rolled_back", False),
                               failed_at=getattr(e, "stage", "validation"),
                               applied_maybe=failure.get("code") == "ROLLBACK")
            self.finish({}, failure)

    def pump(self):
        if not self.job:
            return
        batch = self.job["batch"]
        opts = self.job["opts"]
        try:
            if self.cancel:
                raise Fault(
                    "STOPPED", "Stopped at a stroke boundary. Completed strokes remain editable."
                )
            if self.paused:
                self.timer.start(80)
                return
            require(not QApplication.activeModalWidget(), "Krita opened a modal dialog", "DIALOG")
            doc, view = self.studio.current(opts)
            require(
                view == batch.view and uid(doc.activeNode()) == uid(batch.node),
                "View or active layer changed. Inspect before continuing.",
                "TARGET_CHANGED",
            )
            writable(batch.node)
            start = time.monotonic()
            while batch.done < len(batch.jobs):
                batch.step()
                if (
                    self.cancel
                    or self.paused
                    or opts.get("delay_ms")
                    or time.monotonic() - start >= (0.048 if batch.fast else 0.018)
                ):
                    break
                if batch.done % (48 if batch.fast else 8) == 0:
                    break
            if not batch.fast:
                doc.waitForDone()
            if batch.done == len(batch.jobs):
                self.finish({"layer_id": uid(batch.node), **getattr(batch, "extra", {})})
            else:
                self.timer.start(max(1, opts.get("delay_ms", 0)))
        except Exception as e:
            self.finish({}, self.failure(e))

    def finish(self, result, error=None):
        j = self.job
        if not j:
            return
        key, opts, tool, batch = j["id"], j["opts"], j["tool"], j["batch"]
        message = {"ok": error is None, "op_id": key, **result}
        if error:
            message.update(error)
        try:
            doc = self.studio.app.activeDocument()
            rec = j.get("record") or (self.studio.record(doc) if doc else None)
            if (
                rec
                and tool != "canvas"
                and changes(tool, opts)
                and (not error or (batch and batch.done))
            ):
                rec["revision"] += 1
            if rec and tool != "canvas":
                message.update(doc=rec["doc"], revision=rec["revision"])
            if batch:
                message.update(
                    completed=batch.done,
                    requested=batch.requested,
                    skipped=batch.skipped,
                    segments=batch.segments,
                    fast=batch.fast,
                    deferred_filters=len(batch.suspended),
                )
                live = batch.doc in self.studio.app.documents()
                same_view = (
                    live
                    and doc == batch.doc
                    and self.studio.app.activeWindow().activeView() == batch.view
                )
                if live:
                    try:
                        batch.doc.waitForDone()
                    finally:
                        batch.resume_filters()
                        if same_view:
                            batch.pen.restore()
                    batch.doc.waitForDone()
                    # Native paint jobs already post their dirty regions. Raw mask writes
                    # and re-enabling suspended filters need an explicit composite.
                    expanded = mask_bounds.sync(batch.doc, batch.node) if batch.done else 0
                    full = bool(batch.raw_dirty or expanded or batch.suspended or error or not same_view)
                    if full:
                        batch.doc.refreshProjection()
                        batch.doc.waitForDone()
                    message.update(
                        expanded_masks=expanded,
                        projection_update="full" if full else "incremental",
                    )
                    message["reversible"] = self.studio.ledger.finish(
                        rec["doc"], key, uid(batch.node), batch
                    )
                if same_view and not error and opts.get("preview") is not None:
                    message.update(png_preview(doc, opts["preview"]))
            message["elapsed_ms"] = round((time.monotonic() - j["start"]) * 1000)
            if changes(tool, opts):
                self.log_operation(j, message)
        except Exception as e:
            message.update(ok=False, **self.failure(e), applied_maybe=True)
        finally:
            if changes(tool, opts):
                self.receipts[key] = (j["digest"], {k: v for k, v in message.items() if k != "image"})
                if len(self.receipts) > 512:
                    self.receipts.popitem(last=False)
            self.job = None
            self.busy = False
            self.reply(j["sock"], message)

    def log_operation(self, job, message):
        """Only explicit frames and their checkpoint metadata persist by default."""
        tool, opts, batch = job["tool"], job["opts"], job["batch"]
        token = opts.get("doc")
        frame = (batch and batch.done or tool == "transaction") and opts.get("record_frame") and message["ok"]
        checkpoint = tool == "checkpoint" and message["ok"] and token in self.recorded
        if not self.full_journal and not frame and not checkpoint:
            return
        if self.full_journal:
            args = {**opts, "strokes": batch.specs[: batch.done]} if batch else dict(opts)
            result = {k: v for k, v in message.items() if k != "image"}
        else:
            args = {"doc": token}
            result = {"ok": True}
        if checkpoint:
            args["file"] = Path(message["path"]).relative_to(self.studio.output).as_posix()
        record = dict(time=datetime.now(timezone.utc).isoformat(), tool=tool, args=args, result=result)
        if frame:
            pic = (
                message
                if (tool == "transaction" or opts.get("preview") == {}) and "image" in message
                else png_preview(self.studio.app.activeDocument(), {"max_side": 1280})
            )
            # Unique even after the in-memory receipt cache evicts a caller's key.
            path = self.journal / self.session / (secrets.token_hex(16) + ".png")
            path.parent.mkdir(exist_ok=True)
            with path.open("xb") as target:
                target.write(base64.b64decode(pic["image"]))
            record["frame"] = path.name
            if batch:
                args["layer"] = opts["layer"]
                result["completed"] = batch.done
            else:
                result["strokes"] = message["strokes"]
            self.recorded.add(token)
        with (self.journal / (self.session + ".jsonl")).open("ab") as stream:
            stream.write(encode(record) + b"\n")
