// One collection belongs to the selected scene. Keep original attempt indices for replay.
export function watch(root, signal, room, requested, reload, progress, selectedTask, selectedSeed, scene) {
  const { ingredients, board, bare, delivery, refrigerated, shelf, shuttle, stacked, storage } = scene;
  const $ = (id) => root.getElementById(id),
    num = (v) => v.toLocaleString("en-US");
  const taskNames = {
    lift_mug: "Lift mug",
    lift_cup: "Lift porcelain cup",
    mug_grinder: "Mug by grinder",
    cup_grinder: "Porcelain cup by grinder",
    mug_beans: "Mug by coffee beans",
    tomato_bowl: "Tomato in bowl",
    lime_bowl: "Lime in bowl",
    plum_bowl: "Plum in bowl",
    egg_bowl: "Egg in bowl",
    cups_hold: "Hold still",
  };
  function label(key) {
    const s = key.replace(/^unstack_(jar|tin)_(left|right)$/, "unstack $1 · $2")
      .replace(/^spread_(jar|tin)_(left|right)$/, (_, top, side) =>
        top + " " + side + ", slide " + (top === "jar" ? "tin" : "jar"))
      .replace(/^invert_(jar|tin)_(left|right)$/, "reverse stack · $2")
      .replace(/^rebuild_(jar|tin)_(left|right)$/, "rebuild stack · $2")
      .replace(/^stow_(drawer|cabinet|fridge)_([^_]+)_(left|right)$/, "$2 → $1 · $3")
      .replace(/^retrieve_(drawer|cabinet|fridge)_([^_]+)_(left|right)$/, "$2 from $1 → island · $3")
      .replace(/^open_drawer_([^_]+)_(left|right)$/, "open drawer · $1 → island $2")
      .replace(/^gather_([^_]+)_([^_]+)$/, "bring $2 back")
      .replace(/^exchange_([^_]+)_([^_]+)$/, "exchange $1 for $2")
      .replace(/^stack_island_([^_]+)_([^_]+)$/, "$1 on $2 · island")
      .replace(/^stack_counter_([^_]+)_([^_]+)$/, "$2 on $1 · counter")
      .replace(/^fetch_(\w+)_bowl$/, "$1 → bowl").replace(/^fetch_(\w+)_(left|right)$/, "$1 → table $2").replace(/^deliver_(\w+)_(cup|bowl)$/, "$1 → island by $2").replace("_board_", " → ").replace(/^salad_tomato_/, "tomato_");
    return taskNames[key] || s[0].toUpperCase() + s.slice(1).replaceAll("_", " ");
  }
  const refrigeratorName = r => label(r.refrigerator.replace(/^refrigerator_/, ""));
  const hold = (r) => ["hold", "cups_hold"].includes(r.task);
  const demo = (r) => r.controller === "teacher" && !hold(r);
  const failed = (r) => r.error || (r.controller === "teacher" ? !r.passed : r.passed);
  let completed = false,
    jobs,
    roomJobs,
    visible = false,
    rows = [],
    current,
    latest,
    image,
    frame = 0,
    playing = true,
    follow = true,
    timer,
    shown = 60,
    filtered = [];
  function el(tag, text, cls) {
    const n = document.createElement(tag);
    n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }
  function setFollow(v) {
    follow = v;
    $("follow").setAttribute("aria-pressed", String(v));
  }
  let preferred = "grid",
    camera = "pair",
    generation = 0,
    loading = false;
  const cache = new Map();
  const buttons = root.querySelectorAll("[data-camera]");
  // Row-major order matches the server's single synchronized preview frame.
  const tiles = ["room", "onboard", "front", "wrist"].map((name) => {
    const tile = el("button");
    const canvas = el("canvas");
    canvas.width = 960;
    canvas.height = 540;
    tile.title = "Open " + label(name) + " in 1080p";
    tile.setAttribute("aria-label", tile.title);
    tile.append(canvas, el("span", label(name)));
    tile.onclick = () => {
      chooseCamera(name);
      $("all").focus({ preventScroll: true });
    };
    $("grid").append(tile);
    return canvas;
  });
  function viewControls() {
    root.querySelector(".views").hidden = false;
    $("all").hidden = $("angles").hidden = !current.hd;
    $("render").hidden = current.hd;
    $("pair").hidden = camera !== "pair";
    $("grid").hidden = camera !== "grid";
    $("hd").hidden = camera === "pair" || camera === "grid";
    for (const b of buttons) b.setAttribute("aria-pressed", b.dataset.camera === camera);
  }
  function frameImage(i) {
    // Keep only a few decoded frames on the client. Reuse the browser's HTTP cache on replay.
    const url = endpoint + "/hd/" + current.i + "/" + camera + "/" + i + ".jpg";
    if (!cache.has(url)) {
      const img = new Image();
      img.src = url;
      cache.set(url, img);
      if (cache.size > 6) cache.delete(cache.keys().next().value);
    }
    return cache.get(url);
  }
  function clock(i) {
    $("seek").value = i;
    $("clock").textContent = (i / 10).toFixed(1) + " / " + (current.pairs / 10).toFixed(1) + " s";
  }
  async function draw(i) {
    if (!current) return;
    frame = i;
    const token = ++generation;
    $("notice").textContent = "";
    if (camera === "pair") {
      if (!image) {
        loading = true;
        const next = new Image();
        next.src = endpoint + "/preview/" + current.i + ".jpg";
        try {
          await next.decode();
          if (token !== generation) return;
          image = next;
        } catch {
          if (token !== generation) return;
          loading = false;
          play(false);
          $("notice").textContent = "Preview unavailable. Select another attempt or retry.";
          return;
        }
      }
      loading = false;
      for (const [k, id] of ["front", "wrist"].entries()) {
        $(id)
          .getContext("2d")
          .drawImage(image, (i % 8) * 448 + k * 224, Math.floor(i / 8) * 160, 224, 160, 0, 0, 224, 160);
      }
      clock(i);
      return;
    }
    loading = true;
    const display = $(camera === "grid" ? "grid" : "hd");
    display.classList.remove("buffering");
    display.setAttribute("aria-busy", "true");
    const img = frameImage(i);
    const delayed = setTimeout(() => {
      if (token === generation) display.classList.add("buffering");
    }, 250);
    if (playing) {
      for (let j = i + 1; j <= Math.min(i + 3, current.pairs); j++) frameImage(j);
    }
    try {
      await img.decode();
      if (token !== generation) return;
      if (camera === "grid") {
        tiles.forEach((tile, index) => {
          const { width, height } = tile;
          tile
            .getContext("2d")
            .drawImage(
              img,
              (index % 2) * width,
              Math.floor(index / 2) * height,
              width,
              height,
              0,
              0,
              width,
              height,
            );
        });
      } else {
        $("studio").getContext("2d").drawImage(img, 0, 0);
      }
      $("save").href = img.src;
      $("save").download =
        [current.room, current.seed, current.task, camera, i * 25].join("-") + ".jpg";
      $("save").hidden = false;
      clock(i);
    } catch {
      if (token !== generation) return;
      cache.delete(img.src);
      play(false);
      $("save").hidden = true;
      $("notice").textContent = "HD frame unavailable. Try again or select Front + wrist.";
    } finally {
      clearTimeout(delayed);
      if (token === generation) {
        display.classList.remove("buffering");
        display.setAttribute("aria-busy", "false");
        loading = false;
      }
    }
  }
  function switchCamera(name, i) {
    camera = name;
    $("angle").textContent = name === "onboard" ? "Onboard · lift column" : label(name);
    $("save").hidden = true;
    const canvases =
      name === "grid" ? tiles : name === "pair" ? [$("front"), $("wrist")] : [$("studio")];
    for (const canvas of canvases) canvas.getContext("2d").clearRect(0, 0, canvas.width, canvas.height);
    $("notice").textContent = "";
    viewControls();
    draw(i);
  }
  function chooseCamera(name) {
    preferred = name;
    switchCamera(name, frame);
    $("player").scrollIntoView({ block: "nearest" });
  }
  for (const b of buttons) b.onclick = () => chooseCamera(b.dataset.camera);
  $("expand").hidden = !document.fullscreenEnabled;
  $("expand").onclick = () =>
    root.fullscreenElement ? document.exitFullscreen() : $("player").requestFullscreen();
  $("player").onfullscreenchange = () => {
    $("expand-text").textContent = root.fullscreenElement ? "Exit full screen" : "Full screen";
  };
  $("render").onclick = async () => {
    setFollow(false);
    play(false);
    const attempt = current;
    $("render").disabled = true;
    $("render").textContent = "Rendering…";
    try {
      const response = await fetch("/api/batches/render", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal,
        body: JSON.stringify({ batch: batch.value, attempt: attempt.i }),
      });
      if (!response.ok) throw Error();
      if (signal.aborted || current !== attempt) return;
      attempt.hd = true;
      preview(attempt);
      chooseCamera("grid");
    } catch {
      if (!signal.aborted && current === attempt)
        $("notice").textContent = "Could not render HD. Check the graphics server and retry.";
    } finally {
      if (!signal.aborted) {
        $("render").disabled = false;
        $("render").textContent = "Render HD";
      }
    }
  };
  function play(v) {
    clearInterval(timer);
    playing = v;
    $("play").setAttribute("aria-label", v ? "Pause" : "Play");
    $("play").innerHTML =
      '<svg viewBox="0 0 20 20" width="17" height="17" fill="currentColor"><path d="' +
      (v ? "M4 3h4v14H4zM12 3h4v14h-4z" : "M5 2l13 8-13 8z") +
      '"/></svg>';
    if (!v) return;
    timer = setInterval(
      () => {
        if (!visible || document.hidden || !current || loading) return;
        if (frame === current.pairs && follow && latest) {
          const playlist = filtered.filter((r) => r.pairs);
          const next = completed
            ? playlist[(playlist.findIndex((r) => r.i === current.i) + 1) % playlist.length]
            : latest;
          if (next.i !== current.i) {
            show(next);
            return;
          }
        }
        draw((frame + 1) % (current.pairs + 1));
      },
      100 / Number($("speed").value),
    );
  }
  function seek(i) {
    setFollow(false);
    play(false);
    draw(i);
  }
  function preview(recording) {
    if ((refrigerated || shuttle || stacked || storage) && !requested && !visible &&
        (recording?.task !== selectedTask || recording?.seed !== selectedSeed))
      recording = null;
    const poster = recording?.hd
      ? endpoint + "/hd/" + recording.i + "/grid/" + Math.floor(recording.pairs / 3) + ".jpg"
      : "";
    progress(
      num(rows.length) +
        "/" +
        num(roomJobs.length) +
        " attempts · " +
        $("pairs").textContent +
        " manipulation pairs",
      recording,
      poster,
    );
  }
  function show(r) {
    if (!r) return;
    cache.clear();
    clearInterval(timer);
    image = null;
    current = r;
    preview(r);
    $("notice").textContent = "";
    $("instruction").textContent = r.text;
    $("details").textContent =
      label(r.task) +
      (r.refrigerator ? "  ·  " + refrigeratorName(r) : "") +
      "  ·  " +
      r.room +
      "  ·  " +
      r.robot +
      "  ·  Seed " +
      r.seed +
      "  ·  " +
      label(r.split) +
      "  ·  " +
      (r.pairs + 1) +
      " frames" +
      (r.reserved ? "  ·  Held-out layout" : "");
    $("seek").max = r.pairs;
    $("seek").disabled = $("play").disabled = false;
    $("events").replaceChildren(el("small", "Events"));
    for (const [name, tick] of Object.entries(r.events).sort((a, b) => a[1] - b[1])) {
      if (tick == null) continue;
      const b = el("button", label(name) + "  " + (tick / 250).toFixed(2) + " s");
      b.onclick = () => seek(Math.min(r.pairs, Math.round(tick / 25)));
      $("events").append(b);
    }
    if (!$("events").querySelector("button")) $("events").append(el("small", "No marked events"));
    switchCamera(r.hd ? preferred : "pair", 0);
    play(true);
    highlight();
  }
  function highlight() {
    for (const n of root.querySelectorAll(".row"))
      n.classList.toggle("active", Number(n.dataset.id) === current?.i);
  }
  function historyList(reset = false) {
    const f = $("filter").value,
      t = $("task").value,
      h = $("history");
    if (reset) {
      shown = 60;
      h.scrollTop = 0;
    }
    filtered = rows.filter(
      (r) =>
        ($("start-seed").value === "all" || String(r.seed) === $("start-seed").value) &&
        (t === "all" || r.task === t) &&
        (f === "all" ||
          (f === "demo" && demo(r) && r.pairs) ||
          (f === "control" && r.controller !== "teacher") ||
          (f === "failed" && failed(r)) ||
          (f === "hold" && hold(r))),
    );
    latest =
      filtered.find((r) => r.pairs && r.task === selectedTask && r.seed === selectedSeed) ||
      filtered.find((r) => r.pairs && r.task === selectedTask) ||
      filtered.find((r) => r.pairs && demo(r)) ||
      filtered.find((r) => r.pairs);
    $("matches").textContent = num(filtered.length) + " results";
    const frag = document.createDocumentFragment();
    for (const r of filtered.slice(0, shown)) {
      const control = r.controller !== "teacher";
      const b = el("button", "", "row"),
        txt = el("span", "");
      b.dataset.id = r.i;
      const task = label(r.task) + " · " + (r.refrigerator ? refrigeratorName(r) : label(r.room));
      txt.append(
        el("strong", task),
        el("small", r.seed + " · " + label(r.split) + (control ? " · " + label(r.controller) : "")),
      );
      const reason = r.error
        ? "Error"
        : control
          ? r.passed
            ? "Unexpected pass"
            : "Rejected"
          : r.passed
            ? (r.pairs / 10).toFixed(1) + " s"
            : "Failed";
      b.append(
        el("i", "", "dot " + (failed(r) ? "bad" : control ? "muted" : "")),
        txt,
        el("span", reason),
      );
      b.onclick = () => {
        $("selection").hidden = !!r.pairs;
        if (r.pairs) {
          setFollow(false);
          show(r);
        } else
          $("selection").textContent =
            task +
            " · " +
            r.seed +
            " — " +
            (r.error || r.reason?.replaceAll("_", " ") || reason) +
            ". No camera recording.";
      };
      frag.append(b);
    }
    if (!filtered.length) frag.append(el("p", "No matching attempts yet.", "metric sub"));
    if (shown < filtered.length) {
      const b = el("button", "Show more", "row");
      b.onclick = () => {
        shown += 60;
        historyList();
      };
      frag.append(b);
    }
    h.replaceChildren(frag);
    highlight();
  }
  function duration(seconds) {
    const m = Math.max(1, Math.round(seconds / 60));
    return (m >= 60 ? Math.floor(m / 60) + " h " : "") + (m % 60) + " min";
  }
  function render(data) {
    $("state").className = "";

    const n = data.rows.length,
      total = roomJobs.length;
    completed = n === total;
    const pending = data.pending || [];
    const phases = [["simulation","in simulation"], ["cameras","capturing frames"], ["verification","pending replay"]];
    const details = phases.map(([id, title]) => {
      const count = pending.filter(r => r.phase === id).length;
      return count ? num(count) + " " + title : "";
    }).filter(Boolean).join(" · ");
    $("state").textContent = completed ? "Collected" : n || pending.length ? "Collecting" : "Queued";
    if (data.stage === "paused") $("state").textContent = "Paused";
    $("follow").textContent = completed ? "Play all" : "Follow latest";
    const written = Math.max(data.lastUpdate || data.started, ...pending.map(r => r.when));
    if (!completed && data.stage === "collecting" && data.now - written > (pending.length ? 3600 : 180)) {
      $("state").className = "bad";
      $("state").textContent = "Last output " + duration(data.now - written) + " ago";
    }
    if (!n && pending.length) {
      $("instruction").textContent = "Preparing the first recordings";
      $("details").textContent = "Playback starts after camera and motion verification.";
    }
    const elapsed = data.now - data.started;
    const eta =
      jobs.length === total && n >= 15 && n < total && data.stage === "collecting"
        ? "Collection ETA ~" + duration((elapsed * (total - n)) / n) + " · "
        : "";
    $("timing").textContent = (details ? details + " · " : "") + eta + "Updated " + new Date().toLocaleTimeString();
    if (
      rows.length === n &&
      n &&
      data.rows.every(
        (r, i) =>
          r.i === rows[i].i &&
          r.when === rows[i].when &&
          r.error === rows[i].error &&
          r.hd === rows[i].hd,
      )
    )
      return;
    rows = data.rows.map((r) => ({ ...jobs[r.i], ...r }));
    const updated = current && rows.find((r) => r.i === current.i);
    if (updated && current.hd !== updated.hd) {
      current.hd = updated.hd;
      switchCamera(current.hd ? preferred : "pair", frame);
    }
    const accepted = rows.filter((r) => r.pairs),
      controls = rows.filter((r) => r.controller !== "teacher");
    const errors = rows.filter((r) => r.error).length;
    $("progress").textContent = (n === total ? 100 : Math.floor((1000 * n) / total) / 10) + "%";
    $("bar").style.width = (100 * n) / total + "%";
    $("attempts").textContent = num(n) + " of " + num(total) + " attempts";
    $("pairs").textContent = num(accepted.filter(demo).reduce((a, r) => a + r.pairs, 0));
    const manipulations = accepted.filter(demo).length;
    const holds = accepted.length - manipulations;
    $("episodes").textContent =
      num(manipulations) +
      (manipulations === 1 ? " manipulation · " : " manipulations · ") +
      num(holds) +
      (holds === 1 ? " hold" : " holds");
    $("failures").textContent = rows.filter(
      (r) => !r.error && !r.passed && r.controller === "teacher",
    ).length;
    $("controls").textContent =
      controls.filter((r) => !r.error && !r.passed).length +
      " of " +
      controls.length +
      " controls rejected";
    $("manipulations").replaceChildren(
      document.createTextNode(num(manipulations)),
      el("span", " / " + num(roomJobs.filter(demo).length) + " planned"),
    );
    $("split").textContent = [...new Set(roomJobs.map(r => label(r.split)))].join(" · ");
    $("foot").textContent =
      errors +
      " pipeline errors · " +
      new Set(rows.map((r) => r.seed)).size +
      " of " +
      new Set(roomJobs.map((r) => r.seed)).size +
      " seeds observed · Manipulations exclude holds and negative controls.";
    historyList();
    preview(current || latest);
    if (visible && !current && latest) show(latest);
  }

  let endpoint, poll;
  const batch = $("batch");
  batch.onchange = () => {
    location.hash = "monitor/" + batch.value;
  };
  // Keep the progress summary live without streaming video behind the scene editor.
  const visibility = new IntersectionObserver(([entry]) => {
    if (signal.aborted) return;
    visible = entry.isIntersecting;
    if (visible && !current && latest) show(latest);
  });
  visibility.observe($("player"));
  signal.addEventListener("abort", () => {
    visibility.disconnect();
    generation++;
    cache.clear();
    clearInterval(timer);
    clearTimeout(poll);
  });
  async function load(path) {
    const resp = await fetch(path, { signal });
    if (!resp.ok) throw Error("Unavailable");
    return resp.json();
  }
  async function refresh() {
    let delay = 4000;
    try {
      const batches = (await load("/api/batches")).filter((b) => b.rooms.includes(room));
      if (signal.aborted) return;
      const matching = batches.filter(
        b => !b.paused && (b.storage || null) === (storage || null) && (!refrigerated || (b.stocked && b.shelf === shelf)) && !!b.board === !!board && !!b.bare === !!bare && !!b.stacked === !!stacked && !!b.shuttle === !!shuttle && !!b.mobile === !!delivery && !!b.refrigerated === !!refrigerated && String(b.ingredients || "") === String(ingredients || ""),
      );
      const selected = batches.find((b) => b.id === requested) ||
        matching.find(b => b.first_seed === selectedSeed) || matching[0] ||
        (!ingredients && !refrigerated && batches.find(b => !b.ingredients));
      // Follow newly started batches until the user picks a batch or pauses replay.
      if (
        endpoint &&
        (!batches.some((b) => b.id === batch.value) ||
          (!requested && follow && selected?.id !== batch.value))
      ) {
        reload();
        return;
      }
      if (!selected) {
        $("empty").hidden = false;
        $("state").className = "";
        $("state").textContent = "Waiting for a batch";
        progress("No batches yet");
        return;
      }
      const id = endpoint ? batch.value : selected.id;
      endpoint = "/api/batches/" + id;
      const options = batches.map((b) => b.id).join(",");
      if (batch.dataset.options !== options) {
        batch.replaceChildren(...batches.map((b) => new Option(b.name, b.id)));
        batch.value = id;
        batch.dataset.options = options;
      }
      batch.hidden = false;
      $("empty").hidden = true;
      if (!jobs) {
        jobs = await load(endpoint + "/jobs");
        if (signal.aborted) return;
        roomJobs = jobs.filter((job) => job.room === room);
        const seeds = new Set(roomJobs.map((r) => r.seed));
        $("start-seed").hidden = seeds.size < 2;
        for (const seed of seeds) $("start-seed").add(new Option("Seed " + seed, seed));
        for (const task of new Set(roomJobs.map((r) => r.task)))
          $("task").add(new Option(label(task), task));
      }
      const data = await load(endpoint + "/status");
      if (signal.aborted) return;
      $("report").hidden = false;
      // Job numbers refer to the whole plan, including the other rooms.
      if (refrigerated) {
        for (const r of data.rows) {
          const seed = jobs[r.i].seed;
          const option = Array.from($("start-seed").options).find(o => o.value === String(seed));
          if (option && r.refrigerator)
            option.textContent = refrigeratorName(r) + " · " + seed;
        }
      }
      render({
        ...data,
        lastUpdate: data.rows[0]?.when,
        pending: (data.pending || []).filter(r => jobs[r.i]?.room === room),
        rows: data.rows.filter((r) => jobs[r.i].room === room),
      });
      if (completed) delay = 10000;
    } catch {
      if (signal.aborted) return;
      $("state").textContent = "Disconnected · retrying";
      if (!jobs) progress("Reconnecting…");
      $("state").className = "bad";
    } finally {
      if (!signal.aborted) poll = setTimeout(refresh, delay);
    }
  }
  $("follow").onclick = () => {
    setFollow(!follow);
    if (follow) {
      $("selection").hidden = true;
      show(latest);
    }
  };
  $("seek").oninput = (e) => seek(Number(e.target.value));
  $("play").onclick = () => {
    setFollow(false);
    play(!playing);
  };
  $("speed").onchange = () => play(playing);
  for (const id of ["filter", "task", "start-seed"])
    $(id).onchange = () => {
      $("selection").hidden = true;
      historyList(true);
      if (latest && (follow || !filtered.includes(current))) show(latest);
    };
  play(false);
  refresh();
  return (goal, seed) => {
    if (goal === selectedTask && seed === selectedSeed) return;
    selectedTask = goal;
    selectedSeed = seed;
    if (!rows.length) return;
    const match =
      rows.find((r) => r.pairs && r.task === goal && r.seed === seed) ||
      rows.find((r) => r.pairs && r.task === goal);
    if (!match) {
      if (refrigerated || shuttle || stacked || storage) preview(null);
      return;
    }
    $("start-seed").value = "all";
    $("task").value = "all";
    $("filter").value = "all";
    $("selection").hidden = true;
    historyList(true);
    if (current || visible) show(match);
    else preview(match);
  };
}
