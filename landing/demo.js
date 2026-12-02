const audio = document.getElementById("sheesh-audio");
const word = document.getElementById("sheesh-word");
const playhead = document.getElementById("playhead");
const bars = document.getElementById("wave-bars");

// Peak amplitude in 100 equal intervals of the 6.46-second sheesh.m4a excerpt.
const peaks = [
  6, 18, 27, 40, 43, 34, 14, 90, 79, 34, 51, 46, 57, 44, 41, 27, 9, 5, 5, 5,
  4, 5, 4, 4, 4, 4, 4, 4, 4, 4, 4, 3, 4, 4, 4, 4, 4, 3, 4, 4,
  5, 4, 3, 5, 4, 4, 5, 4, 3, 4, 4, 6, 12, 14, 28, 91, 100, 83, 80, 79,
  82, 75, 84, 60, 48, 40, 18, 11, 6, 4, 3, 4, 4, 4, 3, 4, 3, 3, 3, 3,
  4, 3, 3, 38, 56, 64, 34, 30, 36, 15, 14, 36, 35, 16, 16, 14, 4, 3, 4, 4
];
const clipDuration = 6.46;
const wordStart = 3.50;
const wordEnd = 4.22;

function withinWord(time) {
  return time >= wordStart && time < wordEnd;
}

for (const [index, peak] of peaks.entries()) {
  const bar = document.createElement("span");
  bar.style.height = peak + "%";
  bar.classList.toggle("word", withinWord((index + 0.5) * clipDuration / peaks.length));
  bars.append(bar);
}
document.getElementById("clip-wave").hidden = false;

function syncPlayback() {
  const time = audio.currentTime;
  word.classList.toggle("active", withinWord(time));
  playhead.style.left = Math.min(100, 100 * time / clipDuration) + "%";
  playhead.classList.toggle("show", time > 0 && !audio.ended);
}
for (const event of ["timeupdate", "seeked", "ended"]) {
  audio.addEventListener(event, syncPlayback);
}
