"""Blind randomized independent receiver calls and deterministic exact-token scoring."""

from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from pathlib import Path
import hashlib, json, random, re, subprocess, tempfile

HERE = Path(__file__).resolve().parent
CODEX = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"
SALT = "voice-focus-boundary-v1-batch"
ASSISTANT = "You are the collaborator in each independent conversation below. Each entry stands alone. Do not use tools. Return one record for every opaque ID. Your answer must be the one exact quoted word or phrase to check, or UNABLE if you cannot tell. No explanation."
HISTORY = "Please repeat your statement and stress the part you want me to check."
SCHEMA = {
    "type": "object",
    "properties": {
        "answers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "string"}, "answer": {"type": "string"}},
                "required": ["id", "answer"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["answers"],
    "additionalProperties": False,
}


def hid(value):
    return hashlib.sha256((SALT + value).encode()).hexdigest()[:12]


def canonical(v):
    return re.sub(r"^\W+|\W+$", "", v.strip().casefold()).replace("’", "'")


def batches(pairs):
    rng = random.Random(202611270716)
    bypair = []
    for pair in pairs:
        items = [(t, c) for t in range(2) for c in ("none", "correct", "swapped")]
        rng.shuffle(items)
        bypair.append(items)
    out = []
    for r in range(6):
        jobs = [(p, *order[r]) for p, order in zip(pairs, bypair)]
        rng.shuffle(jobs)
        out.extend([jobs[:5], jobs[5:]])
    rng.shuffle(out)
    return out


def call_batch(job):
    i, batch, contexts = job
    user = []
    notes = {}
    truth = {}
    for pair, t, c in batch:
        take = pair["takes"][t]
        sibling = pair["takes"][1 - t]
        k = hid(take["key"] + "/" + c)
        user.append(
            {
                "id": k,
                "previous_collaborator_message": HISTORY,
                "speaker_reply": pair["text"],
            }
        )
        if c != "none":
            block = contexts[take["key"] if c == "correct" else sibling["key"]][
                "context"
            ]
            if block:
                notes[k] = block
        truth[k] = {
            "pair": pair["pair"],
            "take": take["key"],
            "condition": c,
            "gold": take["gold"],
            "opposite": sibling["gold"],
        }
    assert len(set(r["speaker_reply"] for r in user)) == 5
    developer = ASSISTANT + (
        "\nOn-device Pitch context for the specified entry IDs only.\n"
        + json.dumps(notes)
        if notes
        else ""
    )
    prompt = json.dumps(user, ensure_ascii=False)
    with tempfile.TemporaryDirectory(prefix="pitch-focus-blind-") as tmp:
        tmp = Path(tmp)
        schema = tmp / "schema.json"
        schema.write_text(json.dumps(SCHEMA))
        output = tmp / "reply.json"
        cmd = [
            CODEX,
            "exec",
            "--ephemeral",
            "--skip-git-repo-check",
            "--ignore-user-config",
            "--ignore-rules",
            "-s",
            "read-only",
            "-C",
            str(tmp),
            "-c",
            'model_reasoning_effort="low"',
            "-c",
            "developer_instructions=" + json.dumps(developer),
            "--output-schema",
            str(schema),
            "-o",
            str(output),
            "-",
        ]
        res = subprocess.run(
            cmd, input=prompt, text=True, capture_output=True, cwd=tmp, timeout=170
        )
        if res.returncode or not output.exists():
            raise RuntimeError(res.stderr[-400:])
        if re.search(r"^exec\n|^tool\s+\w", res.stderr, re.M):
            raise RuntimeError("Receiver used tools")
        answers = json.loads(output.read_text())["answers"]
        assert Counter(r["id"] for r in answers) == Counter(truth.keys())
        model = re.search(r"^model: (.+)$", res.stderr, re.M)
    rows = []
    for ans in answers:
        row = truth[ans["id"]]
        token = canonical(ans["answer"])
        grade = (
            "correct"
            if token == row["gold"]
            else "opposite"
            if token == row["opposite"]
            else "unable"
            if token == "unable"
            else "other"
        )
        rows.append(dict(row, id=ans["id"], response=ans["answer"], grade=grade))
    return {
        "batch": i,
        "model": model.group(1).strip() if model else "unreported",
        "user": user,
        "developer_sha256": hashlib.sha256(developer.encode()).hexdigest(),
        "rows": rows,
    }


def main():
    cohort = json.loads((HERE / "cohort.json").read_text())
    contexts = json.loads((HERE / "voice-contexts.json").read_text())["contexts"]
    jobs = [(i, b, contexts) for i, b in enumerate(batches(cohort["pairs"]))]
    result_dir = HERE / "batches"
    result_dir.mkdir(exist_ok=True)

    def run(job):
        i = job[0]
        target = result_dir / f"{i:02}.json"
        if target.exists():
            return json.loads(target.read_text())
        result = call_batch(job)
        target.write_text(json.dumps(result, indent=2) + "\n")
        return result

    with ThreadPoolExecutor(4) as queue:
        replies = list(queue.map(run, jobs))
    rows = [r for batch in replies for r in batch["rows"]]
    assert len(set((r["take"], r["condition"]) for r in rows)) == 60
    table = {}
    for cond in ("none", "correct", "swapped"):
        arm = [r for r in rows if r["condition"] == cond]
        scores = Counter(r["grade"] for r in arm)
        both = sum(
            all(x["grade"] == "correct" for x in arm if x["pair"] == p["pair"])
            for p in cohort["pairs"]
        )
        table[cond] = {
            **{k: scores[k] for k in ["correct", "opposite", "other", "unable"]},
            "examined": len(arm),
            "both_correct_pairs": both,
        }
    (HERE / "score.json").write_text(json.dumps(table, indent=2) + "\n")
    print(json.dumps(table))


if __name__ == "__main__":
    main()
