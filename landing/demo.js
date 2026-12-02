const takes = document.querySelectorAll(".take");

for (const take of takes) {
  const audio = take.querySelector("audio");
  const button = take.querySelector("button");
  const unavailable = take.querySelector(".unavailable");
  const label = take.dataset.label.toLowerCase();

  function updateButton() {
    const playing = !audio.paused && !audio.ended;
    take.classList.toggle("playing", playing);
    button.setAttribute("aria-label", (playing ? "Pause " : "Play ") + label);
  }

  function showError() {
    button.hidden = true;
    unavailable.hidden = false;
    take.classList.remove("playing");
  }

  audio.addEventListener("play", () => {
    for (const other of takes) {
      if (other !== take) {
        const previous = other.querySelector("audio");
        if (!previous.paused) previous.pause();
        if (previous.currentTime > 0) previous.currentTime = 0;
      }
    }
    updateButton();
  });
  audio.addEventListener("pause", updateButton);
  audio.addEventListener("ended", updateButton);
  audio.addEventListener("error", showError);
  button.addEventListener("click", async () => {
    if (!audio.paused) {
      audio.pause();
      return;
    }
    try {
      await audio.play();
    } catch (error) {
      if (error.name !== "AbortError") showError();
    }
  });

  take.classList.add("enhanced");
  audio.hidden = true;
  button.hidden = false;
  if (audio.error) showError();
}
