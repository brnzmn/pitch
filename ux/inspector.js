'use strict';

const byId = (id) => document.getElementById(id);
const recording = byId('recording');
const analysis = byId('analysis');
const player = byId('player');
const transcript = byId('transcript');
const canvas = byId('waveform');
const cueList = byId('cues');
const passageList = byId('passages');
const wavePassages = byId('wave-passages');
const playContext = byId('play-context');
const recordingState = byId('recording-state');
const analysisState = byId('analysis-state');
const cueNames = new Map(Object.entries({
  shout: 'Possible raised voice',
  laughter: 'Laughter',
  rising_pitch: 'Rising pitch',
  emphasis: 'Emphasis',
  isolated_word: 'Drawn-out sound',
  pause: 'Pause',
  measured_delivery: 'Repeated word',
  voice_reading: 'Phrase delivery estimate'
}));

let duration = 0;
let peaks = [];
let cues = [];
let passages = [];
let sourceTranscript = '';
let deliveryNote = null;
let currentCue = null;
let currentPassage = null;
let clipEnd = null;
let audioURL = null;
let recordingVersion = 0;
let analysisVersion = 0;
let animation = 0;

const passageColors = new Map(Object.entries({
  frustration: ['#9e4034', '#faeee9', '#f99b83'],
  sadness: ['#395b9b', '#edf2fb', '#9cbcf6'],
  joy: ['#407342', '#edf5e7', '#b5e69a'],
  fear: ['#74529a', '#f4eff9', '#cfadf5'],
  disgust: ['#66702f', '#f2f4e8', '#c6ce85'],
  desire: ['#9a4272', '#faeef5', '#f3add0'],
  neutral: ['#51645d', '#eff3ef', '#b1c9be'],
  uncertainty: ['#79612c', '#f7f1e4', '#e4cb87'],
  playful: ['#745697', '#f4eff9', '#cbb0ed'],
  laughter: ['#745697', '#f4eff9', '#cbb0ed']
}));

function colorsFor(passage) {
  return passageColors.get(passage.style) || passageColors.get('neutral');
}

function colorPassage(element, passage) {
  const [ink, paper, wave] = colorsFor(passage);
  element.style.setProperty('--passage-ink', ink);
  element.style.setProperty('--passage-paper', paper);
  element.style.setProperty('--passage-wave', wave);
}

function timedPassages() {
  return transcript.value === sourceTranscript ? passages.filter(passage => passage.start !== undefined) : [];
}

function stamp(seconds, precise = true) {
  const factor = precise ? 100 : 1;
  const units = Math.round(seconds * factor);
  const minutes = Math.floor(units / (60 * factor));
  const rest = (units % (60 * factor)) / factor;
  return minutes + ':' + rest.toFixed(precise ? 2 : 0).padStart(precise ? 5 : 2, '0');
}

function anchorLabel(cue, text) {
  if (!text) return '';
  const words = text.match(/[\p{L}\p{N}]+(?:['’][\p{L}\p{N}]+)*/gu) || [];
  const valid = pair => Array.isArray(pair) && pair.length === 2 && pair.every(Number.isSafeInteger) &&
    pair[0] >= 1 && pair[0] <= pair[1] && pair[1] <= words.length;
  if (valid(cue.betweenWords)) return 'between words ' + cue.betweenWords.join(' and ');
  if (valid(cue.words)) return '“' + words.slice(cue.words[0] - 1, cue.words[1]).join(' ') + '”';
  return '';
}

function cueTitle(cue, text) {
  const anchor = anchorLabel(cue, text);
  if (cue.kind === 'measured_delivery') {
    return (anchor || 'Repeated word') + ' · take ' + cue.take + ' of ' + cue.takes;
  }
  return cueNames.get(cue.kind) + (anchor ? ' · ' + anchor : '');
}

function measurement(cue, includeTextCount = true) {
  if (cue.kind !== 'measured_delivery') return '';
  const signed = value => (value > 0 ? '+' : '') + value.toFixed(1);
  const compare = 'Compared with other takes, pitch is ' + signed(cue.semitones) + ' semitones, level ' +
    signed(cue.levelDb) + ' dB, duration ' + cue.durationRatio.toFixed(2) + '×.';
  const within = 'This take lasts ' + cue.durationS.toFixed(2) + ' s. Pitch change is ' +
    signed(cue.moveSemitones) + ' semitones from early to late, range ' + cue.rangeSemitones.toFixed(1) + ' semitones.';
  const missed = includeTextCount && cue.takes !== cue.textTakes
    ? ' ' + cue.takes + ' takes measured, ' + cue.textTakes + ' occurrences in the transcript.' : '';
  return compare + '\n' + within + missed;
}

const voiceTones = new Set(['positive', 'neutral', 'frustrated', 'sad', 'uncertain']);
const endings = new Map([['rise', 'Pitch rises at the end.'], ['fall', 'Pitch falls at the end.'],
  ['level', 'Pitch stays level at the end.']]);

function voiceReading(cue) {
  const phrases = [cue.deliveryTone === 'uncertain' ? 'The model is unsure of the tone of this phrase.' :
    'The model estimates a ' + cue.deliveryTone + ' tone in this phrase.'];
  if (endings.has(cue.phraseEnding)) phrases.push(endings.get(cue.phraseEnding));
  if (cue.windowLaughter !== undefined) phrases.push('Possible laughter somewhere in this interval.');
  if (cue.syllablesPerSecond !== undefined) phrases.push('Pace is about ' + cue.syllablesPerSecond.toFixed(1) + ' syllables per second.');
  if (cue.ironyScore !== undefined) phrases.push('Possible irony, model score ' + cue.ironyScore.toFixed(2) + '.');
  return phrases.join(' ');
}

function deliveryDescription(cue, includeTextCount = true) {
  if (cue.kind === 'voice_reading') return voiceReading(cue);
  if (cue.kind === 'measured_delivery') return measurement(cue, includeTextCount);
  return '';
}

function renderPreview() {
  const text = transcript.value;
  const preview = byId('preview-text');
  preview.textContent = text || 'Your transcript will appear here.';
  preview.classList.toggle('empty', !text);
  const context = byId('preview-context');
  const enriched = document.querySelector('input[name="mode"]:checked').value === 'enriched';
  if (deliveryNote !== null) {
    context.textContent = text === sourceTranscript ? deliveryNote : '';
    context.hidden = !enriched || !text || !context.textContent;
    return;
  }
  context.hidden = !enriched || !text || cues.length === 0;
  context.textContent = cues.length ? 'Delivery in this recording\n' + cues.map(cue => {
    const sameText = text === sourceTranscript;
    const title = stamp(cue.start) + '–' + stamp(cue.end) + '  ' + cueTitle(cue, sameText ? text : '');
    const description = deliveryDescription(cue, sameText);
    return description ? title + '\n' + description : title;
  }).join('\n') : '';
}

function paint() {
  const box = canvas.getBoundingClientRect();
  const scale = window.devicePixelRatio || 1;
  const width = Math.round(box.width * scale);
  const height = Math.round(box.height * scale);
  if (!width || !height) return;
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width;
    canvas.height = height;
  }
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, width, height);
  if (!peaks.length) return;
  const spans = timedPassages();
  for (const span of spans.length ? spans : cues) {
    ctx.fillStyle = spans.length ? colorsFor(span)[2] + (span === currentPassage ? '45' : '18') :
      (span === currentCue ? 'rgba(251,196,128,.39)' : 'rgba(177,235,191,.13)');
    ctx.fillRect(width * span.start / duration, 0, width * (span.end - span.start) / duration, height);
  }
  const center = height / 2;
  const columns = Math.max(1, Math.min(peaks.length, Math.ceil(box.width / 2)));
  for (let x = 0; x < columns; x++) {
    const begin = Math.floor(x * peaks.length / columns);
    const end = Math.max(begin + 1, Math.floor((x + 1) * peaks.length / columns));
    const value = Math.max(...peaks.slice(begin, end)) * center * 0.94;
    const time = (x + .5) / columns * duration;
    const passage = spans.find(span => time >= span.start && time < span.end);
    ctx.fillStyle = passage ? colorsFor(passage)[2] : '#b1ebbf';
    ctx.fillRect(x * width / columns, center - value, Math.max(1, width / columns * .72), Math.max(1, 2 * value));
  }
  if (spans.length && currentCue) {
    const start = width * currentCue.start / duration;
    const spanWidth = width * (currentCue.end - currentCue.start) / duration;
    ctx.fillStyle = 'rgba(251,196,128,.28)';
    ctx.fillRect(start, 0, spanWidth, height);
    ctx.strokeStyle = '#fbc480';
    ctx.lineWidth = Math.max(1, scale);
    ctx.strokeRect(start, 0, spanWidth, height);
  }
  ctx.fillStyle = '#fbc480';
  ctx.fillRect(player.currentTime / duration * width, 0, Math.max(2, scale), height);
}

function measure(buffer) {
  const result = new Array(Math.min(1800, buffer.length)).fill(0);
  for (let channel = 0; channel < buffer.numberOfChannels; channel++) {
    const data = buffer.getChannelData(channel);
    for (let i = 0; i < data.length; i++) {
      const column = Math.min(result.length - 1, Math.floor(i / data.length * result.length));
      result[column] = Math.max(result[column], Math.abs(data[i]));
    }
  }
  return result;
}

function resetAnalysis(message) {
  cues = [];
  passages = [];
  sourceTranscript = '';
  deliveryNote = null;
  currentCue = null;
  currentPassage = null;
  playContext.hidden = true;
  if (clipEnd !== null) player.pause();
  clipEnd = null;
  cueList.replaceChildren();
  renderPassages();
  analysisState.textContent = message;
  paint();
  renderPreview();
}

function resetRecording() {
  analysisVersion++;
  player.pause();
  clipEnd = null;
  player.removeAttribute('src');
  player.load();
  if (audioURL) URL.revokeObjectURL(audioURL);
  audioURL = null;
  duration = 0;
  peaks = [];
  player.hidden = true;
  transcript.disabled = true;
  transcript.value = '';
  analysis.disabled = true;
  byId('wave-empty').hidden = false;
  byId('duration').textContent = '–:––';
  resetAnalysis('Open a recording, then add its analysis.');
}

async function decodeRecording(bytes) {
  const header = new TextDecoder('ascii').decode(bytes.slice(0, 12));
  if (!/^(RIFF|RIFX|RF64)/.test(header) || header.slice(8) !== 'WAVE') throw new Error();
  const decoder = new AudioContext();
  try {
    const buffer = await decoder.decodeAudioData(bytes);
    if (!buffer.length || !Number.isFinite(buffer.duration) || buffer.duration <= 0) throw new Error();
    return {duration: buffer.duration, peaks: measure(buffer)};
  } finally {
    decoder.close().catch(() => {});
  }
}

function displayRecording(file, decoded, name) {
  duration = decoded.duration;
  peaks = decoded.peaks;
  audioURL = URL.createObjectURL(file);
  player.src = audioURL;
  player.hidden = false;
  transcript.disabled = false;
  analysis.disabled = false;
  byId('wave-empty').hidden = true;
  byId('duration').textContent = stamp(duration);
  recordingState.textContent = name;
  analysisState.textContent = 'Choose the analyzer JSON for this recording.';
  paint();
}

recording.addEventListener('change', async () => {
  const file = recording.files[0];
  if (!file) return;
  const version = ++recordingVersion;
  resetRecording();
  recording.value = '';
  byId('bundle-state').textContent = '';
  recordingState.textContent = 'Opening ' + file.name + '…';
  try {
    const decoded = await decodeRecording(await file.arrayBuffer());
    if (version === recordingVersion) displayRecording(file, decoded, file.name);
  } catch {
    if (version === recordingVersion) recordingState.textContent = 'This WAV could not be opened. Choose a playable WAV recording.';
  }
});

function validateAnalysis(report, actualDuration) {
  if (!report || !Number.isFinite(report.duration) || report.duration <= 0 || !Array.isArray(report.cues)) {
    throw new Error('Expected a duration in seconds and a list of cues.');
  }
  if (Math.abs(report.duration - actualDuration) > 0.1) {
    throw new Error('The durations differ. Open the analysis for this recording.');
  }
  return report.cues.map(cue => {
    if (!cue || !cueNames.has(cue.kind) || !Number.isFinite(cue.start) || !Number.isFinite(cue.end) ||
        cue.start < 0 || cue.start >= actualDuration || cue.end <= cue.start || cue.end > Math.min(report.duration, actualDuration) + 0.005 ||
        !Number.isFinite(cue.confidence) || cue.confidence < 0 || cue.confidence > 1) {
      throw new Error('A cue has an invalid kind, time range or score. Check the analyzer output.');
    }
    if (cue.kind === 'voice_reading' && (
      !voiceTones.has(cue.deliveryTone) ||
      (cue.phraseEnding !== undefined && !endings.has(cue.phraseEnding)) ||
      (cue.syllablesPerSecond !== undefined && (!Number.isFinite(cue.syllablesPerSecond) || cue.syllablesPerSecond < 0)) ||
      (cue.ironyScore !== undefined && (!Number.isFinite(cue.ironyScore) || cue.ironyScore < 0 || cue.ironyScore > 1)) ||
      (cue.windowLaughter !== undefined && (!Number.isFinite(cue.windowLaughter) || cue.windowLaughter < .5 || cue.windowLaughter > 1))
    )) throw new Error('A phrase estimate has an invalid tone, ending, pace or score. Check the analyzer output.');
    if (cue.kind === 'measured_delivery') {
      const ordinals = [cue.take, cue.takes, cue.textTakes];
      const measures = [cue.semitones, cue.levelDb, cue.rangeSemitones, cue.moveSemitones, cue.durationS, cue.durationRatio];
      if (!ordinals.every(Number.isSafeInteger) || cue.take < 1 || cue.takes < cue.take || cue.textTakes < 1 ||
          !measures.every(Number.isFinite) || cue.rangeSemitones < 0 || cue.durationS < 0 || cue.durationRatio < 0) {
        throw new Error('A repeated take has incomplete measurements. Check the analyzer output.');
      }
    }
    return {...cue, end:Math.min(actualDuration, cue.end)};
  }).sort((a, b) => a.start - b.start || a.end - b.end);
}

function validatePassages(values, text, actualDuration) {
  if (values === undefined) return [];
  if (!Array.isArray(values)) throw new Error('Expected a list of passage readings.');
  return values.map(passage => {
    if (!passage || !['quote', 'title', 'reading', 'basis', 'style'].every(key => typeof passage[key] === 'string') ||
        !passage.quote || !text.includes(passage.quote) || !passage.title || !passage.reading) {
      throw new Error('A passage reading does not match the recording transcript. Recreate this review.');
    }
    const timed = passage.start !== undefined || passage.end !== undefined;
    if (timed && (!Number.isFinite(passage.start) || !Number.isFinite(passage.end) ||
        passage.start < 0 || passage.start >= actualDuration || passage.end <= passage.start || passage.end > actualDuration + .005)) {
      throw new Error('A passage reading has an invalid time span. Recreate this review.');
    }
    return timed ? {...passage, end:Math.min(actualDuration, passage.end)} : {...passage};
  });
}

function selectPassage(passage, autoplay = true) {
  currentPassage = passage;
  currentCue = null;
  playContext.hidden = true;
  cueList.querySelector('[aria-current]')?.removeAttribute('aria-current');
  for (const element of [...passageList.querySelectorAll('.passage'), ...wavePassages.children]) {
    element.removeAttribute('aria-current');
    if (Number(element.dataset.passage) === passages.indexOf(passage)) element.setAttribute('aria-current', 'true');
  }
  if (passage.start === undefined) {
    clipEnd = null;
    player.pause();
    paint();
    return;
  }
  if (autoplay) playSegment(passage, passage.start, passage.end);
  else {
    clipEnd = null;
    player.currentTime = passage.start;
    paint();
  }
}

function renderPassages() {
  passageList.replaceChildren();
  wavePassages.replaceChildren();
  const sameText = transcript.value === sourceTranscript;
  byId('understanding').hidden = !sameText || !passages.length;
  if (!sameText) return;
  for (const [index, passage] of passages.entries()) {
    const row = document.createElement('li');
    colorPassage(row, passage);
    const timed = passage.start !== undefined;
    const card = document.createElement(timed ? 'button' : 'div');
    card.className = 'passage';
    card.dataset.passage = index;
    const heading = document.createElement('span');
    heading.className = 'passage-heading';
    const marker = document.createElement('span');
    marker.className = 'passage-marker';
    marker.textContent = index + 1;
    const title = document.createElement('span');
    title.textContent = passage.title;
    const range = document.createElement('span');
    range.className = 'stamp';
    range.textContent = timed ? stamp(passage.start) + '–' + stamp(passage.end) : 'Timing unavailable';
    heading.append(marker, title, range);
    const quote = document.createElement('span');
    quote.className = 'passage-quote';
    quote.textContent = '“' + passage.quote + '”';
    const reading = document.createElement('span');
    reading.className = 'passage-reading';
    reading.id = 'passage-reading-' + (index + 1);
    reading.textContent = passage.reading;
    card.append(heading, quote, reading);
    row.append(card);
    if (passage.basis) {
      const evidence = document.createElement('details');
      evidence.className = 'passage-basis';
      const summary = document.createElement('summary');
      summary.textContent = 'Words and delivery evidence';
      const basis = document.createElement('p');
      basis.textContent = passage.basis;
      evidence.append(summary, basis);
      row.append(evidence);
    }
    if (timed) {
      card.type = 'button';
      card.setAttribute('aria-label', 'Play ' + passage.title + ', ' + passage.quote + ', ' + range.textContent);
      card.setAttribute('aria-describedby', reading.id);
      card.addEventListener('click', () => selectPassage(passage));
      const segment = document.createElement('button');
      segment.type = 'button';
      segment.className = 'wave-passage';
      segment.dataset.passage = index;
      segment.style.left = passage.start / duration * 100 + '%';
      segment.style.width = (passage.end - passage.start) / duration * 100 + '%';
      colorPassage(segment, passage);
      segment.setAttribute('aria-label', card.getAttribute('aria-label'));
      segment.setAttribute('aria-describedby', reading.id);
      segment.title = passage.title + ' · ' + passage.quote;
      const marker = document.createElement('span');
      marker.className = 'passage-marker';
      marker.textContent = index + 1;
      marker.setAttribute('aria-hidden', 'true');
      segment.append(marker);
      segment.addEventListener('click', () => selectPassage(passage));
      wavePassages.append(segment);
    }
    passageList.append(row);
  }
}

function renderCues() {
  for (const cue of cues) {
    const row = document.createElement('li');
    const button = document.createElement('button');
    button.className = 'cue';
    button.type = 'button';
    const name = cueTitle(cue, sourceTranscript);
    const range = stamp(cue.start) + '–' + stamp(cue.end);
    button.setAttribute('aria-label', 'Play ' + name + ', ' + range);
    const label = document.createElement('span');
    label.textContent = '▸  ' + name;
    const time = document.createElement('span');
    time.className = 'stamp';
    time.textContent = range;
    const score = document.createElement('span');
    score.className = 'score';
    score.textContent = deliveryDescription(cue) || 'Analyzer score ' + cue.confidence.toFixed(2);
    button.setAttribute('aria-description', score.textContent);
    button.append(label, time, score);
    button.addEventListener('click', () => {
      currentPassage = null;
      for (const element of [...passageList.querySelectorAll('[aria-current]'), ...wavePassages.querySelectorAll('[aria-current]')]) {
        element.removeAttribute('aria-current');
      }
      const previous = cueList.querySelector('[aria-current]');
      if (previous) previous.removeAttribute('aria-current');
      button.setAttribute('aria-current', 'true');
      currentCue = cue;
      playContext.hidden = false;
      playSegment(cue, cue.start, cue.end);
    });
    row.append(button);
    cueList.append(row);
  }
}

function playSegment(cue, start, end) {
  describeAnalysis();
  clipEnd = end;
  player.currentTime = start;
  paint();
  player.play().catch(error => {
    if (error.name === 'AbortError' || (currentCue !== cue && currentPassage !== cue)) return;
    clipEnd = null;
    analysisState.textContent = error.name === 'NotAllowedError'
      ? 'Playback was blocked. Use the recording player to listen.'
      : 'This passage could not play. Try the full recording player.';
  });
}

playContext.addEventListener('click', () => {
  if (currentCue) {
    playSegment(currentCue, Math.max(0, currentCue.start - 2), Math.min(duration, currentCue.end + 2));
  }
});

analysis.addEventListener('change', async () => {
  const file = analysis.files[0];
  if (!file || !duration) return;
  const version = ++analysisVersion;
  analysis.value = '';
  resetAnalysis('Reading analysis…');
  try {
    const contents = await file.text();
    if (version !== analysisVersion) return;
    let report;
    try { report = JSON.parse(contents); }
    catch { throw new Error('This file is not readable JSON. Choose a Pitch analysis file.'); }
    cues = validateAnalysis(report, duration);
    sourceTranscript = transcript.value;
    renderCues();
    describeAnalysis();
    paint();
    renderPreview();
  } catch (error) {
    if (version === analysisVersion) resetAnalysis(error.message);
  }
});

function playbackTick() {
  if (clipEnd !== null && player.currentTime >= clipEnd) {
    const end = clipEnd;
    clipEnd = null;
    player.pause();
    player.currentTime = end;
  }
  paint();
  if (!player.paused && !player.ended) animation = requestAnimationFrame(playbackTick);
}
player.addEventListener('play', () => {
  cancelAnimationFrame(animation);
  playbackTick();
});
player.addEventListener('pause', () => {
  if (player.paused) {
    cancelAnimationFrame(animation);
    clipEnd = null;
    paint();
  }
});
player.addEventListener('timeupdate', paint);
player.addEventListener('ended', () => { clipEnd = null; });
transcript.addEventListener('input', () => {
  currentPassage = null;
  if (clipEnd !== null) player.pause();
  renderPassages();
  renderPreview();
  paint();
});
document.querySelectorAll('input[name="mode"]').forEach(radio => radio.addEventListener('change', renderPreview));
new ResizeObserver(paint).observe(canvas);

function describeAnalysis() {
  analysisState.textContent = cues.length
    ? 'Select a cue to replay its time span.'
    : 'Analysis loaded. The analyzer returned no delivery cues.';
}

async function openBundle(readContents, name) {
  const version = ++recordingVersion;
  const status = byId('bundle-state');
  status.textContent = 'Opening review…';
  try {
    let bundle;
    try { bundle = JSON.parse(await readContents()); }
    catch { throw new Error('Choose a readable .pitch.json review bundle.'); }
    if (!bundle || typeof bundle.transcript !== 'string' || typeof bundle.audioBase64 !== 'string' ||
        !bundle.audioBase64 || !bundle.analysis) {
      throw new Error('The bundle needs a transcript, WAV audio and its analysis.');
    }
    let decoded;
    let blob;
    try {
      const binary = atob(bundle.audioBase64);
      const bytes = Uint8Array.from(binary, character => character.charCodeAt(0));
      blob = new Blob([bytes], {type:'audio/wav'});
      decoded = await decodeRecording(bytes.buffer);
    } catch {
      throw new Error('The bundle audio could not be opened. Recreate the bundle from a playable WAV.');
    }
    if (version !== recordingVersion) return;
    const validated = validateAnalysis(bundle.analysis, decoded.duration);
    const validatedPassages = validatePassages(bundle.passages, bundle.transcript, decoded.duration);
    resetRecording();
    displayRecording(blob, decoded, name);
    transcript.value = bundle.transcript;
    sourceTranscript = bundle.transcript;
    deliveryNote = typeof bundle.deliveryNote === 'string' ? bundle.deliveryNote : null;
    cues = validated;
    passages = validatedPassages;
    renderPassages();
    renderCues();
    describeAnalysis();
    document.querySelector('input[value="enriched"]').checked = true;
    renderPreview();
    paint();
    const requested = new URLSearchParams(location.hash.slice(1)).get('passage') ?? bundle.initialPassage;
    if (/^[1-9]\d*$/.test(requested || '')) {
      const passage = passages[Number(requested) - 1];
      if (passage) selectPassage(passage, false);
    }
    status.textContent = 'Review loaded.';
  } catch (error) {
    if (version === recordingVersion) status.textContent = 'Review could not be loaded. ' + error.message;
  }
}

const bundleInput = byId('bundle');
bundleInput.addEventListener('change', () => {
  const file = bundleInput.files[0];
  if (!file) return;
  bundleInput.value = '';
  openBundle(() => file.text(), file.name);
});
const embedded = byId('pitch-review-data');
if (embedded) openBundle(() => embedded.textContent, 'Bundled recording');
