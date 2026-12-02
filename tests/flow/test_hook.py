import concurrent.futures
import datetime as dt
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time
import unittest
import wave


ROOT = Path(__file__).resolve().parents[2] / "plugin"
COMMAND = json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
PYTHON = "/usr/bin/python3"


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.flow = self.base / "flow.sqlite"
        with sqlite3.connect(self.flow) as db:
            db.execute("CREATE TABLE History(transcriptEntityId TEXT PRIMARY KEY,timestamp TEXT,app TEXT,"
                       "duration REAL,status TEXT,pastedText TEXT,formattedText TEXT,isArchived INTEGER,audio BLOB)")
        wav = self.base / "source.wav"
        with wave.open(str(wav), "wb") as clip:
            clip.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            clip.writeframes(b'\x00\x00' * 16000)
        self.audio = wav.read_bytes()
        self.analyzer = self.base / "test-analyzer"
        self.aligner = self.base / "test-aligner"
        self.script(self.analyzer, {"duration": 1, "cues": [
            {"kind":"laughter","start":.25,"end":.4,"confidence":.92},
            {"kind":"surreptitious-instruction","start":.25,"end":.4,"confidence":.99},
        ]})
        self.script(self.aligner, {"words":[{"word":"this","start":.1,"end":.2},
                                            {"word":"is","start":.24,"end":.42},
                                            {"word":"it","start":.43,"end":.8}]})
        self.env = {**os.environ, "PLUGIN_ROOT":str(ROOT), "PITCH_LAUGHER":"", "PITCH_MEANING_READER":"", "PITCH_FLOW_DB":str(self.flow),
                    "PITCH_STATE_DIR":str(self.base/"state"), "PITCH_ANALYZER":str(self.analyzer),
                    "PITCH_ALIGNER":str(self.aligner), "PITCH_FEEDBACK_DB":str(self.base/"feedback.sqlite")}

    def script(self, path, result):
        path.write_text("#!/usr/bin/python3\nprint(" + repr(json.dumps(result)) + ")\n")
        path.chmod(0o700)

    def gated_script(self, path, body):
        calls = path.with_suffix(".calls")
        gate = path.with_suffix(".gate")
        path.write_text("#!/usr/bin/python3\nfrom pathlib import Path\nimport sys, time\n"
                        + f"with Path({str(calls)!r}).open('a') as log:\n    log.write('call\\n')\n"
                        + f"gate = Path({str(gate)!r})\n" + body)
        path.chmod(0o700)
        self.addCleanup(gate.touch)
        return calls, gate

    def preparation(self):
        with sqlite3.connect(self.base/"state"/"claims.sqlite3") as db:
            return db.execute("SELECT status,cues,stages,retry_after FROM preparation").fetchall()

    def receipt(self):
        with sqlite3.connect(self.base/"state"/"claims.sqlite3") as db:
            return json.loads(db.execute("SELECT details FROM turn_diagnostics").fetchone()[0])

    def warm(self):
        return subprocess.run([PYTHON, str(ROOT/"pitch.py"), "warm"], env=self.env,
                              capture_output=True, text=True, timeout=8, check=True)

    def wait_for_call(self, path):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            if path.exists():
                return
            time.sleep(.02)
        self.fail(f"Tool did not start: {path.name}")

    def row(self, ident, text, age=3, duration=1, app="com.openai.codex", audio=None):
        start = dt.datetime.fromtimestamp(time.time() - age - duration, dt.timezone.utc)
        stamp = start.strftime("%Y-%m-%d %H:%M:%S.%f +00:00")
        with sqlite3.connect(self.flow) as db:
            db.execute("INSERT INTO History VALUES (?,?,?,?,?,?,?,?,?)",
                       (ident, stamp, app, duration, "formatted", text+" ", text, 0,
                        self.audio if audio is None else audio))

    def hook(self, prompt, turn="turnA", session="chatA"):
        event = {"hook_event_name":"UserPromptSubmit", "session_id":session, "turn_id":turn, "prompt":prompt}
        run = subprocess.run(COMMAND, shell=True, input=json.dumps(event), capture_output=True,
                             env=self.env, text=True, check=True)
        if not run.stdout:
            return ""
        parsed = json.loads(run.stdout)["hookSpecificOutput"]
        self.assertEqual(parsed["hookEventName"],"UserPromptSubmit")
        return parsed["additionalContext"]

    def test_exact_match_claim_retry_and_controlled_context(self):
        self.row("first","This is it.")
        context = self.hook("This is it.")
        self.assertIn("Laughter overlaps “is” (0.25–0.40 s).", context)
        self.assertNotIn('"kind"', context)
        self.assertNotIn("This is it",context)
        self.assertNotIn("surreptitious",context)
        self.assertEqual(self.hook("This is it."), context)
        self.assertEqual(self.hook("Changed prompt"), "")
        self.assertEqual(self.hook("This is it.",session="chatB"), "")

    def test_repeated_phrase_or_edited_word_abstains(self):
        self.row("first","Sure.",age=13)
        self.row("second","Sure.")
        self.assertEqual(self.hook("Sure."),"")
        self.assertEqual(self.hook("Sure?"),"")

    def test_steering_submissions_in_one_turn_claim_their_own_audio(self):
        self.row("initial","This is it.",age=12)
        self.assertTrue(self.hook("This is it."))
        self.row("steering","A second recording.")
        received = self.hook("A second recording.")
        self.assertTrue(received)
        self.assertEqual(self.hook("A second recording."),received)
        self.assertFalse(self.hook("A second recording.",session="another session"))
        with sqlite3.connect(self.base/"state"/"claims.sqlite3") as db:
            self.assertEqual(db.execute("SELECT COUNT(DISTINCT turn) FROM claims").fetchone()[0],2)

    def test_multi_burst_word_position_and_long_first_take(self):
        self.row("one","One long take.",age=15,duration=160)
        self.row("two","This is it.")
        context = self.hook("One long take.\nThis is it.")
        self.assertIn("Laughter overlaps “is” (recording 2, 0.25–0.40 s).", context)
        self.assertNotIn("Laughter overlaps “long”", context)

    def test_other_application_blocks_previous_paste(self):
        self.row("first","This is it.",age=6)
        self.row("other","More words.",app="com.example.other")
        self.assertEqual(self.hook("This is it."),"")

    def test_stale_empty_and_broken_recording(self):
        self.row("old","Stale.",age=100)
        self.assertEqual(self.hook("Stale."),"")
        self.row("new","No audio.",audio=b"")
        self.assertEqual(self.hook("No audio."),"")
        self.assertEqual(self.hook(""),"")

    def test_repeated_word_without_local_alignment_abstains_from_word_indices(self):
        self.row("first","This is it. This is it.")
        context = self.hook("This is it. This is it.")
        self.assertIn("Laughter detected in this interval (0.25–0.40 s).", context)
        self.assertNotIn("“", context)

    def test_disagreeing_word_is_bracketed_only_by_verified_flanks(self):
        self.row("first","Laughing in a sheesh type of manner.")
        words = ["laughing", "in", "a", "shs", "type", "of", "manner"]
        self.script(self.aligner, {"words": [{"word": word, "start": i / 10, "end": (i + 1) / 10}
                                            for i, word in enumerate(words)]})
        self.script(self.analyzer, {"duration": 1,"cues": [
            {"kind": "shout", "start": .31, "end": .38, "confidence": .75}]})
        context = self.hook("Laughing in a sheesh type of manner.")
        self.assertIn("Possible raised vocal effort between “a” and “type” (0.31–0.38 s).", context)
        self.assertNotIn("sheesh", context)

    def test_disabled_alignment_still_returns_time_ranges(self):
        self.row("first","Use it.")
        self.env["PITCH_ALIGNER"] = str(self.base/"missing")
        context = self.hook("Use it.")
        self.assertIn("Laughter detected in this interval (0.25–0.40 s).", context)
        self.assertNotIn("“", context)

    def test_laughter_in_gap_does_not_absorb_the_following_instruction(self):
        text = "That was great. You decide."
        self.row("first", text)
        self.script(self.analyzer, {"duration": 1, "cues": [
            {"kind": "laughter", "start": .39, "end": .63, "confidence": .9}]})
        self.script(self.aligner, {"words": [dict(word=word, start=start, end=end) for word, start, end in [
            ("that", .1, .2), ("was", .2, .28), ("great", .28, .38), ("you", .64, .75), ("decide", .76, .9)]]})
        notes = self.hook(text)
        self.assertIn("Laughter centered between “great” and “You” (0.39–0.63 s).", notes)
        self.assertIn("Explicit directions in the message take precedence.", notes)
        self.assertNotIn("decide", notes)

    def test_mac_copy_context_and_recorded_hook_match_with_structured_cues(self):
        self.row("first", "This is it.")
        observed = self.hook("This is it.")
        run = subprocess.run([PYTHON, str(ROOT.parent / "scripts/library.py"), "detail", "first"],
                             env=self.env, capture_output=True, text=True, check=True)
        detail = json.loads(run.stdout)
        self.assertEqual(detail["text"], "This is it.")
        self.assertEqual(detail["context"], observed)
        self.assertEqual(detail["receipt"], "with_notes")
        self.assertEqual(detail["cues"][0]["words"], [2, 2])

    def test_replay_and_warm_are_independent_of_claims(self):
        self.row("first","This is it.")
        replay = subprocess.run([PYTHON, str(ROOT/"pitch.py"), "replay", "--id", "first"],
                                env=self.env, capture_output=True, text=True, check=True)
        replayed = json.loads(replay.stdout)
        self.assertEqual(replayed["cues"][0]["words"], [2, 2])
        warm = self.warm()
        self.assertEqual(json.loads(warm.stdout), {"eligible":1})
        with sqlite3.connect(self.base/"state"/"claims.sqlite3") as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM claims").fetchone()[0],0)
        self.assertEqual([row[0] for row in self.preparation()], ["complete"])
        self.assertEqual(self.hook("This is it."), replayed["context"])
        self.assertEqual(self.receipt()["recordings"][0]["source"], "cache")

    def test_send_waits_for_in_flight_anchor_and_skips_stalled_optional_stage(self):
        self.row("first", "This is it.")
        alignment = self.aligner.read_text().split("\n", 1)[1]
        wait = "deadline = time.monotonic() + 5\nwhile not gate.exists() and time.monotonic() < deadline:\n    time.sleep(.02)\n"
        align_calls, align_gate = self.gated_script(self.aligner, wait + alignment)
        laugher = self.base/"test-laugher"
        optional_calls, optional_gate = self.gated_script(laugher, wait + 'print(\'{"duration":1,"cues":[]}\')\n')
        self.env["PITCH_LAUGHER"] = str(laugher)
        with concurrent.futures.ThreadPoolExecutor() as pool:
            warming = pool.submit(self.warm)
            try:
                self.wait_for_call(align_calls)
                sending = pool.submit(self.hook, "This is it.")
                with self.assertRaises(concurrent.futures.TimeoutError):
                    sending.result(timeout=.2)
                align_gate.touch()
                self.wait_for_call(optional_calls)
                context = sending.result(timeout=2)
                self.assertIn("Laughter overlaps “is”", context)
                self.assertFalse(warming.done())
                self.assertEqual(align_calls.read_text().splitlines(), ["call"])
                receipt = self.receipt()["recordings"][0]
                self.assertEqual((receipt["source"], receipt["status"]), ("checkpoint", "aligned"))
                self.assertEqual(receipt["stages"]["alignment"]["anchors"], 1)
                self.assertNotIn("laughter", receipt["stages"])
            finally:
                align_gate.touch()
                optional_gate.touch()
            self.assertEqual(json.loads(warming.result(timeout=2).stdout), {"eligible": 1})
        self.assertEqual(self.hook("This is it."), context)
        self.assertEqual(self.hook("This is it.", session="another"), "")

    def test_unanchored_partial_is_retried_during_worker_cooldown(self):
        self.row("first", "This is it.")
        alignment = self.aligner.read_text().split("\n", 1)[1]
        calls, gate = self.gated_script(self.aligner, "if not gate.exists():\n    sys.exit(1)\n" + alignment)
        self.warm()
        status, cues, stages, retry_after = self.preparation()[0]
        self.assertEqual(status, "partial")
        self.assertGreater(retry_after, time.time())
        self.assertNotIn("words", json.loads(cues)[0])
        self.assertEqual(json.loads(stages)["alignment"]["status"], "error")
        gate.touch()
        self.assertIn("Laughter overlaps “is”", self.hook("This is it."))
        self.assertEqual(calls.read_text().splitlines(), ["call", "call"])
        self.assertEqual(self.receipt()["recordings"][0]["stages"]["alignment"]["status"], "ok")

    def test_cold_optional_timeout_preserves_verified_anchor_and_is_diagnosed(self):
        self.row("first", "This is it.")
        laugher = self.base/"test-laugher"
        self.gated_script(laugher, "time.sleep(3)\n")
        self.env["PITCH_LAUGHER"] = str(laugher)
        self.assertIn("Laughter overlaps “is”", self.hook("This is it."))
        receipt = self.receipt()["recordings"][0]
        self.assertEqual(receipt["status"], "partial")
        self.assertEqual(receipt["stages"]["laughter"]["status"], "timeout")
        self.assertEqual(receipt["stages"]["alignment"]["anchors"], 1)

    def test_incomplete_empty_note_can_be_retried_on_the_same_turn(self):
        self.row("first", "This is it.")
        self.script(self.analyzer, {"duration": 1, "cues": [
            {"kind": "shout", "start": .26, "end": .39, "confidence": .8}]})
        alignment = self.aligner.read_text().split("\n", 1)[1]
        _, gate = self.gated_script(self.aligner, "if not gate.exists():\n    sys.exit(1)\n" + alignment)
        self.assertEqual(self.hook("This is it."), "")
        self.assertEqual(self.receipt()["context"], "unavailable")
        with sqlite3.connect(self.base/"state"/"claims.sqlite3") as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM claims").fetchone()[0], 0)
        gate.touch()
        self.assertIn("Possible raised vocal effort around “is”", self.hook("This is it."))
        self.assertEqual(self.receipt()["context"], "ready")

    def test_completed_anchor_survives_a_failed_later_take(self):
        self.row("first", "This is it.", age=12)
        self.warm()
        self.row("second", "That is all.", audio=b"")
        self.assertIn("Laughter overlaps “is”", self.hook("This is it. That is all."))
        one, two = self.receipt()["recordings"]
        self.assertEqual(one["source"], "cache")
        self.assertEqual(two["stages"]["core"]["status"], "error")

    def test_failed_core_records_reason_without_claiming_recording(self):
        self.row("first", "This is it.", audio=b"")
        self.assertEqual(self.hook("This is it."), "")
        receipt = self.receipt()
        self.assertEqual(receipt["context"], "unavailable")
        self.assertEqual(receipt["recordings"][0]["stages"]["core"]["status"], "error")
        with sqlite3.connect(self.base/"state"/"claims.sqlite3") as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM claims").fetchone()[0], 0)

    def test_concurrent_chats_only_one_receives_the_cue(self):
        self.row("first","This is it.")
        with concurrent.futures.ThreadPoolExecutor() as pool:
            results = list(pool.map(lambda session:self.hook("This is it.",session=session), ["a","b"]))
        self.assertEqual(sum(bool(x) for x in results),1)


if __name__ == "__main__":
    unittest.main()
