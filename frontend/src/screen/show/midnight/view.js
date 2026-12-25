// From aivis-one/DJMUXES@822ef83: show/midnight/view.js
// What is read from the back of the room: the small countdown, the big digits, the year that turns.
// CHANGED: it lies inside the screen, which is what goes to the full screen; the words are of the texts.

// words: {soon, greeting}
export function createView(screen, words) {
  let chip = null, root = null, parts = null, stage = "", digit = null;

  const element = (name, className, text = "") => {
    const node = document.createElement(name);
    node.className = className;
    node.textContent = text;
    return node;
  };

  function build(year) {
    root = element("div", "mn");
    const dim = element("div", "mn-dim");
    const count = element("div", "mn-count");
    const line = element("div", "mn-year");
    const old = String(year - 1), next = String(year);
    let same = 0;
    while (same < next.length && old[same] === next[same]) same++;
    const slot = element("span", "mn-slot");
    slot.append(element("span", "mn-old", old.slice(same)), element("span", "mn-new", next.slice(same)));
    line.append(element("span", "mn-same", next.slice(0, same)), slot);
    const greet = element("div", "mn-greet", words.greeting);
    root.append(dim, count, line, greet);
    screen.append(root);
    parts = { count };
  }

  function removeScene() {
    root?.remove();
    root = parts = null;
    stage = "";
    digit = null;
    screen.classList.remove("midnight");
  }

  function soon(seconds) {
    if (seconds === null) {
      chip?.remove();
      chip = null;
      return;
    }
    if (!chip) {
      chip = element("div", "mn-soon");
      screen.append(chip);
    }
    const left = Math.ceil(seconds);
    const text = `${words.soon} ${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
    if (chip.textContent !== text) chip.textContent = text;
  }

  return {
    soon,
    // second t of the scene; year is the one that comes
    update(t, year) {
      if (t < -10) return soon(-t);
      soon(null);
      if (t >= 25) return removeScene();
      if (!root) build(year);
      screen.classList.add("midnight");
      // counting -> turn (huge, in the middle) -> high (above the flies)
      const now = t < 0 ? "counting" : t < 4 ? "turn" : "high";
      if (now !== stage) root.className = `mn mn-${(stage = now)}`;
      const left = t < 0 ? Math.ceil(-t) : null;
      if (left !== digit) {
        digit = left;
        // a new node, so that its entrance plays again
        parts.count.textContent = "";
        if (left !== null) parts.count.append(element("span", "mn-digit", String(left)));
      }
    },
    remove() {
      soon(null);
      removeScene();
    },
  };
}
