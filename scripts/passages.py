"""Explain local passage readings with separate wording and delivery evidence.

This is a deterministic interpretation of explicit wording and measured cues.
Word timestamps must come from this take's recognizer, never from text length.
"""

import math
import re

WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
EMOTIONS = {
    "sad": ("sadness", "sadness"), "unhappy": ("sadness", "sadness"),
    "devastated": ("sadness", "sadness"), "heartbroken": ("sadness", "sadness"),
    "happy": ("joy", "happiness"), "glad": ("joy", "happiness"),
    "excited": ("joy", "excitement"), "delighted": ("joy", "delight"),
    "angry": ("frustration", "anger"), "frustrated": ("frustration", "frustration"),
    "furious": ("frustration", "anger"), "annoyed": ("frustration", "annoyance"),
    "afraid": ("fear", "fear"), "scared": ("fear", "fear"),
    "anxious": ("fear", "anxiety"), "worried": ("fear", "worry"),
    "disgusted": ("disgust", "disgust"), "confused": ("uncertainty", "confusion"),
    "unsure": ("uncertainty", "uncertainty"), "grateful": ("joy", "gratitude"),
    "relieved": ("joy", "relief"), "disappointed": ("sadness", "disappointment"),
    "hurt": ("sadness", "hurt"), "lonely": ("sadness", "loneliness"),
}
SELF_REPORT = re.compile(
    r"\bi(?:['’]m| am| feel| felt| was| used to be| have been|['’]ve been| don['’]t feel| do not feel)\s+"
    r"(?P<modifiers>(?:(?:not|never|so|very|really|fucking|extremely|quite|a little|still|no longer)\s+)*)"
    r"(?P<emotion>" + "|".join(EMOTIONS) + r")\b", re.I)
INTENTS = {
    "playful": ("playful", "Playful or teasing", "playful or teasing"),
    "appreciation": ("joy", "Sincere appreciation", "sincere appreciation"),
    "correction": ("neutral", "Correction", "a correction"),
    "question": ("neutral", "Question", "a question"),
    "instruction": ("neutral", "Emphatic instruction", "an emphatic instruction"),
    "unsure": ("uncertainty", "Meaning uncertain", "uncertain"),
}
CONTEXT = re.compile(
    r"\b(?:said|says|say|asked|quoted|wrote|told|if|wish|hope|pretend|imagine|might|would|"
    r"think|thinks|thought|believe|believes|believed|wonder|wonders|wondered|whether|when|"
    r"whenever|unless|suppose|supposes|assume|assumes|assumed)\b", re.I)



def _tokens(text):
    return [m[0].casefold().replace("’", "'") for m in WORD.finditer(text)] if isinstance(text, str) else []


def _interval(entry):
    start, end = entry.get("start"), entry.get("end")
    return (all(type(v) in (int, float) and math.isfinite(v) for v in (start, end))
            and 0 <= start < end)


def matched_timings(text, raw_words):
    """Map recognizer words through unique matching context in both transcripts.

    Returned indices are 1-based transcript positions. A mismatch or repeated
    context stays unaligned. The supplied words must belong to this recording.
    """
    visible = _tokens(text)
    if not isinstance(raw_words, (list, tuple)):
        return []
    if any(not isinstance(w, dict) or not _interval(w) or len(_tokens(w.get("word", ""))) != 1
           for w in raw_words):
        return []
    if any(a["start"] > b["start"] for a, b in zip(raw_words, raw_words[1:])):
        return []
    audio = [_tokens(w["word"])[0] for w in raw_words]
    if audio == visible:
        return [dict(index=i + 1, word=entry["word"], start=entry["start"], end=entry["end"])
                for i, entry in enumerate(raw_words)]
    def unique_grams(tokens):
        grams = {}
        for size in range(1, min(7, len(tokens)) + 1):
            for index in range(len(tokens) - size + 1):
                key = tuple(tokens[index:index + size])
                grams[key] = None if key in grams else index
        return grams

    audio_grams, visible_grams = unique_grams(audio), unique_grams(visible)
    positions = {}
    for i, entry in enumerate(raw_words):
        for pad in (1, 2, 3, 0):
            left, right = max(0, i - pad), min(len(audio), i + pad + 1)
            needle = tuple(audio[left:right])
            if len(needle) < 3 and pad != 0:
                continue
            audio_hit, hit = audio_grams.get(needle), visible_grams.get(needle)
            if audio_hit is not None and hit is not None:
                index = hit + i - left + 1
                positions.setdefault(index, []).append(dict(index=index, word=entry["word"],
                                                            start=entry["start"], end=entry["end"],
                                                            audio_index=i, weak=pad == 0))
                break
    matched = [entries[0] for _, entries in sorted(positions.items()) if len(entries) == 1]
    if any(a["start"] > b["start"] or a["audio_index"] >= b["audio_index"]
           for a, b in zip(matched, matched[1:])):
        return []
    # A unique singleton needs nearby agreed context in the same relative
    # position. Matching a lone shared word in unrelated text is insufficient.
    accepted = []
    for index, entry in enumerate(matched):
        neighbors = matched[max(0, index - 1):index] + matched[index + 1:index + 2]
        if entry["weak"] and not any(
                abs(entry["index"] - other["index"]) <= 3
                and entry["index"] - other["index"] == entry["audio_index"] - other["audio_index"]
                for other in neighbors):
            continue
        accepted.append({key: entry[key] for key in ("index", "word", "start", "end")})
    return accepted


def _passages(text):
    # Conjunctions starting a new first-person clause preserve changes within
    # one sentence. Every quote remains a substring of the submitted transcript.
    boundary = re.compile(
        r'(?<=[.!?])\s+|(?<=[.!?]["”])\s+|\n+|'
        r'(?P<clause>\s+(?=(?:but|and|yet)\s+(?:now\s+)?I\b)|'
        r'(?<=[,;])\s*(?=(?:(?:now|then|today|currently|yesterday)\s+)?I\b))', re.I)
    # Keep reporting context with every feeling inside the same quotation.
    # Closed quotations may be followed by an independent self-report.
    quotations = iter(re.finditer(r'"[^"\n]*(?:"|$)|“[^”\n]*(?:”|$)', text))
    quotation = next(quotations, None)
    start = 0
    for split in list(boundary.finditer(text)) + [None]:
        if split:
            while quotation and quotation.end() <= split.start():
                quotation = next(quotations, None)
            if quotation and quotation.start() <= split.start() < quotation.end():
                continue
            if split.lastgroup == "clause":
                preceding = text[start:split.start()]
                report = SELF_REPORT.search(preceding)
                prefix = preceding[:report.start()] if report else preceding
                if CONTEXT.search(prefix):
                    continue
        end = split.start() if split else len(text)
        fragment = text[start:end]
        left = start + len(fragment) - len(fragment.lstrip())
        right = end - len(fragment) + len(fragment.rstrip())
        if left < right:
            yield left, right, text[left:right]
        if split:
            start = split.end()


def _contextual(quote, match):
    prefix = quote[:match.start()]
    quoted = prefix.count('"') % 2 or prefix.rfind("“") > prefix.rfind("”")
    return bool(quoted or quote.rstrip().endswith("?") or CONTEXT.search(prefix))


def _reading(quote):
    lower = quote.casefold().replace("’", "'")
    # Reported, hypothetical, and quoted feelings need their attribution intact.
    reported = bool(re.search(r"\b(?:said|says|asked|quoted|wrote|told|if|wish|hope|pretend|imagine|might|would)\b", lower)
                    or '"' in quote or '“' in quote or '”' in quote)
    match = SELF_REPORT.search(quote)
    if match:
        style, feeling = EMOTIONS[match["emotion"].casefold()]
        if _contextual(quote, match):
            return "neutral", "Feeling mentioned in context", "Mentions " + feeling + " in quoted, questioned, or contextual wording.", "Text · contextual wording"
        prefix = match[0].casefold().replace("’", "'")
        negated = bool(re.search(r"\b(?:not|never|no longer|don't|do not)\b", prefix))
        past = bool(re.match(r"i (?:was|felt|used to be)\b", prefix))
        if negated:
            return "neutral", "Denied " + feeling, "Says they " + ("did not feel " if past else "do not feel ") + feeling + ".", "Text · explicit negation"
        strong = bool(re.search(r"\b(?:so|very|really|fucking|extremely)\b", match["modifiers"]))
        title = ("Remembered " if past else "Intense " if strong else "") + feeling
        reading = ("You describe earlier " if past else "You express ") + ("intense " if strong else "") + feeling
        if past and feeling == "happiness":
            reading = "You’re looking back at how happy you were earlier"
        if re.search(r"\bbecause\s+you\b", lower):
            reading += " because of what the other person did"
        return style, title[0].upper() + title[1:], reading + ".", "Text · explicit " + ("past feeling" if past else "self-report")
    if re.search(r"\b(?:what|why|how)\b.*\b(?:you|your)\b", lower) and re.search(r"\b(?:fuck|fucking|hell)\b", lower):
        if not reported and not re.search(r"\b(?:so well|great|amazing|brilliant|impressive|awesome)\b", lower):
            return "frustration", "Confrontational question", "Reads as a frustrated challenge to the other person.", "Text · inferred from confrontational wording"
    desire = re.search(r"\bi (?:want|would like) to fuck\b(?P<object>[^.!?,]*)", lower)
    if desire and not _contextual(quote, desire):
        # Phrasal uses also put the particle after an object, as in "fuck this
        # process up" or "fuck them over". Those words do not express desire.
        idiom = re.search(r"\b(?:up|around|off|over|with|about|out)\b", desire["object"])
        if not idiom:
            return "desire", "Sexual desire expressed", "Expresses sexual desire.", "Text · explicit desire"
    if not reported and re.search(r"\b(?:that(?:'s| is)|this (?:is|was)|you(?:'re| are)) (?:so |fucking |really )*(?:great|amazing|brilliant|awesome)\b", lower):
        return "joy", "Enthusiastic praise", "Reads as enthusiastic praise.", "Text · inferred from positive appraisal"
    if not reported and re.search(r"\byou(?:'re| are)?\s+(?:a |fucking )*(?:shit|idiot|retarded|stupid)\b", lower):
        return "frustration", "Hostile wording", "Uses a hostile insult toward the other person.", "Text · inferred from direct insult"
    return "neutral", "Open interpretation", "The wording alone leaves the feeling open.", "Text · no explicit feeling identified"


def _bounds(cue, count):
    bounds = cue.get("words")
    if (isinstance(bounds, (list, tuple)) and len(bounds) == 2
            and all(type(v) is int for v in bounds) and 1 <= bounds[0] <= bounds[1] <= count):
        return bounds
    return None


def _event_inside(cue, first, last, count):
    """Use flanks only when they place an event inside this one passage."""
    if "words" in cue:
        bounds = _bounds(cue, count)
        return bool(bounds and first <= bounds[0] <= bounds[1] <= last)
    if "betweenWords" in cue:
        bounds = cue["betweenWords"]
        return (isinstance(bounds, (list, tuple)) and len(bounds) == 2
                and all(type(v) is int for v in bounds) and 1 <= bounds[0] < bounds[1] <= count
                and first <= bounds[0] < bounds[1] <= last)
    after, before = cue.get("afterWord"), cue.get("beforeWord")
    if after is not None and before is not None:
        return (type(after) is int and type(before) is int and 1 <= after < before <= count
                and first <= after < before <= last)
    if after is not None:
        return type(after) is int and first <= after < last
    if before is not None:
        return type(before) is int and first < before <= last
    return None


def interpret(text, cues, word_timings=None):
    """Return passage readings, anchored only by verified word timestamps.

    Cues use Pitch's existing take-scoped schema. word_timings is the output
    of matched_timings, or equivalent verified 1-based index/word/start/end rows.
    Confirmations remain distinct from model estimates and explicit wording.
    """
    if not isinstance(text, str) or not text.strip():
        return []
    words = list(WORD.finditer(text))
    cues = [c for c in cues or [] if isinstance(c, dict) and c.get("recording", 1) == 1]
    timings = {}
    for entry in word_timings or []:
        index = entry.get("index") if isinstance(entry, dict) else None
        if (type(index) is int and 1 <= index <= len(words) and _interval(entry)
                and ("word" not in entry or _tokens(entry["word"]) == _tokens(words[index - 1][0]))):
            timings[index] = entry
    result = []
    for left, right, quote in _passages(text):
        indices = [i + 1 for i, word in enumerate(words) if left <= word.start() < right]
        if not indices:
            continue
        first, last = indices[0], indices[-1]
        style, title, reading, basis = _reading(quote)
        source = "open" if title == "Open interpretation" else "inference" if "inferred" in basis else "words"
        item = dict(quote=quote, title=title, reading=reading, basis=basis, style=style, source=source)
        if first in timings and last in timings and timings[first]["start"] < timings[last]["end"]:
            # Boundary words define the passage. Interior recognizer spelling
            # disagreements do not acquire individual word timestamps.
            entries = [timings[i] for i in indices if i in timings]
            if all(a["start"] <= b["start"] for a, b in zip(entries, entries[1:])):
                item.update(start=timings[first]["start"], end=timings[last]["end"])
        relevant = []
        for cue in cues:
            bounds = _bounds(cue, len(words))
            anchored = bounds and bounds[0] <= last and first <= bounds[1]
            timed = ("start" in item and _interval(cue)
                     and cue["start"] < item["end"] and item["start"] < cue["end"])
            if cue.get("kind") == "speaker_confirmed":
                inside = _event_inside(cue, first, last, len(words))
                fully_timed = timed and item["start"] <= cue["start"] < cue["end"] <= item["end"]
                applies = cue.get("scope") == "recording" or inside or (inside is None and fully_timed)
            else:
                applies = anchored or timed
            if applies:
                relevant.append(cue)
        confirmed = [c for c in relevant if c.get("kind") == "speaker_confirmed" and c.get("speakerIntent") in INTENTS]
        if confirmed:
            label = next((c for c in confirmed if c.get("scope") == "event"), confirmed[0])
            item["style"], item["title"], meaning = INTENTS[label["speakerIntent"]]
            scope = "this recording" if label.get("scope") == "recording" else "part of this passage"
            item["reading"] = "You marked " + scope + " as " + meaning + "."
            item["basis"] = "Speaker-confirmed intent"
            if source == "words":
                item["reading"] += " " + reading
                item["basis"] += ". " + basis
            item["source"] = "confirmed"
        else:
            tones = sorted({c["deliveryTone"] for c in relevant if c.get("kind") == "voice_reading"
                            and c.get("deliveryTone") in {"sad", "frustrated", "positive", "neutral"}
                            and c.get("confidence", 1) > 0})
            if tones:
                item["basis"] += ". Audio · model estimates " + "/".join(tones) + " delivery in an overlapping window"
            broad = []
            for cue in relevant:
                bounds = _bounds(cue, len(words))
                covers = bool(bounds and first <= bounds[0] <= bounds[1] <= last
                              and (bounds[1] - bounds[0] + 1) / len(indices) >= .6)
                if "start" in item and _interval(cue):
                    overlap = max(0, min(cue["end"], item["end"]) - max(cue["start"], item["start"]))
                    covers = (item["start"] - .25 <= cue["start"]
                                        and cue["end"] <= item["end"] + .25
                                        and overlap / (item["end"] - item["start"]) >= .6)
                if covers:
                    broad.append(cue)
            broad_tones = {c.get("deliveryTone") for c in broad if c.get("kind") == "voice_reading"
                           and c.get("confidence", 0) >= .6}
            audio_names = {"sad": ("sadness", "sadness"), "frustrated": ("frustration", "frustration"),
                           "positive": ("joy", "positive feeling")}
            if source == "open" and len(broad_tones) == 1 and next(iter(broad_tones)) in audio_names:
                item["style"], feeling = audio_names[next(iter(broad_tones))]
                item.update(title="Possible " + feeling + " in the voice", source="audio",
                            reading="The voice model suggests " + feeling + " across this passage.")
            if source == "open" and any(c.get("kind") == "laughter" and c.get("confidence", 0) >= .6 for c in broad):
                item.update(style="playful", title="Laughter across the passage", source="audio",
                            reading="Laughter accompanies much of this passage. The feeling remains an interpretation.")
        for cue in relevant:
            if cue.get("kind") == "laughter":
                location = ""
                if _interval(cue):
                    location = f" at {cue['start']:.2f}–{cue['end']:.2f} s"
                item["basis"] += ". Audio · laughter detected" + location + " within this passage"
        result.append(item)
    # A past positive feeling after an explicit present negative feeling conveys
    # a contrast. Keep the tense visible even when the voice sounds frustrated.
    for index, item in enumerate(result):
        if item["title"].startswith("Remembered ") and item["style"] == "joy" and any(
                prior["style"] in {"sadness", "frustration", "fear"} and not prior["title"].startswith("Remembered ")
                for prior in result[:index]):
            item["reading"] = item["reading"].replace("earlier", "before this")
    return result
